"""LLMチャットAPI(SSEストリーミング応答)のビジネスロジック。

移植元(Spring Boot)の`LlmChatService`に対応する。添付ファイル(`attachmentFiles`)は
issue-97で、tools（web_search/mcp）はissue-98で、ライブラリ生成（createLibrary）は
issue-99で、response_formatはissue-100で対応済み（`docs/issue-100/01_要件定義.md`参照）。
リクエスト形式（multipart・発話ごとの添付ファイル紐付け）とSSE形式はissue-224で
移植元に揃えた（`docs/issue-224/01_要件定義.md`参照）。
"""

import logging
from collections.abc import AsyncIterator
from uuid import UUID

from fastapi import HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.attachment_media import build_user_content
from app.core.config import LlmCreditSettings, get_llm_credit_settings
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
from app.core.database import get_session_maker
from app.core.library_stream_router import (
    DEFAULT_LIBRARY_TITLE,
    LibraryStreamRouter,
)
from app.core.llm_client import (
    AzureLlmChatClient,
    BedrockLlmChatClient,
    ChatMessage,
    cap_max_tokens,
)
from app.core.room_access import require_owned_room
from app.core.shielded import run_shielded
from app.core.sse import sse_event
from app.core.token_usage_credit import (
    input_credits,
    output_credits,
    positive_token_weight,
)
from app.models.ai_model import CHAT_TENANT_ENDPOINT_TYPES, AIModelEndpointType
from app.models.library import Library
from app.models.token_usage import TokenUsage
from app.models.user import User
from app.repositories.ai_model_repository import AIModelRepository
from app.repositories.library_repository import LibraryRepository
from app.repositories.message_repository import MessageRepository
from app.repositories.system_prompt_template_repository import (
    SystemPromptTemplateRepository,
)
from app.repositories.tenant_endpoint_repository import TenantEndpointRepository
from app.schemas.attachment import AttachmentFile
from app.schemas.llm import LlmChatRequest, LlmChatTurn

logger = logging.getLogger(__name__)


