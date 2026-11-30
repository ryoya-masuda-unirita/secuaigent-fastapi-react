import type { NodeConfig } from '../api/types';
import { NODE_OUTPUTS, textOrigin, promptPreview, upstreamRetrievalNodes, vendorOwnedNames } from '../editor/model';
import { ConnectionEditor } from './ConnectionEditor';
import { FIELD_INPUT, FIELD_LABEL } from './nodeStyle';
import { Checkbox, IoList, PropertiesEditor, Section, SourceSelect } from './PropertyPanelParts';
import { FROM_LINE, NOTHING_HIDDEN, inputName } from './panelUtils';
import type { NodePanelProps } from './panelTypes';

export function LlmPanel(props: NodePanelProps) {
  const { node, nodes, edges, catalog, onConfigChange } = props;
  const config = node.data.config;
  const change = (patch: Partial<NodeConfig>) => onConfigChange(node.id, patch);
  const setSource = (value: string) => change({ source: value === FROM_LINE ? null : value });
  const retrievals = upstreamRetrievalNodes(nodes, edges, node.id);
  const fromStart = textOrigin(nodes, edges, node.id)?.data.nodeType === 'start';
  const usesDocuments = retrievals.length > 0;
  const outputs = NODE_OUTPUTS.llm;
  const vendors = catalog?.vendors;
  const envVars = catalog?.envVars ?? [];
  const properties = config.properties ?? {};
  const setProperties = (next: Record<string, string>) => change({ properties: next });
  return (
    <>
      <Section title="入力" hint="何を受け取り、生成AI に何を送るか">
        <SourceSelect
          label="入力にする文章"
          node={node}
          nodes={nodes}
          edges={edges}
          value={config.source ?? FROM_LINE}
          onChange={setSource}
        />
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
            {promptPreview(
              config.instruction ?? '',
              inputName(node, nodes, edges),
              (config.includeQuestion ?? false) && !fromStart,
            )}
          </pre>
        </div>
        <p className="text-xs text-muted">
          {usesDocuments
            ? `資料: 検索「${retrievals.map((r) => r.data.label).join('」「')}」の資料を使って、引用して答えます`
            : '資料: なし（前に検索ノードをつなぐと、その資料を引用して答えます）'}
        </p>
        <div className="space-y-2">
          <Checkbox
            label="元の質問も渡す"
            checked={config.includeQuestion ?? false}
            disabled={fromStart}
            note={fromStart ? '入力が質問そのもののため不要' : undefined}
            onChange={(checked) => change({ includeQuestion: checked })}
          />
          <Checkbox
            label="会話履歴を渡す"
            checked={config.includeHistory ?? false}
            onChange={(checked) => change({ includeHistory: checked })}
          />
          <Checkbox
            label="添付ファイルを渡す"
            checked={(config.includeAttachment ?? false) && !usesDocuments}
            disabled={usesDocuments}
            note={usesDocuments ? '資料を使って答えるときは、アダプターが添付を使いません' : undefined}
            onChange={(checked) => change({ includeAttachment: checked })}
          />
        </div>
        <p className="text-xs text-muted">
          textData（SecuAiGent の付加情報）は、いつも渡します。
        </p>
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
