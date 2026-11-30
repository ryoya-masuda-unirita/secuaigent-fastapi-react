import type { EmbeddingOperation, NodeConfig, RegisterMode } from '../api/types';
import { DEFAULT_SPLIT_LENGTH, EMBEDDING_OPERATIONS, EMBEDDING_OUTPUTS, OPERATION_NAMES, REGISTER_MODE_LABELS, vendorOwnedNames } from '../editor/model';
import { ConnectionEditor } from './ConnectionEditor';
import { FIELD_INPUT, FIELD_LABEL } from './nodeStyle';
import { IoList, PropertiesEditor, Section } from './PropertyPanelParts';
import { NOTHING_HIDDEN } from './panelUtils';
import type { NodePanelProps } from './panelTypes';

export function EmbeddingPanel(props: NodePanelProps) {
  const { node, catalog, onConfigChange } = props;
  const config = node.data.config;
  const change = (patch: Partial<NodeConfig>) => onConfigChange(node.id, patch);
  const operation: EmbeddingOperation = config.operation ?? 'learn';
  const vendors = catalog?.vendors;
  const envVars = catalog?.envVars ?? [];
  const properties = config.properties ?? {};
  const setProperties = (next: Record<string, string>) => change({ properties: next });
  return (
    <>
      <Section title="入力" hint="何をするか（学習・削除・同期）">
        <label className="block">
          <span className={FIELD_LABEL}>何をするか</span>
          <select
            aria-label="何をするか"
            value={operation}
            onChange={(event) => {
              const next = event.target.value as EmbeddingOperation;
              // 登録方法・分割文字数は学習だけ（保存のとき、学習以外では落とす）
              change(
                next === 'learn'
                  ? {
                      operation: next,
                      registerMode: config.registerMode ?? 'new',
                      defaultSplitLength: config.defaultSplitLength ?? DEFAULT_SPLIT_LENGTH,
                    }
                  : { operation: next },
              );
            }}
            className={FIELD_INPUT}
          >
            {EMBEDDING_OPERATIONS.map((op) => (
              <option key={op} value={op}>
                {OPERATION_NAMES[op]}
              </option>
            ))}
          </select>
        </label>
        {operation === 'learn' && (
          <>
            <label className="block">
              <span className={FIELD_LABEL}>登録方法</span>
              <select
                aria-label="登録方法"
                value={config.registerMode ?? 'new'}
                onChange={(event) =>
                  change({ registerMode: event.target.value as RegisterMode })
                }
                className={FIELD_INPUT}
              >
                {(Object.keys(REGISTER_MODE_LABELS) as RegisterMode[]).map((mode) => (
                  <option key={mode} value={mode}>
                    {REGISTER_MODE_LABELS[mode]}
                  </option>
                ))}
              </select>
            </label>
            <label className="block">
              <span className={FIELD_LABEL}>既定の分割文字数</span>
              <input
                aria-label="既定の分割文字数"
                type="number"
                min={1}
                value={config.defaultSplitLength ?? DEFAULT_SPLIT_LENGTH}
                onChange={(event) => {
                  const value = Number.parseInt(event.target.value, 10);
                  change({
                    defaultSplitLength: Number.isNaN(value) ? DEFAULT_SPLIT_LENGTH : value,
                  });
                }}
                className={FIELD_INPUT}
              />
            </label>
          </>
              )}
              <p className="text-xs text-muted">
                {operation === 'learn' &&
                  '開始が受け取ったファイル（なければ filepath のパス）を分割して、ベクトル DB に登録します。splitLength が空なら、既定の分割文字数で分けます。'}
                {operation === 'delete' &&
                  '開始が受け取ったファイルに 1 行ずつ書かれたパート ID の文書を、ベクトル DB から消します。'}
                {operation === 'sync' &&
                  'ベクトル DB に登録済みの行を、start・end の範囲で読みます（アダプターは使いません）。'}
              </p>
              <p className="text-xs text-muted">
                学習・削除・同期のワークフローは、開始 → 埋め込み → 終了だけで組みます。値に{' '}
                <code className="font-mono">{'{name}'}</code>{' '}
                を書くと、末尾 * のサービス ID の接尾辞に置き換わります（例: docs_{'{name}'}）。
              </p>
            </Section>
            <Section title="出力">
              <IoList items={EMBEDDING_OUTPUTS[operation]} label="出力の一覧" />
            </Section>
            <Section title="接続先" hint="文章をベクトルにする埋め込みと、保存先のベクトル DB">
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
            <Section title="詳細設定" hint="テナント ID・Graph 書き込みなど">
              <PropertiesEditor
                properties={properties}
                candidates={catalog?.embedding ?? []}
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
