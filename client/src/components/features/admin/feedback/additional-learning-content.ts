import type { FeedbackItem, SatisfactionFeedbackItem } from '@/types/admin/feedback.types';
import type { MessageContentApiItem } from '@/types/chat/message-api.type';

/**
 * 追加学習に送るファイルの本文。移植元 `additional-learning-content.ts` の文言を変えない
 * （学習データとして保存される日本語で、画面の言語切り替えには従わない）。
 */
export function buildAccuracyAdditionalLearningContent(
  item: FeedbackItem,
  /** 回答元から取った原文。渡したときは一覧の概要ではなくこちらを学習する */
  source?: Pick<MessageContentApiItem, 'question' | 'answer'>,
): File {
  const question = source ? source.question : item.questionSummary;
  const answer = source ? source.answer : item.answerSummary;
  const markdown = [
    '# 追加学習',
    '',
    `- フィードバックID: ${item.id}`,
    '',
    '## 質問',
    question || '-',
    '',
    '## 回答',
    answer || '-',
    '',
  ].join('\n');

  return new File([markdown], `追加学習_${item.id}.md`, {
    type: 'text/markdown',
  });
}

function requireRoomId(item: SatisfactionFeedbackItem): string {
  if (!item.roomId) {
    throw new Error('Satisfaction feedback item requires roomId for additional learning.');
  }
  return item.roomId;
}

export function buildSatisfactionAdditionalLearningContent(
  item: SatisfactionFeedbackItem,
  contents: MessageContentApiItem[],
): File {
  const roomId = requireRoomId(item);
  const conversation = contents.flatMap((content) => [
    '## 質問',
    content.question || '-',
    '',
    '## 回答',
    content.answer || '-',
    '',
  ]);
  const markdown = [
    '# 追加学習',
    '',
    `- フィードバックID: ${item.id}`,
    `- ルームID: ${roomId}`,
    `- ルーム名: ${item.roomName}`,
    `- ユーザー: ${item.userName}`,
    `- 評価: ${item.satisfaction}`,
    item.updatedAt ? `- 更新日時: ${item.updatedAt}` : undefined,
    '',
    ...conversation,
  ]
    .filter((line): line is string => line !== undefined)
    .join('\n');

  return new File([markdown], `追加学習_ルーム_${roomId}.md`, {
    type: 'text/markdown',
  });
}
