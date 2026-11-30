import { useRef, type ReactNode } from 'react';
import type { Edge } from '@xyflow/react';

import {
  type EmbeddingOperation,
  type NodeConfig,
  type Operator,
  type RegisterMode,
  type PropertyCandidate,
  type PropertyCatalog,
} from '../api/types';
import {
  DEFAULT_SPLIT_LENGTH,
  EMBEDDING_OPERATIONS,
  EMBEDDING_OUTPUTS,
  NODE_DESCRIPTIONS,
  NODE_OUTPUTS,
  OPERATION_NAMES,
  REGISTER_MODE_LABELS,
  START_EMBEDDING_OUTPUTS,
  NODE_LABELS,
  OPERATOR_LABELS,
  START_UNDELETABLE_REASON,
  previousNode,
  textOrigin,
  workflowKind,
  promptPreview,
  sourceOptions,
  upstreamRetrievalNodes,
  vendorOwnedNames,
  type FlowNode,
  type IoItem,
} from '../editor/model';
import { ConnectionEditor, SecretInput } from './ConnectionEditor';
import { CloseIcon, LockIcon, PlusIcon, TrashIcon } from './icons';
import { FIELD_INPUT, FIELD_LABEL, NODE_STYLES, tint } from './nodeStyle';

const OPERATORS: Operator[] = ['contains', 'equals', 'empty'];
/** 「入力にする文章」の選択肢で、線でつながった前のノードを表す値。 */
const FROM_LINE = '';
/** 終了の「回答にするもの」で、決まった文を表す値。 */
const FIXED_TEXT = '__fixed__';
/** 接続先の候補がないとき（古いエミュレーター）は、すべてのプロパティを詳細設定に出す。 */
const NOTHING_HIDDEN: ReadonlySet<string> = new Set();

interface Props {
  node: FlowNode | null;
  nodes: FlowNode[];
  edges: Edge[];
  catalog: PropertyCatalog | null;
  onLabelChange: (id: string, label: string) => void;
  onConfigChange: (id: string, patch: Partial<NodeConfig>) => void;
  onDelete?: (id: string) => void;
  onClose?: () => void;
}

function Section({ title, hint, children }: { title: string; hint?: string; children: ReactNode }) {
  return (
    <section aria-label={title} className="space-y-3 border-t border-line px-5 py-4">
      <div>
        <h3 className="text-[11px] font-semibold tracking-wider text-faint uppercase">{title}</h3>
        {hint && <p className="mt-0.5 text-xs text-muted">{hint}</p>}
      </div>
      {children}
    </section>
  );
}

/** 入力・出力の一覧（名前・種類・説明）。 */
function IoList({ items, label }: { items: readonly IoItem[]; label: string }) {
  return (
    <ul aria-label={label} className="space-y-1.5">
      {items.map((item) => (
        <li key={item.name} className="rounded-lg border border-line bg-subtle px-3 py-2">
          <div className="flex items-center gap-1.5 text-xs">
            <span className="font-semibold text-fg">{item.name}</span>
            <span className="rounded bg-surface px-1.5 py-px text-[10px] text-muted">
              {item.kind}
            </span>
          </div>
          <div className="mt-0.5 text-[11px] leading-relaxed text-muted">{item.description}</div>
        </li>
      ))}
    </ul>
  );
}

function Checkbox({
  label,
  checked,
  disabled,
  note,
  onChange,
}: {
  label: string;
  checked: boolean;
  disabled?: boolean;
  note?: string;
  onChange: (checked: boolean) => void;
}) {
  return (
    <label className={`flex items-start gap-2.5 text-sm text-fg ${disabled ? 'opacity-60' : ''}`}>
      <input
        type="checkbox"
        aria-label={label}
        checked={checked}
        disabled={disabled}
        onChange={(event) => onChange(event.target.checked)}
        className="mt-0.5 h-4 w-4 accent-[var(--primary)]"
      />
      <span>
        {label}
        {note && <span className="block text-xs text-muted">{note}</span>}
      </span>
    </label>
  );
}

interface SourceSelectProps {
  label: string;
  node: FlowNode;
  nodes: FlowNode[];
  edges: Edge[];
  extra?: ReactNode;
  value: string;
  onChange: (value: string) => void;
}

