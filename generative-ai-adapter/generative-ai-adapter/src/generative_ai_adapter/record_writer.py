"""レコードの処理と出力を担当する。"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING

from generative_ai_adapter.domain import RetrievalAnswer
from generative_ai_adapter.waha import ColumnData

if TYPE_CHECKING:
    from generative_ai_adapter.app import App

logger = logging.getLogger("generative_ai_adapter.app")
NORMAL_CHAT_OUTPUT_TYPES = (0, 2)
PLAIN_ANSWER_OUTPUT_TYPE = 2


def write(self: App, record: Sequence[ColumnData]) -> None:
    """1 レコードを処理する（通常 chat か RAG）。

    textData・tools の失敗が先にあれば、それを出力して終わる。

    Parameters
    ----------
    self : App
        対象のアダプター。
    record : Sequence[ColumnData]
        列の値（`set_column_information` の列と同じ順）。

    Raises
    ------
    RuntimeError
        実行・書き込みに失敗したとき。
    WahaPropertyValidationError
        必須のプロパティがない・実行できないプロバイダの
        とき。
    """
    output_path = self._output_path()
    try:
        if self.text_data_failure is not None:
            self._write_failure_message(
                self.text_data_failure.safe_message, output_path
            )
            return
        if self.chat_tools_failure is not None:
            failure = self.chat_tools_failure
            self._write_failure_message(
                f"{failure.code}: {failure.summary}", output_path
            )
            return
        if self._controller is None or self._request_schema_factory is None:
            raise RuntimeError("beforeExecute has not been called")
        if self._output_type() in NORMAL_CHAT_OUTPUT_TYPES:
            logger.info("write: route=chat, outputType=%d", self._output_type())
            self._validate_normal_answer_runtime_properties()
            schema = self._request_schema_factory.create_request_schema(
                self._current_access_credential().model_name,
                record,
                self.column_information,
                self._current_chat_gpt_parameter(),
            )
            self._controller.execute_llm(schema, output_path)
        else:
            logger.info("write: route=rag, outputType=%d", self._output_type())
            schema = self._create_rag_request_schema(record)
            self._controller.execute_llm_with_context(schema, output_path)
    except Exception:
        logger.exception("writeでエラーが発生しました。")
        raise


def write_failure_message(self: App, message: str, output_path: str) -> None:
    """textData・tools の失敗を出力モードに合わせて書く。

    Parameters
    ----------
    self : App
        対象のアダプター。
    message : str
        失敗のメッセージ。
    output_path : str
        出力ファイルのパス。

    Raises
    ------
    RuntimeError
        書けないとき。
    """
    try:
        path = Path(output_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        if self._output_type() == PLAIN_ANSWER_OUTPUT_TYPE:
            path.write_text(message, encoding="utf-8")
        else:
            path.write_text(RetrievalAnswer(answer=message).to_json(), encoding="utf-8")
    except OSError as e:
        raise RuntimeError(
            "TOOLS_FAILURE_WRITE_FAILED: failed to write sanitized failure."
        ) from e
