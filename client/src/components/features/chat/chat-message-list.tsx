import { useEffect, useRef } from "react";
import "./chat-message-list.css";
import {
  useMessagesStore,
  useVersionInfoByMessageId,
} from "@/store/messages-store";
import type { Message } from "@/types/chat/message.type";
import { ChatMessageItem, type RatingDirection } from "./chat-message-item";
import { ChatMessageLogo } from "./chat-message-logo";

interface ChatMessageListProps {
  messages: Message[];
  isLoading?: boolean;
  isReadOnly?: boolean;
  isNewChat?: boolean;
  assistantDescription?: string;
  onCopy?: (messageId: string) => void;
  onRegenerate?: (messageId: string) => void;
  onDelete?: (messageId: string) => void;
  onRate?: (data: { messageId: string; rating: RatingDirection }) => void;
  onEditSubmit?: (data: { messageId: string; newText: string }) => void;
}

/**
 * 最下部へスクロールするかを決めるキーを作る。
 *
 * Parameters
 * ----------
 * messages : Message[]
 *     表示中のメッセージ一覧
 * isLoading : boolean
 *     履歴の読み込み中か
 *
 * Returns
 * -------
 * string
 *     件数・末尾の ID・状態・回答と推論の長さ・読み込み中かをつないだ文字列
 */
function buildScrollKey(messages: Message[], isLoading: boolean): string {
  const last = messages[messages.length - 1] as Message | undefined;
  const reasoningLength =
    last?.reasoning?.sections.reduce(
      (sum, s) => sum + s.summary.length + s.detail.length,
      0,
    ) ?? 0;
  return [
    messages.length,
    last?.id,
    last?.status,
    last?.answer.length,
    reasoningLength,
    isLoading,
  ].join("|");
}

/** 移植元 `<app-chat-message-list>`。メッセージの一覧。末尾が変わったときだけ末尾までスクロールする */
export function ChatMessageList({
  messages,
  isLoading = false,
  isReadOnly = false,
  isNewChat = false,
  assistantDescription = "",
  onCopy,
  onRegenerate,
  onDelete,
  onRate,
  onEditSubmit,
}: ChatMessageListProps) {
  const versionInfoByMessageId = useVersionInfoByMessageId();
  const scrollContainerRef = useRef<HTMLDivElement | null>(null);

  // 評価などで配列だけが作り直されたときに最下部へ飛ばないよう、末尾の変化（追加・回答と推論の伸び・状態・生成中か）だけを見る（NAW-1459）
  const scrollKey = buildScrollKey(messages, isLoading);

  useEffect(() => {
    // 描画が終わってから末尾へ移す（移植元は setTimeout 0）
    const timer = setTimeout(() => {
      const el = scrollContainerRef.current;
      if (el) el.scrollTop = el.scrollHeight;
    }, 0);
    return () => clearTimeout(timer);
  }, [scrollKey]);

  if (messages.length === 0 && !isLoading) {
    return (
      <ChatMessageLogo
        isNewChat={isNewChat}
        assistantDescription={assistantDescription}
      />
    );
  }

  return (
    <div className="chat-page-messages" ref={scrollContainerRef}>
      <div className="chat-page-messages-wrapper">
        {messages.map((message) => {
          const key = message.messageId || message.id;
          const versionInfo = versionInfoByMessageId.get(key) ?? null;
          return (
            <ChatMessageItem
              key={message.id}
              message={message}
              versionInfo={versionInfo}
              isReadOnly={isReadOnly}
              onCopy={onCopy}
              onRegenerate={onRegenerate}
              onDelete={onDelete}
              onRate={onRate}
              onEditSend={(newText) =>
                onEditSubmit?.({ messageId: key, newText })
              }
              onPrevVersion={() => {
                if (versionInfo)
                  useMessagesStore
                    .getState()
                    .switchVersion(versionInfo.groupKey, "prev");
              }}
              onNextVersion={() => {
                if (versionInfo)
                  useMessagesStore
                    .getState()
                    .switchVersion(versionInfo.groupKey, "next");
              }}
            />
          );
        })}
      </div>
    </div>
  );
}
