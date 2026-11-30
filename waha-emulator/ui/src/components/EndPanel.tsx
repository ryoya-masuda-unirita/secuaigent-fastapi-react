import type { NodeConfig } from '../api/types';
import { EMBEDDING_OUTPUTS, NODE_OUTPUTS, OPERATION_NAMES, workflowKind } from '../editor/model';
import { FIELD_INPUT, FIELD_LABEL } from './nodeStyle';
import { IoList, Section, SourceSelect } from './PropertyPanelParts';
import { FIXED_TEXT, FROM_LINE } from './panelUtils';
import type { NodePanelProps } from './panelTypes';

export function EndPanel(props: NodePanelProps) {
  const { node, nodes, edges, onConfigChange } = props;
  const config = node.data.config;
  const change = (patch: Partial<NodeConfig>) => onConfigChange(node.id, patch);
  const kind = workflowKind(nodes);
  const outputs = NODE_OUTPUTS.end;
  return (
    <>
      {kind !== 'chat' ? (
        <Section title="入力">
          <p className="text-xs text-muted">
            埋め込みの結果（{OPERATION_NAMES[kind]}の結果）を、そのまま SecuAiGent
            に返します。設定はありません。
          </p>
        </Section>
      ) : (
      <Section title="入力" hint="何を回答にするか">
        <SourceSelect
          label="回答にするもの"
          node={node}
          nodes={nodes}
          edges={edges}
          value={config.fixedText != null ? FIXED_TEXT : (config.source ?? FROM_LINE)}
          onChange={(value) =>
            value === FIXED_TEXT
              ? change({ fixedText: config.fixedText ?? '', source: null })
              : change({ fixedText: null, source: value === FROM_LINE ? null : value })
          }
          extra={<option value={FIXED_TEXT}>決まった文</option>}
        />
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