/** 入力にする文章を選ぶ（既定は、線でつながった前のノードの出力）。 */
function SourceSelect({ label, node, nodes, edges, extra, value, onChange }: SourceSelectProps) {
  const previous = previousNode(nodes, edges, node.id);
  const options = sourceOptions(nodes, edges, node.id);
  const known = value === FROM_LINE || value === FIXED_TEXT || options.some((o) => o.id === value);
  return (
    <label className="block">
      <span className={FIELD_LABEL}>{label}</span>
      <select
        aria-label={label}
        value={known ? value : FROM_LINE}
        onChange={(event) => onChange(event.target.value)}
        className={FIELD_INPUT}
      >
        <option value={FROM_LINE}>
          {previous
            ? `線でつながった前のノード（${previous.data.label}）の出力`
            : '線でつながった前のノード（まだ線がありません）'}
        </option>
        {options.map((option) => (
          <option key={option.id} value={option.id}>
            {option.data.nodeType === 'start'
              ? `${option.data.label}の質問`
              : `${option.data.label}の答え`}
          </option>
        ))}
        {extra}
      </select>
    </label>
  );
}

/** ノードの入力の呼び名（プレビューに使う）。 */
function inputName(node: FlowNode, nodes: FlowNode[], edges: Edge[]): string {
  const source = node.data.config.source;
  const chosen = source ? nodes.find((n) => n.id === source) : previousNode(nodes, edges, node.id);
  if (!chosen) return '前のノードの出力';
  if (chosen.data.nodeType === 'start') return `${chosen.data.label}の質問`;
  if (chosen.data.nodeType === 'llm') return `${chosen.data.label}の答え`;
  return `${chosen.data.label}から来た文章`;
}

interface PropertiesEditorProps {
  properties: Record<string, string>;
  candidates: PropertyCandidate[];
  /** 接続先で扱う名前（ここには出さない）。 */
  hidden: ReadonlySet<string>;
  envVars: PropertyCatalog['envVars'];
  onChange: (properties: Record<string, string>) => void;
}

/** そのほかのプロパティ（TEMPERATURE など）。名前は、アダプターの候補から選ぶ。 */
function PropertiesEditor({
  properties,
  candidates,
  hidden,
  envVars,
  onChange,
}: PropertiesEditorProps) {
  const secretNames = new Set(candidates.filter((c) => c.secret).map((c) => c.name));
  const shown = Object.entries(properties).filter(([name]) => !hidden.has(name));
  const available = candidates.filter((c) => !(c.name in properties) && !hidden.has(c.name));
  const selectRef = useRef<HTMLSelectElement>(null);

  function setProperty(name: string, value: string) {
    onChange({ ...properties, [name]: value });
  }

  function removeProperty(name: string) {
    const next = { ...properties };
    delete next[name];
    onChange(next);
  }

  function addProperty() {
    const name = selectRef.current?.value;
    if (!name) return;
    setProperty(name, '');
    if (selectRef.current) selectRef.current.value = '';
  }

  return (
    <div aria-label="プロパティ一覧" role="group" className="space-y-3">
      {shown.length === 0 && <p className="text-xs text-muted">追加のプロパティはありません</p>}
      {shown.map(([name, value]) => (
        <div key={name} className="group relative">
          {secretNames.has(name) ? (
            <SecretInput
              field={{ name, label: name, default: '', placeholder: '', secret: true }}
              value={value}
              envVars={envVars ?? []}
              onChange={(next) => setProperty(name, next)}
            />
          ) : (
            <label className="block">
              <span className={`${FIELD_LABEL} font-mono`}>{name}</span>
              <input
                aria-label={`${name}の値`}
                value={value}
                onChange={(event) => setProperty(name, event.target.value)}
                className={FIELD_INPUT}
              />
            </label>
          )}
          <button
            type="button"
            onClick={() => removeProperty(name)}
            aria-label={`${name}を削除`}
            className="absolute top-0 right-0 rounded p-0.5 text-faint hover:text-red-600"
          >
            <CloseIcon size={12} />
          </button>
        </div>
      ))}
      <div className="flex gap-2">
        <select
          ref={selectRef}
          aria-label="追加するプロパティ"
          defaultValue=""
          className={`${FIELD_INPUT} mt-0 min-w-0 flex-1`}
        >
          <option value="">プロパティを選ぶ</option>
          {available.map((candidate) => (
            <option key={candidate.name} value={candidate.name}>
              {candidate.name}
            </option>
          ))}
        </select>
        <button
          type="button"
          onClick={addProperty}
          className="inline-flex shrink-0 items-center gap-1 rounded-lg border border-line px-3 text-sm text-fg hover:bg-subtle"
        >
          <PlusIcon size={13} />
          追加
        </button>
      </div>
      <p className="text-xs text-muted">
        値には <code className="font-mono">{'${環境変数}'}</code> の参照を書けます。
      </p>
    </div>
  );
}

