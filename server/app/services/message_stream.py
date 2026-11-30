"""メッセージ生成をストリーミングする。"""

import logging
from collections.abc import AsyncIterator
from fastapi import HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.config import get_llm_credit_settings
from app.core.llm_chat_support import (
    LIBRARY_PROMPT_TYPE,
    LIBRARY_TITLE_MAX_LENGTH,
    apply_additional_prompt,
    apply_library_instruction_to_last_user_turn,
    build_llm_response_format,
    downgrade_system_turns_to_user,
    prepend_json_response_instruction,
    to_core_tool_configs,
)
from app.core.credit_quota import enforce_within_quota
from app.core.library_stream_router import (
    DEFAULT_LIBRARY_TITLE,
    LibraryStreamRouter,
)
from app.core.llm_client import (
    AzureLlmChatClient,
    BedrockLlmChatClient,
    ChatMessage,
)
from app.core.room_access import (
    require_owned_room,
)
from app.core.shielded import run_shielded
from app.core.sse import sse_event
from app.core.token_usage_credit import (
    positive_token_weight,
)
from app.models.ai_model import CHAT_AI_MODEL_ENDPOINT_TYPES, AIModelEndpointType
from app.models.assistant import AssistantType
from app.models.message import (
    MessageContent,
    MessageContentStatus,
)
from app.models.user import User
from app.repositories.ai_model_repository import AIModelRepository
from app.repositories.assistant_endpoint_repository import AssistantEndpointRepository
from app.repositories.assistant_repository import AssistantRepository
from app.repositories.message_content_repository import MessageContentRepository
from app.repositories.message_repository import MessageRepository
from app.repositories.system_prompt_template_repository import (
    SystemPromptTemplateRepository,
)
from app.schemas.message import (
    MessageContentCreateRequest,
    MessageContentResponse,
)

logger = logging.getLogger(__name__)

RAG_CHAT_TOKEN_WEIGHT = 1.0

_PERSIST_ERROR_MESSAGE = "エラーが発生しました。"


