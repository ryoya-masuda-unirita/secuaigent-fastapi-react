import type { NodeConfig } from '../api/types';
import { EMBEDDING_OUTPUTS, NODE_OUTPUTS, OPERATION_NAMES, workflowKind } from '../editor/model';
import { FIELD_INPUT, FIELD_LABEL } from './nodeStyle';
import { IoList, Section } from './PropertyPanelParts';
import { portId } from '../editor/ports';
import type { NodePanelProps } from './panelTypes';

export function EndPanel(props: NodePanelProps) {
  const { node, nodes, edges, onConfigChange } = props;
  const config = node.data.config;
  const change = (patch: Partial<NodeConfig>) => onConfigChange(node.id, patch);
  const kind = workflowKind(nodes);
  const outputs = NODE_OUTPUTS.end;
  const connected = edges.some((edge) => edge.target === node.id && portId(edge.targetHandle) === (kind === 'chat' ? 'text' : 'result'));
  return (
    <>
      {kind !== 'chat' ? (
        <Section title="入力">
          <p className="text-xs text-muted">
            埋め込みの結果（{OPERATION_NAMES[kind]}の結果）を、そのまま SecuAiGent
            に返します。設定はありません。結果の入力: {connected ? '接続済み' : '未接続'}
          </p>
        </Section>
      ) : (
      <Section title="入力" hint="何を回答にするか">
        <label className="block">
          <span className={FIELD_LABEL}>回答にするもの</span>
          <select
            aria-label="回答にするもの"
            className={FIELD_INPUT}
            value={config.fixedText != null ? 'fixed' : 'wired'}
            onChange={(event) => change({ fixedText: event.target.value === 'fixed' ? (config.fixedText ?? '') : null })}
          >
            <option value="wired">入力元で選んだ文章</option>
            <option value="fixed">決まった文</option>
          </select>
        </label>
        {config.fixedText == null && <p className="text-xs text-muted">文章: {connected ? '接続済み' : '未接続（空の回答）'}</p>}
        {config.fixedText != null && (
          <label className="block">
            <span className={FIELD_LABEL}>決まった文</span>
            <textarea
              aria-label="決まった文"
              value={config.fixedText}
              rows={3}
              onChange={(event) => change({ fixedText: event.target.value })}
              className={FIELD_INPUT}
            />
          </label>
        )}
      </Section>
      )}
      <Section title="出力">
        <IoList
          items={
            kind === 'chat'
              ? outputs
              : [{ ...EMBEDDING_OUTPUTS[kind][0], name: '返すもの' }]
          }
          label="出力の一覧"
        />
      </Section>
    </>
  );
}