class LlmChatService:
    """ルームに紐づかないLLMチャットのストリーミング生成を行うサービス。"""

    @staticmethod
    async def stream_chat(
        tenant_id: str,
        current_user: User,
        req: LlmChatRequest,
        session: AsyncSession,
    ) -> StreamingResponse:
        """LLMチャットを呼び出し、応答をSSEでストリーミング返却する。

        クレジット上限チェック・AIModel/TenantEndpoint解決・messageId解決は、
        ここで注入された`session`を使い、ストリーミング開始前に行う。ストリーミング
        完了後のトークン使用量永続化は、`session`のライフサイクル
        （StreamingResponse返却後にリクエストのDIスコープが終了しうる）とは独立させる
        必要があるため、新規セッションで行う。

        Parameters
        ----------
        tenant_id : str
            テナントID。
        current_user : User
            認証済みユーザー。
        req : LlmChatRequest
            チャットリクエスト。
        session : AsyncSession
            非同期DBセッション（呼び出し前のDB検証にのみ使用する）。

        Returns
        -------
        StreamingResponse
            `text/event-stream`のストリーミングレスポンス。

        Raises
        ------
        HTTPException
            クレジット上限超過時は429、指定deployNameのチャット用
            AIモデル（Azure OpenAI/Bedrock）が存在しない・テナントにそのモデル種別に
            対応するチャット用エンドポイントが存在しない・
            createLibrary=trueなのにmessageId未指定・発話の`attachments`に
            アップロードされていないファイル名がある・Bedrockのモデルで
            非対応のパラメータ（tools）が指定された場合は400、指定messageIdが
            テナント内に存在しない場合は404、所属ルームの所有者でない場合は403を返す。
        """
        if req.createLibrary and not req.messageId:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="ライブラリを生成するには、保存先のメッセージ ID（messageId）を指定してください。",
            )

        await enforce_within_quota(tenant_id, session)

        ai_model = await AIModelRepository.find_by_name_and_endpoint_types(
            req.deployName, CHAT_TENANT_ENDPOINT_TYPES.keys(), session
        )
        if ai_model is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"指定された deployName の AI モデルが見つかりません: {req.deployName}",
            )
        tenant_endpoint_type = CHAT_TENANT_ENDPOINT_TYPES[ai_model.endpoint_type]

        endpoints = await TenantEndpointRepository.find_by_tenant_id_and_type(
            tenant_id, tenant_endpoint_type, session
        )
        if not endpoints:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="チャット用のテナントエンドポイントが見つかりません。",
            )
        # 複数存在する場合は移植元同様にidが最小のものを採用する。
        tenant_endpoint = min(endpoints, key=lambda endpoint: endpoint.id)

        room_id: str | None = None
        message_id_for_usage: str | None = None
        if req.messageId:
            message = await MessageRepository.find_by_tenant_id_and_id(
                tenant_id, req.messageId, session
            )
            if message is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="指定された messageId のメッセージが見つかりません。",
                )
            # 移植元Java版はここでルーム所有権を検証していないが、他の
            # メッセージ関連エンドポイント（message_service.py等）と同様に
            # 所有権のないメッセージIDが指定された場合のなりすまし・情報漏えいを
            # 防ぐため、本ポートでは所有権チェックを追加する（`01_要件定義.md`参照）。
            await require_owned_room(tenant_id, current_user, message.room_id, session)
            room_id = message.room_id
            message_id_for_usage = message.id

        tools = to_core_tool_configs(req.tools)
        if ai_model.endpoint_type == AIModelEndpointType.BEDROCK_CHAT:
            # ストリーミング開始後に失敗するとSSEのerrorとしてしか返せないため、
            # Bedrockで扱えないパラメータは開始前に400で拒否する。エンドポイント・
            # messageIdの存在確認や所有者確認（404/403）を優先するため、それらの後に行う。
            try:
                BedrockLlmChatClient.validate_request(tools)
            except ValueError as e:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)
                ) from e

        chat_messages = apply_additional_prompt(
            [
                ChatMessage(role=turn.role, content=turn.content)
                for turn in req.messages
            ],
            req.additionalPrompt,
        )
        if req.createLibrary:
            # attachmentFiles適用より前に行う。build_user_content適用後はcontentが
            # マルチモーダルのリストになりうり、その後にf-string結合すると壊れるため。
            chat_messages = downgrade_system_turns_to_user(
                apply_library_instruction_to_last_user_turn(chat_messages)
            )
        chat_messages = LlmChatService._apply_attachment_files(
            chat_messages, req.messages, req.attachmentFiles
        )

        if req.createLibrary:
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

        chat_messages = prepend_json_response_instruction(
            chat_messages, req.responseFormat
        )
        response_format_param = build_llm_response_format(req.responseFormat)

        credit_settings = get_llm_credit_settings()
        endpoint_url = tenant_endpoint.endpoint
        api_key = tenant_endpoint.api_key
        deploy_name = req.deployName
        temperature = req.temperature
        max_tokens = cap_max_tokens(req.maxTokens, ai_model.max_tokens)
        user_id = current_user.id
        model_name = ai_model.name
        model_endpoint_type = ai_model.endpoint_type
        model_max_tokens = ai_model.max_tokens
        token_weight = positive_token_weight(float(ai_model.token_weight))
        create_library = req.createLibrary
        library_tenant_id = tenant_id
        library_message_id = message_id_for_usage

        async def persist_after_stream(
            library_title: str | None,
            library_content: str | None,
            input_tokens: int,
            output_tokens: int,
        ) -> None:
            """ストリーム配信後に、ライブラリとトークン使用量を永続化する。

            各保存の失敗はログに残すだけで、呼び出し元へは伝播させない。

            Parameters
            ----------
            library_title : str | None
                確定したライブラリのタイトル。未確定ならNone。
            library_content : str | None
                確定したライブラリの本文。未確定ならNone。
            input_tokens : int
                入力トークン数。
            output_tokens : int
                出力トークン数。
            """
            if library_title is not None and library_content is not None:
                try:
                    await LlmChatService._persist_library(
                        tenant_id=library_tenant_id,
                        message_id=library_message_id,
                        user_id=user_id,
                        title=library_title,
                        content=library_content,
                    )
                except Exception:
                    logger.exception("ライブラリの永続化に失敗しました")
            try:
                await LlmChatService._persist_token_usage(
                    tenant_id=tenant_id,
                    user_id=user_id,
                    room_id=room_id,
                    message_id=message_id_for_usage,
                    model_name=model_name,
                    endpoint_type=model_endpoint_type,
                    token_weight=token_weight,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    credit_settings=credit_settings,
                )
            except Exception:
                logger.exception("トークン使用量の永続化に失敗しました")

        async def event_stream() -> AsyncIterator[bytes]:
            """LLMの応答をSSEイベントへ変換しつつ配信する。

            `createLibrary=true`の場合は、`text_delta`の代わりに`LibraryStreamRouter`
            経由でタイトル/本文/補足コメントの3区分に振り分けて配信し、完了後に
            ライブラリを新規永続化する。
            """
            input_tokens = 0
            output_tokens = 0
            router = LibraryStreamRouter() if create_library else None
            library_title: str | None = None
            library_content: str | None = None
            if model_endpoint_type == AIModelEndpointType.AZURE_OPENAI_CHAT:
                chat_stream = AzureLlmChatClient.stream_chat(
                    endpoint_url,
                    api_key,
                    deploy_name,
                    chat_messages,
                    temperature,
                    max_tokens,
                    tools,
                    response_format_param,
                )
            else:
                chat_stream = BedrockLlmChatClient.stream_chat(
                    endpoint_url,
                    api_key,
                    deploy_name,
                    chat_messages,
                    temperature,
                    # Bedrockは上限が必須のため、未指定時はAIモデルの上限を使う。
                    max_tokens if max_tokens is not None else model_max_tokens,
                    tools,
                )
            try:
                async for chunk in chat_stream:
                    if chunk.text_delta is not None:
                        if router is not None:
                            for kind, text in router.feed(chunk.text_delta):
                                event = (
                                    "text_delta"
                                    if kind == "comment"
                                    else f"library_{kind}_delta"
                                )
                                yield sse_event(event, {"text": text})
                        else:
                            yield sse_event("text_delta", {"text": chunk.text_delta})
                    if chunk.input_tokens is not None:
                        input_tokens = chunk.input_tokens
                    if chunk.output_tokens is not None:
                        output_tokens = chunk.output_tokens

                if router is not None:
                    for kind, text in router.flush():
                        event = (
                            "text_delta"
                            if kind == "comment"
                            else f"library_{kind}_delta"
                        )
                        yield sse_event(event, {"text": text})
                    # 永続化(`_persist_library`)自体は`finally`で行う。ここで確定させて
                    # おくことで、直後の`yield`中にクライアントが切断してGeneratorExitが
                    # 送出された場合でも、`finally`到達時点でタイトル・本文が確定済みなら
                    # ライブラリが永続化される(message_service.pyの同様の堅牢性方針を踏襲)。
                    library_title = (router.final_title() or DEFAULT_LIBRARY_TITLE)[
                        :LIBRARY_TITLE_MAX_LENGTH
                    ]
                    library_content = router.final_content()
                    comment = router.final_comment()
                    if not comment:
                        yield sse_event(
                            "text_delta", {"text": f"「{library_title}」を作成しました"}
                        )

                yield sse_event(
                    "message_stop",
                    {"inputTokens": input_tokens, "outputTokens": output_tokens},
                )
            except Exception as e:
                # SSEは開始後にHTTPステータスでエラーを返せないため、専用イベントとして
                # クライアントへ通知する（例外を握り潰すのではなく、ログに残したうえで
                # クライアントへ伝わる形に変換する）。ライブラリ生成が正常完了した場合のみ
                # 永続化する移植元の挙動に合わせ、エラー時はライブラリを永続化しない
                # （`library_title`/`library_content`はflush後にのみ設定されるため、
                # 生成完了前の例外では自動的に永続化がスキップされる）。
                logger.exception("LLMチャット呼び出し中にエラーが発生しました")
                yield sse_event("error", {"message": str(e)})
            finally:
                # 移植元(`LlmChatService.streamAndPersist`)はmessage_stop/errorを送って
                # ストリームを閉じた後にトークン使用量を永続化するため、その失敗は
                # クライアントへ通知しない。ここで例外を伝播させると、送信済みのイベントの
                # 後で接続が異常終了してしまうため、ログに残してストリームを正常に閉じる。
                # なお移植元の最新版はこのAPIでライブラリを永続化しない(local-server側で
                # 登録する)ため、ライブラリの永続化失敗の扱いに移植元の根拠はない。
                # トークン使用量と同じくログのみとし、トークン使用量の記録は続ける。
                #
                # クライアントが切断すると、Starletteはこのストリームのタスクを
                # キャンセルする。`finally`内の`await`も中断されるため、保存は
                # キャンセルされない別タスクで実行する（移植元が別スレッドで
                # 保存するのと同じ、切断の影響を受けない保存）。
                await run_shielded(
                    persist_after_stream(
                        library_title, library_content, input_tokens, output_tokens
                    )
                )

        return StreamingResponse(event_stream(), media_type="text/event-stream")

    @staticmethod
    def _apply_attachment_files(
        messages: list[ChatMessage],
        turns: list[LlmChatTurn],
        files: list[AttachmentFile],
    ) -> list[ChatMessage]:
        """各"user"ロール発話に、`attachments`のファイル名で指定された添付ファイルを付与する。

        移植元Java版`indexAttachmentFiles`/`buildUserMessage`に対応する。アップロード
        されたファイルをファイル名で引けるようにし（空のファイルは除外する。同名ファイルは
        `LlmChatRequest`の検証で拒否済み）、元の発話の`role`が"user"（前後の空白・
        大文字小文字を区別しない）のものだけに付与する。
        ライブラリ生成でsystemからuserへ降格した発話には付与しない（移植元はsystem発話を
        添付なしのuser発話へ変換するため）。

        Parameters
        ----------
        messages : list[ChatMessage]
            `turns`から1対1で作った会話履歴（追加プロンプト・ライブラリ用指示・
            system発話の降格を適用済み。contentはすべてstr）。
        turns : list[LlmChatTurn]
            リクエストの会話履歴（添付ファイル名・元のroleの参照に使う）。
        files : list[AttachmentFile]
            アップロードされた添付ファイル一覧。

        Returns
        -------
        list[ChatMessage]
            添付ファイル付与後の会話履歴。

        Raises
        ------
        HTTPException
            発話の`attachments`に、アップロードされていないファイル名が
            ある場合は400を返す。
        """
        files_by_name = {file.name: file for file in files if file.data}

        updated: list[ChatMessage] = []
        for message, turn in zip(messages, turns, strict=True):
            # 移植元`buildSpringAiMessages`と同じく、前後の空白を除いてroleを判定する。
            if turn.role.strip().lower() != "user" or not turn.attachments:
                updated.append(message)
                continue
            missing = [name for name in turn.attachments if name not in files_by_name]
            if missing:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"messages 内の添付ファイル名に一致するファイルがありません: {missing[0]}",
                )
            # 添付ファイル付与前のcontentは常にstrである（マルチモーダル化するのは本メソッドのみ）。
            assert isinstance(message.content, str)
            updated.append(
                ChatMessage(
                    role=message.role,
                    content=build_user_content(
                        message.content,
                        [files_by_name[name] for name in turn.attachments],
                    ),
                )
            )
        return updated

    @staticmethod
    async def _persist_library(
        *,
        tenant_id: str,
        message_id: str | None,
        user_id: UUID,
        title: str,
        content: str,
    ) -> None:
        """生成したライブラリを新規セッションで永続化する（移植元`persistLibraryInNewTransaction`相当）。

        Parameters
        ----------
        tenant_id : str
            テナントID。
        message_id : str | None
            紐づくメッセージID(`createLibrary=true`時は必須のため非None)。
        user_id : UUID
            生成したユーザーのID。
        title : str
            確定したタイトル(255文字以内に切り詰め済み)。
        content : str
            確定した本文(md)。
        """
        if message_id is None:
            # createLibrary=trueの場合、stream_chat冒頭のバリデーションでmessageId
            # 必須としているため実際には到達しないが、型上のNoneガードとして残す。
            logger.error("ライブラリ生成に必要なmessageIdが解決できませんでした")
            return
        session_maker = get_session_maker()
        async with session_maker() as new_session:
            await LibraryRepository.create_with_content(
                Library(
                    tenant_id=tenant_id,
                    message_id=message_id,
                    user_id=user_id,
                    title=title,
                ),
                content,
                new_session,
            )

    @staticmethod
    async def _persist_token_usage(
        *,
        tenant_id: str,
        user_id: UUID,
        room_id: str | None,
        message_id: str | None,
        model_name: str,
        endpoint_type: AIModelEndpointType,
        token_weight: float,
        input_tokens: int,
        output_tokens: int,
        credit_settings: LlmCreditSettings,
    ) -> None:
        """チャット呼び出しのトークン使用量を新規セッションで永続化する。

        ストリーミングを配信する非同期ジェネレータは、エンドポイント関数に注入された
        `AsyncSession`のライフサイクル外で実行されうるため、独立した新規セッションで
        コミットする。

        Parameters
        ----------
        tenant_id : str
            テナントID。
        user_id : UUID
            呼び出したユーザーのID。
        room_id : str | None
            紐づくルームID(messageId未指定時はNone)。
        message_id : str | None
            紐づくメッセージID(messageId未指定時はNone)。
        model_name : str
            呼び出したAIモデル名。
        endpoint_type : AIModelEndpointType
            実際に呼び出したプロバイダのエンドポイント種別。
        token_weight : float
            呼び出したAIモデルの重み係数。
        input_tokens : int
            入力トークン数。
        output_tokens : int
            出力トークン数。
        credit_settings : LlmCreditSettings
            クレジット換算設定。
        """
        if input_tokens <= 0 and output_tokens <= 0:
            return

        token_usage = TokenUsage(
            tenant_id=tenant_id,
            user_id=user_id,
            room_id=room_id,
            message_id=message_id,
            endpoint_type=endpoint_type.value,
            model=model_name,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            input_credits=input_credits(
                input_tokens,
                credit_settings.tokens_per_credit,
                credit_settings.input_credit_weight,
                token_weight,
            ),
            output_credits=output_credits(
                output_tokens, credit_settings.tokens_per_credit, token_weight
            ),
        )
        session_maker = get_session_maker()
        async with session_maker() as new_session:
            new_session.add(token_usage)
            await new_session.commit()