/** 右のサイドパネル。選んだノードの入力・出力・接続先・詳細設定。 */
export function PropertyPanel({
  node,
  nodes,
  edges,
  catalog,
  onLabelChange,
  onConfigChange,
  onDelete,
  onClose,
}: Props) {
  if (!node) {
    return (
      <aside
        aria-label="プロパティ"
        className="flex h-full w-[380px] shrink-0 flex-col items-center justify-center border-l border-line bg-surface p-8 text-center text-sm text-muted"
      >
        ノードを選ぶと、ここで、そのノードの入力・出力・接続先を見て編集できます。
      </aside>
    );
  }

  const { nodeType, config } = node.data;
  const { Icon, color } = NODE_STYLES[nodeType];
  const outputs = NODE_OUTPUTS[nodeType];
  const change = (patch: Partial<NodeConfig>) => onConfigChange(node.id, patch);
  const setSource = (value: string) => change({ source: value === FROM_LINE ? null : value });
  const retrievals = upstreamRetrievalNodes(nodes, edges, node.id);
  const fromStart = textOrigin(nodes, edges, node.id)?.data.nodeType === 'start';
  const usesDocuments = retrievals.length > 0;
  const vendors = catalog?.vendors;
  const envVars = catalog?.envVars ?? [];
  const properties = config.properties ?? {};
  const setProperties = (next: Record<string, string>) => change({ properties: next });
  const isStart = nodeType === 'start';
  const kind = workflowKind(nodes);
  const operation: EmbeddingOperation = config.operation ?? 'learn';

  return (
    <aside
      aria-label="プロパティ"
      className="wf-drawer flex h-full w-[380px] shrink-0 flex-col border-l border-line bg-surface"
    >
      <div className="flex items-start gap-3 px-5 pt-5 pb-4">
        <span
          className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl"
          style={{ background: tint(color), color }}
        >
          <Icon size={20} />
        </span>
        <div className="min-w-0 flex-1">
          <input
            aria-label="ノードの名前"
            value={node.data.label}
            onChange={(event) => onLabelChange(node.id, event.target.value)}
            className="-mx-1.5 w-full rounded-md border border-transparent bg-transparent px-1.5 py-0.5 text-base font-semibold text-fg hover:border-line focus:border-primary focus:outline-none"
          />
          <div className="mt-0.5 flex items-center gap-1.5 text-xs text-muted">
            <span className="font-medium" style={{ color }}>
              {NODE_LABELS[nodeType]}ノード
            </span>
            <span className="text-faint">·</span>
            <span className="font-mono">{node.id}</span>
          </div>
        </div>
        {isStart ? (
          <span
            title={START_UNDELETABLE_REASON}
            className="rounded-lg p-2 text-faint"
            role="img"
            aria-label={START_UNDELETABLE_REASON}
          >
            <LockIcon size={16} />
          </span>
        ) : (
          onDelete && (
            <button
              type="button"
              onClick={() => onDelete(node.id)}
              aria-label="このノードを削除"
              title="このノードを削除"
              className="rounded-lg p-2 text-muted hover:bg-red-50 hover:text-red-600 dark:hover:bg-red-500/15"
            >
              <TrashIcon size={16} />
            </button>
          )
        )}
        {onClose && (
          <button
            type="button"
            onClick={onClose}
            aria-label="パネルを閉じる"
            className="rounded-lg p-2 text-muted hover:bg-subtle hover:text-fg"
          >
            <CloseIcon size={16} />
          </button>
        )}
      </div>
      <p className="px-5 pb-4 text-xs leading-relaxed text-muted">{NODE_DESCRIPTIONS[nodeType]}</p>

      <div className="flex-1 overflow-y-auto pb-6">
        {isStart && (
          <>
            <Section title="入力">
              <p className="text-xs text-muted">
                {kind === 'chat'
                  ? 'SecuAiGent（server-local）からのチャットの呼び出しで、下の 4 つが渡されます。設定はありません。'
                  : `SecuAiGent（server-local）からの${OPERATION_NAMES[kind]}の呼び出しで、下のものが渡されます。設定はありません。`}
              </p>
            </Section>
            <Section title="出力">
              <IoList
                items={kind === 'chat' ? outputs : START_EMBEDDING_OUTPUTS}
                label="出力の一覧"
              />
            </Section>
          </>
        )}

        {nodeType === 'llm' && (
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
        )}

        {nodeType === 'retrieval' && (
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
        )}

        {nodeType === 'branch' && (
          <>
            <Section title="入力" hint="受け取った文章を、条件で調べる">
              <SourceSelect
                label="調べる文章"
                node={node}
                nodes={nodes}
                edges={edges}
                value={config.source ?? FROM_LINE}
                onChange={setSource}
              />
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
        )}

        {nodeType === 'embedding' && (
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
        )}

        {nodeType === 'end' && (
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
        )}
      </div>
    </aside>
  );
}
