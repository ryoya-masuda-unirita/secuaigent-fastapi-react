import type { NodeConfig } from '../api/types';
import { NODE_OUTPUTS, vendorOwnedNames, workflowKind } from '../editor/model';
import { outputPorts, portId } from '../editor/ports';
import { ConnectionEditor } from './ConnectionEditor';
import { FIELD_INPUT, FIELD_LABEL } from './nodeStyle';
import { IoList, PropertiesEditor, Section } from './PropertyPanelParts';
import { NOTHING_HIDDEN } from './panelUtils';
import type { NodePanelProps } from './panelTypes';

export function LlmPanel(props: NodePanelProps) {
  const { node, nodes, edges, catalog, onConfigChange } = props;
  const config = node.data.config;
  const change = (patch: Partial<NodeConfig>) => onConfigChange(node.id, patch);
  const inputEdge = (id: string) => edges.find((edge) => edge.target === node.id && portId(edge.targetHandle) === id);
  const sourceName = (id: string): string | null => {
    const edge = inputEdge(id);
    if (!edge) return null;
    const source = nodes.find((candidate) => candidate.id === edge.source);
    const port = source && outputPorts(source.data.nodeType, workflowKind(nodes)).find((item) => item.id === portId(edge.sourceHandle));
    return source ? `${source.data.label}の${port?.label ?? '出力'}` : '不明なノードの出力';
  };
  const text = sourceName('text');
  const question = sourceName('question');
  const parts: string[] = [];
  if (config.instruction?.trim()) parts.push(config.instruction.trim());
  if (question) {
    parts.push(`【元の質問】\n（${question}）`, `【前のノードの出力】\n（${text ?? '文章は未接続'}）`);
  } else {
    parts.push(`（${text ?? '文章は未接続'}）`);
  }
  const outputs = NODE_OUTPUTS.llm;
  const vendors = catalog?.vendors;
  const envVars = catalog?.envVars ?? [];
  const properties = config.properties ?? {};
  const setProperties = (next: Record<string, string>) => change({ properties: next });
  return (
    <>
      <Section title="入力" hint="何を受け取り、生成AI に何を送るか">
        <label className="block">
          <span className={FIELD_LABEL}>指示</span>
          <textarea
            aria-label="指示"
            value={config.instruction ?? ''}
            rows={4}
            placeholder="例: 一言で答えてください（空なら、文章をそのまま送ります）"
            onChange={(event) => change({ instruction: event.target.value })}
            className={FIELD_INPUT}
          />
        </label>
        <div>
          <span className={FIELD_LABEL}>生成AI に送る内容</span>
          <pre
            aria-label="送る内容"
            className="mt-1 rounded-lg border border-dashed border-line-strong bg-subtle p-3 font-mono text-[11px] leading-relaxed whitespace-pre-wrap text-muted"
          >
            {parts.join('\n\n')}
          </pre>
        </div>
        <div className="space-y-1 text-xs text-muted" aria-label="接続する追加情報">
          {([
            ['documents', '資料'],
            ['attachment', '添付ファイル'],
            ['history', '会話履歴'],
            ['textData', '付加情報'],
          ] as const).map(([id, label]) => (
            <p key={id}>{label}: {sourceName(id) ?? '未接続（渡しません）'}</p>
          ))}
        </div>
        <p className="text-xs text-muted">入力はノードの入口に線をつないだ場合だけ渡します。資料と添付ファイルは同時に使えません。</p>
      </Section>
      <Section title="出力">
        <IoList items={outputs} label="出力の一覧" />
      </Section>
      <Section title="接続先" hint="どの生成AI に送るか">
        {vendors ? (
          <ConnectionEditor
            title="VENDOR"
            vendorKey="VENDOR"
            vendors={vendors.generativeAi}
            envVars={envVars}
            properties={properties}
            onChange={setProperties}
          />
        ) : (
          <p className="text-xs text-muted">
            接続先の候補を読めませんでした。詳細設定で、プロパティを名前で書いてください
          </p>
        )}
      </Section>
      <Section title="詳細設定" hint="温度・タイムアウトなど（なくても動きます）">
        <PropertiesEditor
          properties={properties}
          candidates={catalog?.generativeAi ?? []}
          hidden={
            vendors
              ? vendorOwnedNames(properties, [
                  { vendorKey: 'VENDOR', vendors: vendors.generativeAi },
                ])
              : NOTHING_HIDDEN
          }
          envVars={envVars}
          onChange={setProperties}
        />
      </Section>
    </>
  );
}
