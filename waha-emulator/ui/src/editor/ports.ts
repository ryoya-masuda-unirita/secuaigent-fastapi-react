import type { NodeType, WorkflowKind } from '../api/types';

export type PortType = 'text' | 'file' | 'history' | 'textData' | 'documents' | 'parameters' | 'result';
export interface Port {
  id: string;
  label: string;
  type: PortType;
  description: string;
}

const p = (id: string, label: string, type: PortType, description: string): Port => ({ id, label, type, description });
const CHAT_START: Port[] = [
  p('question', '質問', 'text', 'チャットに入力された質問'),
  p('attachment', '添付ファイル', 'file', 'チャットで添付した先頭のファイル'),
  p('history', '会話履歴', 'history', '同じルームの過去のやり取り'),
  p('textData', '付加情報', 'textData', 'ライブラリ作成やツールなどの設定'),
];
const EMBEDDING_START: Port[] = [
  p('file', 'ファイル', 'file', '学習するファイル、または削除対象の ID'),
  p('parameters', 'パラメータ', 'parameters', '学習・同期のパラメータ'),
];
const OUTPUTS: Record<Exclude<NodeType, 'start'>, Port[]> = {
  llm: [p('answer', '答え', 'text', '生成AI が作った答え')],
  retrieval: [p('text', '文章', 'text', '受け取った文章'), p('documents', '資料', 'documents', '検索で見つかった資料')],
  branch: [p('true', 'はい', 'text', '条件に合った文章'), p('false', 'いいえ', 'text', '条件に合わなかった文章')],
  embedding: [p('result', '操作結果', 'result', '学習・同期・削除の結果')],
  end: [],
};
const INPUTS: Record<NodeType, Port[]> = {
  start: [],
  llm: [
    p('text', '文章', 'text', '指示と合わせて生成AI に送る文章'),
    p('question', '元の質問', 'text', '受け取った文章に加えて送る元の質問'),
    p('attachment', '添付ファイル', 'file', '生成AI に渡すファイル'),
    p('history', '会話履歴', 'history', '生成AI に渡す過去のやり取り'),
    p('textData', '付加情報', 'textData', '生成AI に渡すライブラリやツールの設定'),
    p('documents', '資料', 'documents', '検索で見つけた引用資料'),
  ],
  retrieval: [p('text', '検索する文章', 'text', '資料を探すための文章'), p('textData', '付加情報', 'textData', '検索に渡す付加情報')],
  branch: [p('text', '判定する文章', 'text', '条件と比べる文章')],
  embedding: [p('file', 'ファイル', 'file', '学習ファイルや削除対象'), p('parameters', 'パラメータ', 'parameters', '学習・同期の設定')],
  end: [p('text', '回答する文章', 'text', '回答として返す文章'), p('result', '操作結果', 'result', '学習・同期・削除の結果')],
};

/** 実行線と区別するため、画面のデータハンドルには接頭辞を付ける。 */
export const DATA_HANDLE_PREFIX = 'data:';
export const dataHandle = (id: string): string => `${DATA_HANDLE_PREFIX}${id}`;
export const portId = (handle: string | null | undefined): string | null =>
  handle?.startsWith(DATA_HANDLE_PREFIX) ? handle.slice(DATA_HANDLE_PREFIX.length) : null;

export function outputPorts(type: NodeType, kind: WorkflowKind): readonly Port[] {
  return type === 'start' ? (kind === 'chat' ? CHAT_START : EMBEDDING_START) : OUTPUTS[type];
}

export function inputPorts(type: NodeType, kind: WorkflowKind): readonly Port[] {
  if (type !== 'end') return INPUTS[type];
  return INPUTS.end.filter((port) => port.id === (kind === 'chat' ? 'text' : 'result'));
}

export function compatiblePorts(source: Port, target: Port): boolean {
  return source.type === target.type;
}
