import type { NodeConfig, Operator } from '../api/types';
import { NODE_OUTPUTS, OPERATOR_LABELS } from '../editor/model';
import { FIELD_INPUT, FIELD_LABEL } from './nodeStyle';
import { IoList, Section } from './PropertyPanelParts';
import { portId } from '../editor/ports';

const OPERATORS: Operator[] = ['contains', 'equals', 'empty'];
import type { NodePanelProps } from './panelTypes';

export function BranchPanel(props: NodePanelProps) {
  const { node, edges, onConfigChange } = props;
  const config = node.data.config;
  const change = (patch: Partial<NodeConfig>) => onConfigChange(node.id, patch);
  const connected = edges.some((edge) => edge.target === node.id && portId(edge.targetHandle) === 'text');
  const outputs = NODE_OUTPUTS.branch;
  return (
    <>
      <Section title="入力" hint="受け取った文章を、条件で調べる">
        <p className="text-xs text-muted">調べる文章: {connected ? '接続済み' : '未接続（空の文章）'}</p>
        <div className="grid grid-cols-[8rem_1fr] gap-2">
          <label className="block">
            <span className={FIELD_LABEL}>条件</span>
            <select
              aria-label="条件"
              value={config.operator ?? 'contains'}
              onChange={(event) => change({ operator: event.target.value as Operator })}
              className={FIELD_INPUT}
            >
              {OPERATORS.map((operator) => (
                <option key={operator} value={operator}>
                  {OPERATOR_LABELS[operator]}
                </option>
              ))}
            </select>
          </label>
          {config.operator !== 'empty' && (
            <label className="block">
              <span className={FIELD_LABEL}>値</span>
              <input
                aria-label="値"
                value={config.value ?? ''}
                placeholder="例: 緊急"
                onChange={(event) => change({ value: event.target.value })}
                className={FIELD_INPUT}
              />
            </label>
          )}
        </div>
        <p className="text-xs text-muted">大文字小文字は区別しません。</p>
      </Section>
      <Section title="出力">
        <IoList items={outputs} label="出力の一覧" />
      </Section>
    </>
  );
}
