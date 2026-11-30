"""LLM チャットのサービスが共通で使う、小さな純粋関数と定数。

`message_service` と `llm_chat_service` は「service が別の service を呼ばない」規約のため、
共通の部分をここに置く。
"""

from app.core.library_stream_router import LIBRARY_USER_INSTRUCTION_PREFIX
from app.core.llm_client import ChatMessage
from app.core.llm_client import ToolConfig as CoreToolConfig
from app.schemas.message import ToolConfig as SchemaToolConfig
from app.schemas.response_format import ResponseFormatRequest

# responseFormat指定時にメッセージ列の先頭へ前置する固定指示文。移植元Java版
# `OpenAiLlmChatAdapter`に対応する。OpenAIのJSONモードは、メッセージ内に"json"という
# 語を含めることが要件のため、この指示文の前置が必須となる。
JSON_RESPONSE_INSTRUCTION = "回答は JSON 形式で出力してください。"

# ライブラリ生成用固定システムプロンプトの種別キー(system_prompt_templates.type)。
LIBRARY_PROMPT_TYPE = "LIBRARY"

# タイトルの最大長。移植元`LibraryEntity`のカラム定義(255文字)に合わせて切り詰める。
LIBRARY_TITLE_MAX_LENGTH = 255


def build_llm_response_format(
    response_format: ResponseFormatRequest | None,
) -> dict | None:
    """responseFormat指定をAzure OpenAI呼び出し用のresponse_format辞書へ変換する。

    移植元同様、typeの値(json_object/json_schema)によらず常にJSONモード
    (`{"type": "json_object"}`)として扱う。json_schemaによる構造強制は移植元でも
    未実装のため踏襲しない（`docs/issue-100/01_要件定義.md`参照）。

    Parameters
    ----------
    response_format : ResponseFormatRequest | None
        リクエストのresponseFormat指定。

    Returns
    -------
    dict | None
        Azure OpenAI呼び出し用のresponse_format辞書。未指定の場合はNone。
    """
    if response_format is None:
        return None
    return {"type": "json_object"}


def prepend_json_response_instruction(
    messages: list[ChatMessage], response_format: ResponseFormatRequest | None
) -> list[ChatMessage]:
    """responseFormat指定時、JSON出力を促すsystemメッセージを先頭に追加する。

    Parameters
    ----------
    messages : list[ChatMessage]
        会話履歴。
    response_format : ResponseFormatRequest | None
        リクエストのresponseFormat指定。未指定なら何もしない。

    Returns
    -------
    list[ChatMessage]
        指示文を前置した会話履歴。
    """
    if response_format is None:
        return messages
    return [ChatMessage(role="system", content=JSON_RESPONSE_INSTRUCTION), *messages]


def to_core_tool_configs(
    tools: list[SchemaToolConfig] | None,
) -> list[CoreToolConfig] | None:
    """リクエストスキーマの`ToolConfig`をLLM呼び出しクライアント用の`ToolConfig`へ変換する。

    Parameters
    ----------
    tools : list[SchemaToolConfig] | None
        リクエストで指定されたツール設定一覧。

    Returns
    -------
    list[CoreToolConfig] | None
        LLM呼び出しクライアント用のツール設定一覧。`tools`が空またはNoneの場合はNone。
    """
    if not tools:
        return None
    return [
        CoreToolConfig(
            name=tool.name,
            server_label=tool.server_label,
            server_url=tool.server_url,
            require_approval=tool.require_approval,
            authorization=tool.authorization,
            headers=tool.headers,
            allowed_tools=tool.allowed_tools,
        )
        for tool in tools
    ]


def apply_additional_prompt(
    messages: list[ChatMessage], additional_prompt: str | None
) -> list[ChatMessage]:
    """末尾から見て最後の"user"ロール発話の前に追加プロンプトを前置する。

    移植元Java版`applyAdditionalPromptToLastUserTurn`に対応する。単純に配列末尾の
    発話を書き換えるのではなく、末尾から遡って最初に見つかった"user"ロールの発話
    （大文字小文字を区別しない）に適用する。該当する発話がない場合は何もしない。

    Parameters
    ----------
    messages : list[ChatMessage]
        会話履歴。
    additional_prompt : str | None
        前置きするプロンプト。未指定・空白のみなら何もしない。

    Returns
    -------
    list[ChatMessage]
        追加プロンプト適用後の会話履歴。
    """
    if not additional_prompt or not additional_prompt.strip():
        return messages
    for index in range(len(messages) - 1, -1, -1):
        if messages[index].role.lower() == "user":
            updated = list(messages)
            updated[index] = ChatMessage(
                role=messages[index].role,
                content=f"{additional_prompt}\n\n{messages[index].content}",
            )
            return updated
    return messages


def apply_library_instruction_to_last_user_turn(
    messages: list[ChatMessage],
) -> list[ChatMessage]:
    """ライブラリ生成時のみ、末尾から見て最後の"user"ロール発話の先頭に固定の指示を前置する。

    移植元Java版`applyLibraryInstructionToLastUserTurn`に対応する。
    `apply_additional_prompt`で結合済みの発話にさらに被せる想定のため、必ずその後に呼ぶ。
    また、添付ファイルの付与でcontentがマルチモーダルのリストになると文字列として
    結合できなくなるため、添付ファイルの付与より前に呼ぶ。

    Parameters
    ----------
    messages : list[ChatMessage]
        会話履歴。

    Returns
    -------
    list[ChatMessage]
        指示前置後の会話履歴。該当する"user"ロール発話がない場合はそのまま返す。
    """
    for index in range(len(messages) - 1, -1, -1):
        if messages[index].role.lower() == "user":
            updated = list(messages)
            updated[index] = ChatMessage(
                role=messages[index].role,
                content=f"{LIBRARY_USER_INSTRUCTION_PREFIX}{messages[index].content}",
            )
            return updated
    return messages


def downgrade_system_turns_to_user(messages: list[ChatMessage]) -> list[ChatMessage]:
    """ライブラリ生成時、クライアント由来の"system"ロール発話を"user"へ降格する。

    移植元Java版`CreateMessageContentViewModel.getChatHistoryMessages`のcreateLibrary分岐
    （ルームのメッセージ送信）、および`buildSpringAiMessages`の`downgradeSystemToUser`
    （LLMチャットAPI）に対応する。ライブラリ用システムプロンプトより後ろに別のsystem発話が
    並ぶと出力形式が不安定になるため、クライアント由来のsystem発話はuserへ降格する。

    Parameters
    ----------
    messages : list[ChatMessage]
        会話履歴。

    Returns
    -------
    list[ChatMessage]
        system発話をuserへ降格した会話履歴。
    """
    return [
        ChatMessage(role="user", content=message.content)
        if message.role.lower() == "system"
        else message
        for message in messages
    ]
