"""生成AI アダプタのプロパティ検証と設定。"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from generative_ai_adapter import property_validation, vendor
from generative_ai_adapter.constants import (
    ImageExplanationMode,
    PropertyIds,
    ReasoningEffort,
    Verbosity,
)

if TYPE_CHECKING:
    from generative_ai_adapter.app import App

MIN_TIMEOUT_SECONDS = 60
MAX_TIMEOUT_SECONDS = 86400
MIN_PORT = 0
MAX_PORT = 65535
NO_PORT = -1
TRUE_VALUE = "1"
LIBRARY_GENERATION_DEFAULT = "0"
LIBRARY_GENERATION_OFF = "1"

_URL_PATTERN = re.compile(r"^(http|https)://.*$", re.DOTALL)
_WINDOWS_PATH_PATTERN = re.compile(r"^[a-zA-Z]:\\.*$", re.DOTALL)
_ALNUM_PATTERN = re.compile(r"^[a-zA-Z0-9]+$")
_OPTIONAL_PROPERTIES = frozenset(
    {
        PropertyIds.MAX_TOKENS,
        PropertyIds.TEMPERATURE,
        PropertyIds.FREQUENCY_PENALTY,
        PropertyIds.PRESENCE_PENALTY,
        PropertyIds.TOP_P,
        PropertyIds.STOP,
        PropertyIds.IMAGE_EXPLANATION_MODE,
        PropertyIds.REASONING_OUTPUT_PATH,
        PropertyIds.TEXT_DATA_JSON_FILE_PATH,
        PropertyIds.RAG_CONTEXT_JSON_ALLOW_ROOT,
        PropertyIds.CHAT_TOOLS_NAME,
        PropertyIds.CHAT_MCP_SERVER_LABEL,
        PropertyIds.CHAT_MCP_SERVER_URL,
        PropertyIds.CHAT_MCP_REQUIRE_APPROVAL,
        PropertyIds.CHAT_TOOLS_JSON_FILE_PATH,
    }
)


def _is_number(value: str) -> bool:
    """Java の Double.parseDouble で読める数値かを返す。

    Parameters
    ----------
    value : str
        文字列。

    Returns
    -------
    bool
        読めれば True。
    """
    try:
        float(value)
    except ValueError:
        return False
    return True


def _java_int(value: str) -> int:
    """Java の Integer.parseInt と同じく、符号付きの 10 進整数だけを読む。

    Parameters
    ----------
    value : str
        文字列。

    Returns
    -------
    int
        整数。

    Raises
    ------
    ValueError
        整数でないとき。
    """
    if not re.fullmatch(r"[+-]?\d+", value):
        raise ValueError(f'For input string: "{value}"')
    return int(value)


def validate_property(prop_id: int, value: str | None) -> bool:
    """プロパティの値の範囲を確かめる（保存時のチェック。ENUM は確かめない）。

    Parameters
    ----------
    prop_id : int
        プロパティ ID。
    value : str | None
        値。

    Returns
    -------
    bool
        正しければ True。

    Raises
    ------
    RuntimeError
        値が不正なとき（移植元と同じメッセージ）。
    ValueError
        タイムアウトが整数でないとき。
    """
    v = value or ""
    if prop_id == PropertyIds.URL:
        if not _URL_PATTERN.match(v):
            raise RuntimeError(
                "生成AI URLに不正な値が入力されています。URLを入力してください。" + v
            )
    elif prop_id == PropertyIds.API_KEY:
        if v == "" or any(ch.isspace() for ch in v):
            raise RuntimeError(
                "生成AI API Keyに不正な値が入力されています。"
                "空白を含まない値を入力してください。"
            )
    elif prop_id == PropertyIds.OUTPUT_DIR:
        if v and not _WINDOWS_PATH_PATTERN.match(v):
            raise RuntimeError(
                "出力先ディレクトリに不正な値が入力されています。"
                "有効なディレクトリパスを入力してください。" + v
            )
    elif prop_id == PropertyIds.REASONING_OUTPUT_PATH:
        if v and not _WINDOWS_PATH_PATTERN.match(v):
            raise RuntimeError(
                "推論出力先ファイルパスに不正な値が入力されています。"
                "有効なファイルパスを入力してください。" + v
            )
    elif prop_id == PropertyIds.PROXY_PORT:
        if v:
            try:
                port = _java_int(v)
            except ValueError:
                raise RuntimeError(
                    "Proxyポート番号に不正な値が入力されています。"
                    "数値を整数で入力してください。" + v
                ) from None
            if port < MIN_PORT or port > MAX_PORT:
                raise RuntimeError(
                    "Proxyポート番号に不正な値が入力されています。"
                    "0~65535の間で指定してください。" + v
                )
    elif prop_id in (PropertyIds.PROXY_ID, PropertyIds.PROXY_PASS):
        label = (
            "Proxy認証ユーザID"
            if prop_id == PropertyIds.PROXY_ID
            else ("Proxy認証パスワード")
        )
        if v and (not _ALNUM_PATTERN.match(v) or " " in v):
            raise RuntimeError(
                f"{label}に不正な値が入力されています。英数字で入力してください。" + v
            )
    elif prop_id in (
        PropertyIds.MAX_TOKENS,
        PropertyIds.TEMPERATURE,
        PropertyIds.FREQUENCY_PENALTY,
        PropertyIds.PRESENCE_PENALTY,
        PropertyIds.TOP_P,
    ):
        if v and not _is_number(v):
            raise RuntimeError("数値を入力してください。" + v)
    elif prop_id == PropertyIds.TIMEOUT_SECONDS:
        timeout = _java_int(v)
        if timeout < MIN_TIMEOUT_SECONDS or timeout > MAX_TIMEOUT_SECONDS:
            raise RuntimeError(
                "タイムアウトの値は60〜86400秒の範囲で指定してください（1分〜1日）"
            )
    return True


def set_property(app: App, prop_id: int, value: str | None) -> None:
    """プロパティを受け取る。任意のプロパティの空の値は無視する。

    Parameters
    ----------
    app : App
        設定を受け取るアダプタ。
    prop_id : int
        プロパティ ID。
    value : str | None
        値。

    Raises
    ------
    ValueError
        数値のプロパティが数値でない、未知のベンダー、
        ライブラリ生成の値が不正なとき。
    """
    if not value and prop_id in _OPTIONAL_PROPERTIES:
        return
    try:
        app._set_property(prop_id, value)
    except property_validation.WahaPropertyValidationError:
        raise
    except ValueError as e:
        if "Invalid SecuAiGent library generation option" in str(e):
            raise
        raise ValueError(
            f"Invalid number format for property ID {prop_id}: {value}"
        ) from e


def _set_property(app: App, prop_id: int, value: str | None) -> None:
    """プロパティを項目に入れる（数値の変換の失敗は呼び出し元で包む）。

    Parameters
    ----------
    app : App
        設定を受け取るアダプタ。
    prop_id : int
        プロパティ ID。
    value : str | None
        値。

    Raises
    ------
    ValueError
        値を変換できないとき。
    """
    text = value or ""
    credential = app.access_credential
    proxy = app.proxy_setting
    parameter = app.chat_gpt_parameter
    match prop_id:
        case PropertyIds.URL:
            credential.url = value
        case PropertyIds.API_KEY:
            credential.api_key = value
        case PropertyIds.MODEL_NAME:
            credential.model_name = value
        case PropertyIds.TENANT_ID:
            credential.tenant_id = None if value is None else value.strip()
        case PropertyIds.USE_PROXY:
            proxy.use_proxy = _java_int(text)
        case PropertyIds.PROXY_HOST:
            proxy.proxy_host = value
        case PropertyIds.PROXY_PORT:
            proxy.proxy_port = NO_PORT if not text else _java_int(text)
        case PropertyIds.USE_PROXY_CRED:
            proxy.use_proxy_cred = text == TRUE_VALUE
        case PropertyIds.PROXY_ID:
            proxy.proxy_id = value
        case PropertyIds.PROXY_PASS:
            proxy.proxy_pass = value
        case PropertyIds.INSECURE_SSL:
            proxy.insecure_ssl_enabled = text == TRUE_VALUE
        case PropertyIds.OUTPUT_DIR:
            app.output_dir = value
        case PropertyIds.REASONING_OUTPUT_PATH:
            app.reasoning_output_path = value
        case PropertyIds.TEXT_DATA_JSON_FILE_PATH:
            app.text_data_json_file_path = value
        case PropertyIds.SECUAIGENT_LIBRARY_GENERATION:
            generation = text.strip()
            if generation in ("", LIBRARY_GENERATION_DEFAULT):
                app.secuaigent_library_generation_off = False
            elif generation == LIBRARY_GENERATION_OFF:
                app.secuaigent_library_generation_off = True
            else:
                raise ValueError(
                    f"Invalid SecuAiGent library generation option: {value}"
                )
        case PropertyIds.RAG_CONTEXT_JSON_ALLOW_ROOT:
            app.rag_context_json_allow_root = value
        case PropertyIds.CHAT_TOOLS_NAME:
            app.chat_tools_name = value
        case PropertyIds.CHAT_MCP_SERVER_LABEL:
            app.chat_mcp_server_label = value
        case PropertyIds.CHAT_MCP_SERVER_URL:
            app.chat_mcp_server_url = value
        case PropertyIds.CHAT_MCP_REQUIRE_APPROVAL:
            app.chat_mcp_require_approval = value
        case PropertyIds.CHAT_TOOLS_JSON_FILE_PATH:
            app.chat_tools_json_file_path = value
        case PropertyIds.MAX_TOKENS:
            parameter.max_tokens = _java_int(text)
        case PropertyIds.TEMPERATURE:
            parameter.temperature = float(text)
        case PropertyIds.FREQUENCY_PENALTY:
            parameter.frequency_penalty = float(text)
        case PropertyIds.PRESENCE_PENALTY:
            parameter.presence_penalty = float(text)
        case PropertyIds.TOP_P:
            parameter.top_p = float(text)
        case PropertyIds.STOP:
            parameter.stop = value
        case PropertyIds.TIMEOUT_SECONDS:
            credential.timeout_seconds = _java_int(text)
        case PropertyIds.VENDOR:
            credential.vendor_name = vendor.get_vendor_name(value)
        case PropertyIds.IMAGE_EXPLANATION_MODE:
            app.image_explanation_mode = ImageExplanationMode.from_string(value)
        case PropertyIds.REASONING_EFFORT:
            parameter.reasoning_effort = ReasoningEffort.from_string(value)
        case PropertyIds.VERBOSITY:
            parameter.verbosity = Verbosity.from_string(value)
