import type { NodeConfig } from '../api/types';
import { NODE_OUTPUTS, vendorOwnedNames } from '../editor/model';
import { ConnectionEditor } from './ConnectionEditor';
import { IoList, PropertiesEditor, Section, SourceSelect } from './PropertyPanelParts';
import { FROM_LINE, NOTHING_HIDDEN } from './panelUtils';
import type { NodePanelProps } from './panelTypes';

export function RetrievalPanel(props: NodePanelProps) {
  const { node, nodes, edges, catalog, onConfigChange } = props;
  const config = node.data.config;
  const change = (patch: Partial<NodeConfig>) => onConfigChange(node.id, patch);
  const setSource = (value: string) => change({ source: value === FROM_LINE ? null : value });
  const outputs = NODE_OUTPUTS.retrieval;
  const vendors = catalog?.vendors;
  const envVars = catalog?.envVars ?? [];
  const properties = config.properties ?? {};
  const setProperties = (next: Record<string, string>) => change({ properties: next });
  return (
    <>
      <Section title="入力">
        <SourceSelect
          label="入力にする文章"
          node={node}
          nodes={nodes}
          edges={edges}
          value={config.source ?? FROM_LINE}
          onChange={setSource}
        />
        <p className="text-xs text-muted">
          この文章で検索します。textData も検索に渡します。
        </p>
      </Section>
      <Section title="出力">
        <IoList items={outputs} label="出力の一覧" />
      </Section>
      <Section title="接続先" hint="文章をベクトルにする埋め込みと、資料を探すベクトル DB">
        {vendors ? (
          <>
            <ConnectionEditor
              title="埋め込みの VENDOR"
              vendorKey="VENDOR"
              vendors={vendors.embedding}
              envVars={envVars}
              properties={properties}
              onChange={setProperties}
            />
            <div className="border-t border-dashed border-line pt-3">
              <ConnectionEditor
                title="ベクトル DB（VDB_VENDOR）"
                vendorKey="VDB_VENDOR"
                vendors={vendors.vectorDb}
                envVars={envVars}
                properties={properties}
                onChange={setProperties}
              />
            </div>
          </>
              ) : (
                <p className="text-xs text-muted">
                  接続先の候補を読めませんでした。詳細設定で、プロパティを名前で書いてください
                </p>
              )}
            </Section>
            <Section title="詳細設定" hint="件数・ハイブリッド検索・リランクなど">
              <PropertiesEditor
                properties={properties}
                candidates={catalog?.retrieval ?? []}
                hidden={
                  vendors
                    ? vendorOwnedNames(properties, [
                        { vendorKey: 'VENDOR', vendors: vendors.embedding },
                        { vendorKey: 'VDB_VENDOR', vendors: vendors.vectorDb },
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