async def stream_message_content(
    tenant_id: str,
    current_user: User,
    req: MessageContentCreateRequest,
    session: AsyncSession,
) -> StreamingResponse:
    """メッセージ送信によるアシスタント応答生成をSSEでストリーミング返却する。

    `SAAS_CHAT`（基本チャット）・`SAAS_RAG`（ベクトル検索付きアシスタント）に
    対応する。`SECURE`は非対応（400）。クレジット上限チェック・アシスタント/
    エンドポイント/AIモデル解決・（SAAS_RAGの場合の）RAGコンテキスト構築は、
    ここで注入された`session`を使いストリーミング開始前に行う。ストリーミング
    完了後の`MessageContent`永続化・ルーム更新日時の更新・トークン使用量永続化は、
    `session`のライフサイクル（StreamingResponse返却後にリクエストのDIスコープが
    終了しうる）とは独立させる必要があるため、新規セッションで行う。

    Parameters
    ----------
    tenant_id : str
        テナントID。
    current_user : User
        認証済みユーザー。
    req : MessageContentCreateRequest
        メッセージ送信リクエスト。
    session : AsyncSession
        非同期DBセッション（呼び出し前のDB検証にのみ使用する）。

    Returns
    -------
    StreamingResponse
        `text/event-stream`のストリーミングレスポンス。

    Raises
    ------
    HTTPException
        指定messageIdのメッセージが存在しない場合は404、所属
        ルームの所有者でない場合は403、アシスタントが未解決・`SECURE`・
        チャットエンドポイント（Azure OpenAI/Bedrock）/AIモデルが解決できない・
        Bedrockで非対応のパラメータ（tools）が指定された場合は400、SAAS_RAGで
        インデックス/埋め込みエンドポイント/ベクトルDB接続情報が解決できない・
        ベクトルDBへの接続に失敗した場合も400、クレジット上限超過時は429。
    """
    from app.services.message_service import MessageService, _apply_attachment_files

    existing_content: MessageContent | None = None
    if req.messageContentId is not None:
        existing_content = await MessageContentRepository.find_by_id_and_tenant_id(
            req.messageContentId, tenant_id, session
        )
        if existing_content is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Message content not found",
            )
        message = await MessageRepository.find_by_tenant_id_and_id(
            tenant_id, existing_content.message_id, session
        )
    else:
        # スキーマの相関バリデーション(`_validate_target_specified`)により、
        # messageContentIdがNoneの場合はmessageIdが必ず指定されているはずだが、
        # `assert`は`-O`実行時に無効化され得るため、型narrowingを兼ねて明示的に
        # 例外を送出する（`server/.claude/CLAUDE.md`のエラー処理を握り
        # 潰さない方針に合わせる）。
        if req.messageId is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="messageId or messageContentId is required",
            )
        message = await MessageRepository.find_by_tenant_id_and_id(
            tenant_id, req.messageId, session
        )
    if message is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Message not found"
        )
    await require_owned_room(tenant_id, current_user, message.room_id, session)

    assistant = (
        await AssistantRepository.find_by_id_and_tenant_id(
            message.assistant_id, tenant_id, session
        )
        if message.assistant_id is not None
        else None
    )
    if assistant is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid assistant"
        )
    await MessageService._require_assistant_available(
        tenant_id, current_user, assistant.id, session
    )
    if assistant.type == AssistantType.SECURE:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported assistant type (SECURE is not supported yet)",
        )

    await enforce_within_quota(tenant_id, session)

    endpoint_pair = await AssistantEndpointRepository.find_chat_endpoint(
        assistant.id, tenant_id, session
    )
    if endpoint_pair is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No chat endpoint found for this assistant",
        )
    assistant_endpoint, tenant_endpoint = endpoint_pair

    # find_chat_endpointはチャット用の種別だけを返すため、逆引きは必ず成功する。
    model_endpoint_type = CHAT_AI_MODEL_ENDPOINT_TYPES[tenant_endpoint.type]
    ai_model = await AIModelRepository.find_by_endpoint_type_and_name(
        model_endpoint_type, assistant_endpoint.model, session
    )
    if ai_model is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"AI model not found: {assistant_endpoint.model}",
        )

    tools = to_core_tool_configs(req.tools)
    if model_endpoint_type == AIModelEndpointType.BEDROCK_CHAT:
        # ストリーミング開始後に失敗するとSSEのerrorとERRORステータスの応答が
        # 残るため、Bedrockで扱えないパラメータは開始前（RAGの埋め込み呼び出し
        # より前）に400で拒否する。
        try:
            BedrockLlmChatClient.validate_request(tools)
        except ValueError as e:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)
            ) from e

    history_messages = [
        ChatMessage(role=turn.role, content=turn.content)
        for turn in req.historyMessages
    ]
    if req.isCreateLibrary:
        # ライブラリ用システムプロンプトより後ろに別のsystem発話が並ぶと出力形式が
        # 不安定になるため、クライアント由来のsystem発話はuserへ降格する
        # （移植元`CreateMessageContentViewModel.getChatHistoryMessages`相当）。
        history_messages = downgrade_system_turns_to_user(history_messages)

    chat_messages = apply_additional_prompt(
        history_messages + [ChatMessage(role="user", content=req.userInput)],
        req.additionalPrompt,
    )
    if req.isCreateLibrary:
        # attachmentFiles適用より前に行う。build_user_content適用後はcontentが
        # マルチモーダルのリストになりうり、その後にf-string結合すると壊れるため。
        chat_messages = apply_library_instruction_to_last_user_turn(chat_messages)
    chat_messages = _apply_attachment_files(chat_messages, req.attachmentFiles)

    rag_context = ""
    reference_paths: list[str] = []
    embedding_tokens = 0
    embedding_token_weight = 1.0
    if assistant.type == AssistantType.SAAS_RAG:
        (
            rag_context,
            reference_paths,
            embedding_tokens,
            embedding_token_weight,
        ) = await MessageService._build_rag_context(
            tenant_id, assistant, req.userInput, session
        )
        if rag_context.strip():
            chat_messages = [
                ChatMessage(
                    role="system",
                    content=(
                        "以下のコンテキスト情報を参考にして回答してください:\n\n"
                        f"{rag_context}"
                    ),
                ),
                *chat_messages,
            ]

    if req.isCreateLibrary:
        library_prompt = await SystemPromptTemplateRepository.find_by_type(
            LIBRARY_PROMPT_TYPE, session
        )
        if library_prompt is None:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="ライブラリ生成用のシステムプロンプトが見つかりません。",
            )
        chat_messages = [
            ChatMessage(role="system", content=library_prompt.content),
            *chat_messages,
        ]

    # JSON出力指示は最も外側の振る舞い指定として、RAGコンテキスト・ライブラリ用
    # システムプロンプトのsystemメッセージより先頭に置く
    # （`docs/issue-100/03_詳細設計.md`参照）。
    chat_messages = prepend_json_response_instruction(chat_messages, req.responseFormat)
    response_format_param = build_llm_response_format(req.responseFormat)

    credit_settings = get_llm_credit_settings()
    endpoint_url = tenant_endpoint.endpoint
    api_key = tenant_endpoint.api_key
    deploy_name = assistant_endpoint.model
    model_name = ai_model.name
    # SAAS_RAGの場合、移植元`buildRagContext`の挙動に合わせてAIモデルのtoken_weight
    # ではなく固定値を使う（`RAG_CHAT_TOKEN_WEIGHT`のコメント参照）。
    token_weight = (
        RAG_CHAT_TOKEN_WEIGHT
        if assistant.type == AssistantType.SAAS_RAG
        else positive_token_weight(float(ai_model.token_weight))
    )
    message_id = message.id
    room_id = message.room_id
    user_id = current_user.id
    # 再生成(messageContentId指定)時は元の質問文を保持し、新規生成時のみ
    # リクエストのuserInputを質問文として永続化する（移植元`persistMessageContent`
    # の挙動に合わせる）。LLMへの入力自体は再生成時もリクエストのuserInputを使う。
    question_text = (
        existing_content.question if existing_content is not None else req.userInput
    )
    existing_content_id = existing_content.id if existing_content is not None else None
    create_library = req.isCreateLibrary
    attachment_files = req.attachmentFiles
    model_max_tokens = ai_model.max_tokens

    async def persist_after_stream(
        content_status: MessageContentStatus,
        answer_text: str,
        library_title: str | None,
        library_content: str | None,
        input_tokens: int,
        output_tokens: int,
    ) -> tuple[MessageContentResponse | None, bool]:
        """ストリーム配信後に、回答・ライブラリ・トークン使用量を永続化する。

        各保存の失敗はログに残し、呼び出し元へ例外は伝播させない。

        Parameters
        ----------
        content_status : MessageContentStatus
            永続化するメッセージ内容のステータス。
        answer_text : str
            配信済みの回答本文。
        library_title : str | None
            確定したライブラリのタイトル。未確定ならNone。
        library_content : str | None
            確定したライブラリの本文。未確定ならNone。
        input_tokens : int
            入力トークン数。
        output_tokens : int
            出力トークン数。

        Returns
        -------
        tuple[MessageContentResponse | None, bool]
            保存したメッセージ内容（失敗時はNone）と、いずれかの保存が失敗したか。
        """
        persist_failed = False
        # 失敗時にNoneを代入するため、事前に`| None`を明示しておく
        # （型注釈がないと最初の代入式からMessageContentResponse確定型と
        # 推論され、後続のNone代入が型エラーになる）。
        content_response: MessageContentResponse | None
        try:
            content_response = await MessageService._persist_message_content(
                tenant_id=tenant_id,
                message_id=message_id,
                room_id=room_id,
                question=question_text,
                answer=answer_text,
                content_status=content_status,
                attachment_files=attachment_files,
                context=rag_context or None,
                reference_paths=reference_paths,
                existing_content_id=existing_content_id,
            )
        except Exception:
            logger.exception("メッセージ内容の永続化に失敗しました")
            content_response = None
            persist_failed = True

        if (
            content_response is not None
            and library_title is not None
            and library_content is not None
            and content_status == MessageContentStatus.OK
        ):
            try:
                await MessageService._persist_library(
                    tenant_id=tenant_id,
                    message_id=message_id,
                    user_id=user_id,
                    title=library_title,
                    content=library_content,
                )
            except Exception:
                logger.exception("ライブラリの永続化に失敗しました")
                persist_failed = True
        # メッセージ内容の永続化に失敗しても、Azureで既に消費したトークンは
        # 記録する。
        try:
            await MessageService._persist_token_usage(
                tenant_id=tenant_id,
                user_id=user_id,
                room_id=room_id,
                message_id=message_id,
                model_name=model_name,
                endpoint_type=model_endpoint_type,
                token_weight=token_weight,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                credit_settings=credit_settings,
                embedding_tokens=embedding_tokens,
                embedding_token_weight=embedding_token_weight,
            )
        except Exception:
            logger.exception("トークン使用量の永続化に失敗しました")
            persist_failed = True
        return content_response, persist_failed

    async def event_stream() -> AsyncIterator[bytes]:
        """LLM（Azure OpenAI/Bedrock）の応答をSSEイベントへ変換しつつ配信し、完了後に永続化する。

        永続化（`_persist_message_content`・`_persist_token_usage`）は`finally`で
        実行し、クライアントが切断してStarletteがこのジェネレータを`aclose()`する
        （`GeneratorExit`は`BaseException`のサブクラスであり`except Exception`では
        捕捉できない）場合でも、Azureで既に消費したトークンの記録・応答の永続化が
        必ず行われるようにする。ただし`GeneratorExit`処理中は`yield`できないため、
        `message_content`イベントの送出はストリームが正常に完了/エラー終了した場合のみ行う。

        `create_library=true`の場合は、`text_delta`の代わりに`LibraryStreamRouter`
        経由でタイトル/本文/補足コメントの3区分に振り分けて配信する。補足コメント
        区間のテキストのみ`answer_text`へ積算し、`MessageContent.answer`として
        永続化する（コメントが空ならデフォルトの案内文を使う）。ライブラリ自体の
        永続化は、移植元同様ストリーミングが正常に完了した場合のみ行う。
        """
        input_tokens = 0
        output_tokens = 0
        answer_text = ""
        content_status = MessageContentStatus.OK
        stream_finished = False
        router = LibraryStreamRouter() if create_library else None
        library_title: str | None = None
        library_content: str | None = None
        try:
            # temperature・max_tokensは`MessageContentCreateRequest`に含めていない
            # （`01_要件定義.md`のスコープ外）ため、Issue #88の`LlmChatRequest`の
            # デフォルト値(temperature=0.0)に合わせて固定値で呼び出す。将来モデル別に
            # 調整したい場合は`AIModel`側にデフォルト値を持たせる形での対応を検討する。
            if model_endpoint_type == AIModelEndpointType.AZURE_OPENAI_CHAT:
                chat_stream = AzureLlmChatClient.stream_chat(
                    endpoint_url,
                    api_key,
                    deploy_name,
                    chat_messages,
                    0.0,
                    None,
                    tools,
                    response_format_param,
                )
            else:
                # Bedrockは上限が必須のため、AIモデルの上限を使う（移植元も
                # メッセージ送信ではAIモデルの上限で呼び出す）。responseFormatは
                # JSON出力指示の前置で対応する（LLMチャットAPIと同じ）。
                chat_stream = BedrockLlmChatClient.stream_chat(
                    endpoint_url,
                    api_key,
                    deploy_name,
                    chat_messages,
                    0.0,
                    model_max_tokens,
                    tools,
                )
            async for chunk in chat_stream:
                if chunk.text_delta is not None:
                    if router is not None:
                        for kind, text in router.feed(chunk.text_delta):
                            if kind == "comment":
                                answer_text += text
                                yield sse_event("text_delta", {"text": text})
                            else:
                                yield sse_event(f"library_{kind}_delta", {"text": text})
                    else:
                        answer_text += chunk.text_delta
                        yield sse_event("text_delta", {"text": chunk.text_delta})
                if chunk.input_tokens is not None:
                    input_tokens = chunk.input_tokens
                if chunk.output_tokens is not None:
                    output_tokens = chunk.output_tokens

            if router is not None:
                for kind, text in router.flush():
                    if kind == "comment":
                        answer_text += text
                        yield sse_event("text_delta", {"text": text})
                    else:
                        yield sse_event(f"library_{kind}_delta", {"text": text})
                library_title = (router.final_title() or DEFAULT_LIBRARY_TITLE)[
                    :LIBRARY_TITLE_MAX_LENGTH
                ]
                library_content = router.final_content()
                if not answer_text.strip():
                    answer_text = f"「{library_title}」を作成しました"
                    yield sse_event("text_delta", {"text": answer_text})

            yield sse_event(
                "message_stop",
                {"inputTokens": input_tokens, "outputTokens": output_tokens},
            )
            stream_finished = True
        except Exception as e:
            # SSEは開始後にHTTPステータスでエラーを返せないため、専用イベントとして
            # クライアントへ通知したうえで、ERRORステータスのMessageContentとして
            # 永続化する（クライアントがエラー後も応答IDを認識できるようにするため）。
            # 既に配信済みのanswer_text（部分的な回答）は上書きせず保持し、内部の
            # 例外メッセージが回答内容としてクライアントへ露出・永続化されないようにする。
            logger.exception("メッセージ送信中にエラーが発生しました")
            content_status = MessageContentStatus.ERROR
            yield sse_event("error", {"message": str(e)})
            stream_finished = True
        finally:
            # 保存処理（DB障害・再生成対象の競合削除など）が失敗しても、ここで例外を
            # 伝播させるとfinally節の途中で処理が打ち切られ、後続の永続化やerror
            # イベント送出が行われないまま接続が切れてしまう。移植元
            # (`streamAndPersist`の一番外側のcatchで`sendSseError`)に合わせ、
            # 保存処理ごとに例外を捕捉してログに残し、1つでも失敗したら
            # message_contentイベントの代わりにerrorイベントを送る（後段）。
            #
            # クライアントが切断すると、Starletteはこのストリームのタスクを
            # キャンセルする。`finally`内の`await`も中断されるため、保存は
            # キャンセルされない別タスクで実行する（移植元が別スレッドで
            # 保存するのと同じ、切断の影響を受けない保存）。
            content_response, persist_failed = await run_shielded(
                persist_after_stream(
                    content_status,
                    answer_text,
                    library_title,
                    library_content,
                    input_tokens,
                    output_tokens,
                )
            )
            if stream_finished and content_response is not None and not persist_failed:
                # attachmentFilesの`data`がbytesの場合、素の.model_dump()では
                # json.dumpsがシリアライズできないため、mode="json"でBase64
                # 文字列へ変換してから渡す。
                # 移植元`SseCreateMessageContentResponseEvent`と同じく、メッセージ
                # 内容を`data`に入れた`message_content`イベントとして送る。
                yield sse_event(
                    "message_content",
                    {"data": content_response.model_dump(mode="json")},
                )
            elif stream_finished:
                # 移植元は保存処理の失敗を一番外側のcatchで受け、message_contentを
                # 送らずにerrorイベントだけを送って終える。内部の例外内容はログにのみ
                # 残し、固定文言で通知する。
                yield sse_event("error", {"message": _PERSIST_ERROR_MESSAGE})

    return StreamingResponse(event_stream(), media_type="text/event-stream")
