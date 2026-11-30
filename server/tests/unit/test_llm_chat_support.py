"""`app/core/llm_chat_support.py` のテスト。

ルームのメッセージ送信と LLM チャット API が共通で使う、会話履歴の加工を確かめる。
"""

from app.core.llm_chat_support import apply_additional_prompt
from app.core.llm_client import ChatMessage


class TestApplyAdditionalPrompt:
    """llm_chat_support.apply_additional_prompt のテスト"""

    def test_returns_as_is_when_no_additional_prompt(self) -> None:
        """additionalPrompt未指定ならそのまま返すこと"""
        messages = [ChatMessage(role="user", content="こんにちは")]
        assert apply_additional_prompt(messages, None) == messages

    def test_prepends_to_last_user_turn(self) -> None:
        """末尾がuserロールの場合、その発話に前置すること"""
        messages = [
            ChatMessage(role="system", content="system prompt"),
            ChatMessage(role="user", content="質問1"),
        ]
        result = apply_additional_prompt(messages, "追加指示")

        assert result[0] == messages[0]
        assert result[1] == ChatMessage(role="user", content="追加指示\n\n質問1")

    def test_skips_trailing_non_user_turns_to_find_last_user_turn(self) -> None:
        """末尾がuser以外のロールでも、遡って最後のuser発話に前置すること"""
        messages = [
            ChatMessage(role="user", content="質問1"),
            ChatMessage(role="assistant", content="回答1"),
        ]
        result = apply_additional_prompt(messages, "追加指示")

        assert result[0] == ChatMessage(role="user", content="追加指示\n\n質問1")
        assert result[1] == messages[1]

    def test_returns_as_is_when_no_user_turn_exists(self) -> None:
        """user発話が存在しない場合は何もしないこと"""
        messages = [ChatMessage(role="assistant", content="回答のみ")]
        assert apply_additional_prompt(messages, "追加指示") == messages
