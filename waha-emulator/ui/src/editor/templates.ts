import { GRAPH_VERSION, type EmbeddingOperation, type GraphData, type GraphEdgeData, type GraphNodeData, type NodeConfig, type NodeType } from '../api/types';
import { NODE_LABELS, OPERATION_NAMES, defaultConfig } from './nodeDefaults';
import { cleanConfig } from './nodeConfig';

/** 新規作成で選べるひな形。 */
export type TemplateId = 'chat' | 'polish' | 'rag' | 'rag-check' | EmbeddingOperation;
export const WORKFLOW_TEMPLATES: readonly { id: TemplateId; label: string; description: string }[] =
  [
    { id: 'chat', label: '普通のチャット', description: '開始 → 生成AI → 終了' },
    {
      id: 'polish',
      label: '下書き → 推敲',
      description: '1 つ目の生成AI が下書きし、2 つ目が元の質問と見比べて直す',
    },
    { id: 'rag', label: 'RAG チャット', description: '開始 → 検索 → 生成AI（資料を引用） → 終了' },
    {
      id: 'rag-check',
      label: '根拠チェック付き RAG',
      description: '検索 → 回答 → 判定 → 条件分岐（OK なら回答、NG なら決まった文）',
    },
    {
      id: 'learn',
      label: '学習',
      description: '開始 → 埋め込み（学習） → 終了。学習先フォルダの「学習用サービスID」で呼ばれる',
    },
    {
      id: 'sync',
      label: '同期',
      description: '開始 → 埋め込み（同期） → 終了。学習先フォルダの「取得用サービスID」で呼ばれる',
    },
    {
      id: 'delete',
      label: '削除',
      description: '開始 → 埋め込み（削除） → 終了。学習先フォルダの「削除用サービスID」で呼ばれる',
    },
  ];
export const RAG_CHECK_INSTRUCTION =
  '前のノードの回答が、資料に書いてあれば OK、なければ NG とだけ答えてください';
export const RAG_CHECK_NG_TEXT = '根拠となる文書が見つからず、お答えできません';
export const POLISH_DRAFT_INSTRUCTION = '次の質問に回答してください';
export const POLISH_INSTRUCTION =
  '前のノードの下書きを、元の質問と見比べて、誤りや分かりにくいところを直した回答だけを書いてください';

function node(
  id: string,
  type: NodeType,
  name: string,
  x: number,
  y: number,
  config: NodeConfig = {},
): GraphNodeData {
  return { id, type, name, position: { x, y }, config: { ...defaultConfig(type), ...config } };
}

function chain(...ids: string[]): GraphEdgeData[] {
  return ids.slice(1).map((target, index) => ({ source: ids[index], target }));
}

function templateParts(template: TemplateId): Pick<GraphData, 'nodes' | 'edges'> {
  const start = node('start', 'start', NODE_LABELS.start, 0, 80);
  const chat = { includeHistory: true, includeAttachment: true };
  switch (template) {
    case 'polish':
      return {
        nodes: [
          start,
          node('draft', 'llm', '下書き', 360, 80, { ...chat, instruction: POLISH_DRAFT_INSTRUCTION }),
          node('polish', 'llm', '推敲', 720, 80, {
            instruction: POLISH_INSTRUCTION,
            includeQuestion: true,
          }),
          node('end', 'end', NODE_LABELS.end, 1080, 80),
        ],
        edges: chain('start', 'draft', 'polish', 'end'),
      };
    case 'rag':
      return {
        nodes: [
          start,
          node('search', 'retrieval', NODE_LABELS.retrieval, 360, 80),
          node('answer', 'llm', '回答', 720, 80, { includeHistory: true }),
          node('end', 'end', NODE_LABELS.end, 1080, 80),
        ],
        edges: chain('start', 'search', 'answer', 'end'),
      };
    case 'rag-check':
      return {
        nodes: [
          start,
          node('search', 'retrieval', NODE_LABELS.retrieval, 340, 80),
          node('answer', 'llm', '回答', 680, 80, { includeHistory: true }),
          node('judge', 'llm', '判定', 1020, 80, { instruction: RAG_CHECK_INSTRUCTION }),
          // 指示の文に OK が含まれるため、「含む」ではなく「等しい」で判定する（Echo でも NG 側に進む）
          node('check', 'branch', '判定は OK か', 1360, 80, { operator: 'equals', value: 'OK' }),
          node('end-ok', 'end', '回答する', 1700, 0, { source: 'answer' }),
          node('end-ng', 'end', '回答できない', 1700, 200, { fixedText: RAG_CHECK_NG_TEXT }),
        ],
        edges: [
          ...chain('start', 'search', 'answer', 'judge', 'check'),
          { source: 'check', target: 'end-ok', sourceHandle: 'true' },
          { source: 'check', target: 'end-ng', sourceHandle: 'false' },
        ],
      };
    case 'learn':
    case 'sync':
    case 'delete': {
      const embedding = node('embed', 'embedding', OPERATION_NAMES[template], 360, 80, {
        operation: template,
      });
      return {
        nodes: [
          start,
          // 学習以外は、登録方法・分割文字数を持たない（保存の形と同じにそろえる）
          { ...embedding, config: cleanConfig('embedding', embedding.config ?? {}, new Set()) },
          node('end', 'end', NODE_LABELS.end, 720, 80),
        ],
        edges: chain('start', 'embed', 'end'),
      };
    }
    default:
      return {
        nodes: [
          start,
          node('answer', 'llm', NODE_LABELS.llm, 360, 80, chat),
          node('end', 'end', NODE_LABELS.end, 720, 80),
        ],
        edges: chain('start', 'answer', 'end'),
      };
  }
}

/** 新しいワークフロー（ひな形から作る。既定は普通のチャット）。 */
export function newGraph(
  id: string,
  name: string,
  serviceIds: string[],
  template: TemplateId = 'chat',
): GraphData {
  return { version: GRAPH_VERSION, id, name, serviceIds, ...templateParts(template) };
}
