import { useRef, type ReactNode } from 'react';
import type { Edge } from '@xyflow/react';

import {
  MASK,
  type NodeConfig,
  type Operator,
  type PropertyCandidate,
  type PropertyCatalog,
} from '../api/types';
import {
  CONNECTION_PRESETS,
  NODE_DESCRIPTIONS,
  NODE_IO,
  NODE_LABELS,
  OPERATOR_LABELS,
  presetOf,
  previousNode,
  textOrigin,
  promptPreview,
  sourceOptions,
  upstreamRetrievalNodes,
  type FlowNode,
  type IoItem,
} from '../editor/model';

const OPERATORS: Operator[] = ['contains', 'equals', 'empty'];
/** 「入力にする文章」の選択肢で、線でつながった前のノードを表す値。 */
const FROM_LINE = '';
/** 終了の「回答にするもの」で、決まった文を表す値。 */
const FIXED_TEXT = '__fixed__';
const CUSTOM_PRESET = '';

interface Props {
  node: FlowNode | null;
  nodes: FlowNode[];
  edges: Edge[];
  catalog: PropertyCatalog | null;
  onLabelChange: (id: string, label: string) => void;
  onConfigChange: (id: string, patch: Partial<NodeConfig>) => void;
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section aria-label={title} className="space-y-2 border-t pt-3">
      <h3 className="text-xs font-bold tracking-wide text-slate-500">{title}</h3>
      {children}
    </section>
  );
}

/** 入力・出力の一覧（名前・種類・説明）。 */
function IoList({ items, label }: { items: readonly IoItem[]; label: string }) {
  return (
    <ul aria-label={label} className="space-y-1">
      {items.map((item) => (
        <li key={item.name} className="rounded border bg-slate-50 px-2 py-1">
          <div className="text-xs">
            <span className="font-semibold">{item.name}</span>
            <span className="ml-1 rounded bg-white px-1 text-[10px] text-slate-500">{item.kind}</span>
          </div>
          <div className="text-[11px] text-slate-500">{item.description}</div>
        </li>
      ))}
    </ul>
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
      {label}
      <select
        aria-label={label}
        value={known ? value : FROM_LINE}
        onChange={(event) => onChange(event.target.value)}
        className="mt-0.5 w-full rounded border px-2 py-1"
      >
        <option value={FROM_LINE}>
          {previous ? `線でつながった前のノード（${previous.data.label}）の出力` : '線でつながった前のノード（まだ線がありません）'}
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
  onChange: (properties: Record<string, string>) => void;
}

/** 接続の設定（プロパティ）の編集。名前は、アダプターの候補から選ぶ。 */
function PropertiesEditor({ properties, candidates, onChange }: PropertiesEditorProps) {
  const secretNames = new Set(candidates.filter((c) => c.secret).map((c) => c.name));
  const available = candidates.filter((c) => !(c.name in properties));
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
    <section aria-label="プロパティ一覧" className="space-y-2">
      <h3 className="font-semibold">接続の設定（プロパティ）</h3>
      {Object.entries(properties).map(([name, value]) => {
        const secret = secretNames.has(name);
        // 伏せ字かどうかは値だけで決める（「入れ直す」で値が空になれば、入力欄になる）
        const masked = value === MASK;
        return (
          <div key={name} className="space-y-0.5">
            <div className="flex items-center justify-between">
              <span className="font-mono text-xs">{name}</span>
              <button
                type="button"
                onClick={() => removeProperty(name)}
                aria-label={`${name}を削除`}
                className="text-slate-400 hover:text-red-600"
              >
                ✕
              </button>
            </div>
            {masked ? (
              <div className="flex items-center gap-2 rounded border bg-slate-50 px-2 py-1">
                <span className="flex-1 text-slate-500">保存済みの値を使います</span>
                <button
                  type="button"
                  onClick={() => setProperty(name, '')}
                  className="text-blue-600"
                >
                  入れ直す
                </button>
              </div>
            ) : (
              <input
                aria-label={`${name}の値`}
                type={secret ? 'password' : 'text'}
                autoComplete="off"
                value={value}
                onChange={(event) => setProperty(name, event.target.value)}
                className="w-full rounded border px-2 py-1"
              />
            )}
          </div>
        );
      })}
      <div className="flex gap-2 pt-1">
        <select
          ref={selectRef}
          aria-label="追加するプロパティ"
          defaultValue=""
          className="min-w-0 flex-1 rounded border px-2 py-1"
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
          className="rounded border px-2 py-1 hover:bg-slate-50"
        >
          追加
        </button>
      </div>
      <p className="text-xs text-slate-500">
        値には <code>{'${環境変数}'}</code> の参照を書けます。
      </p>
    </section>
  );
}

export function PropertyPanel({
  node,
  nodes,
  edges,
  catalog,
  onLabelChange,
  onConfigChange,
}: Props) {
  if (!node) {
    return (
      <aside aria-label="プロパティ" className="h-full border-l bg-white p-4 text-sm text-slate-500">
        ノードを選ぶと、ここで、そのノードの入力・設定・出力を見て編集できます。
      </aside>
    );
  }

  const { nodeType, config } = node.data;
  const io = NODE_IO[nodeType];
  const change = (patch: Partial<NodeConfig>) => onConfigChange(node.id, patch);
  const setSource = (value: string) => change({ source: value === FROM_LINE ? null : value });
  const retrievals = upstreamRetrievalNodes(nodes, edges, node.id);
  const fromStart = textOrigin(nodes, edges, node.id)?.data.nodeType === 'start';
  const usesDocuments = retrievals.length > 0;

  return (
    <aside
      aria-label="プロパティ"
      className="h-full space-y-3 overflow-y-auto border-l bg-white p-4 text-sm"
    >
      <div>
        <h2 className="font-semibold">{NODE_LABELS[nodeType]}ノード</h2>
        <p className="text-xs text-slate-500">{NODE_DESCRIPTIONS[nodeType]}</p>
      </div>
      <label className="block">
        名前
        <input
          aria-label="ノードの名前"
          value={node.data.label}
          onChange={(event) => onLabelChange(node.id, event.target.value)}
          className="mt-0.5 w-full rounded border px-2 py-1"
        />
      </label>

      {nodeType === 'start' && (
        <>
          <Section title="入力">
            <p className="text-xs text-slate-500">
              SecuAiGent（server-local）からの呼び出しで、下の 4 つが渡されます。設定はありません。
            </p>
          </Section>
          <Section title="出力">
            <IoList items={io.outputs} label="出力の一覧" />
          </Section>
        </>
      )}

      {nodeType === 'llm' && (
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
            <p className="text-xs text-slate-500">
              {retrievals.length > 0
                ? `資料: 検索「${retrievals.map((r) => r.data.label).join('」「')}」の資料を使って、引用して答えます`
                : '資料: なし（前に検索ノードをつなぐと、その資料を引用して答えます）'}
            </p>
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                aria-label="元の質問も渡す"
                checked={config.includeQuestion ?? false}
                disabled={fromStart}
                onChange={(event) => change({ includeQuestion: event.target.checked })}
              />
              元の質問も渡す
              {fromStart && <span className="text-xs text-slate-400">（入力が質問そのもののため不要）</span>}
            </label>
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                aria-label="会話履歴を渡す"
                checked={config.includeHistory ?? false}
                onChange={(event) => change({ includeHistory: event.target.checked })}
              />
              会話履歴を渡す
            </label>
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                aria-label="添付ファイルを渡す"
                checked={(config.includeAttachment ?? false) && !usesDocuments}
                disabled={usesDocuments}
                onChange={(event) => change({ includeAttachment: event.target.checked })}
              />
              添付ファイルを渡す
              {usesDocuments && (
                <span className="text-xs text-slate-400">（資料を使って答えるときは送れません）</span>
              )}
            </label>
            <p className="text-xs text-slate-500">textData（SecuAiGent の付加情報）は、いつも渡します。</p>
          </Section>
          <Section title="設定">
            <label className="block">
              指示
              <textarea
                aria-label="指示"
                value={config.instruction ?? ''}
                rows={4}
                placeholder="例: 一言で答えてください（空なら、文章をそのまま送ります）"
                onChange={(event) => change({ instruction: event.target.value })}
                className="mt-0.5 w-full rounded border px-2 py-1 text-xs"
              />
            </label>
            <div>
              <div className="text-xs text-slate-500">生成AI に送る内容</div>
              <pre aria-label="送る内容" className="whitespace-pre-wrap rounded border bg-slate-50 p-2 text-[11px]">
                {promptPreview(
                  config.instruction ?? '',
                  inputName(node, nodes, edges),
                  (config.includeQuestion ?? false) && !fromStart,
                )}
              </pre>
            </div>
            <ConnectionPresetSelect
              properties={config.properties ?? {}}
              onChange={(properties) => change({ properties })}
            />
            <details>
              <summary className="cursor-pointer text-xs text-slate-600">接続の詳細（プロパティ）</summary>
              <PropertiesEditor
                properties={config.properties ?? {}}
                candidates={catalog?.generativeAi ?? []}
                onChange={(properties) => change({ properties })}
              />
            </details>
          </Section>
          <Section title="出力">
            <IoList items={io.outputs} label="出力の一覧" />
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
            <p className="text-xs text-slate-500">この文章で検索します。textData も検索に渡します。</p>
          </Section>
          <Section title="設定">
            <PropertiesEditor
              properties={config.properties ?? {}}
              candidates={catalog?.retrieval ?? []}
              onChange={(properties) => change({ properties })}
            />
          </Section>
          <Section title="出力">
            <IoList items={io.outputs} label="出力の一覧" />
          </Section>
        </>
      )}

      {nodeType === 'branch' && (
        <>
          <Section title="入力">
            <SourceSelect
              label="調べる文章"
              node={node}
              nodes={nodes}
              edges={edges}
              value={config.source ?? FROM_LINE}
              onChange={setSource}
            />
          </Section>
          <Section title="設定">
            <label className="block">
              条件
              <select
                aria-label="条件"
                value={config.operator ?? 'contains'}
                onChange={(event) => change({ operator: event.target.value as Operator })}
                className="mt-0.5 w-full rounded border px-2 py-1"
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
                値
                <input
                  aria-label="値"
                  value={config.value ?? ''}
                  placeholder="例: 緊急"
                  onChange={(event) => change({ value: event.target.value })}
                  className="mt-0.5 w-full rounded border px-2 py-1"
                />
              </label>
            )}
            <p className="text-xs text-slate-500">大文字小文字は区別しません。</p>
          </Section>
          <Section title="出力">
            <IoList items={io.outputs} label="出力の一覧" />
          </Section>
        </>
      )}

      {nodeType === 'end' && (
        <>
          <Section title="入力">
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
                決まった文
                <textarea
                  aria-label="決まった文"
                  value={config.fixedText}
                  rows={3}
                  onChange={(event) => change({ fixedText: event.target.value })}
                  className="mt-0.5 w-full rounded border px-2 py-1 text-xs"
                />
              </label>
            )}
          </Section>
          <Section title="出力">
            <IoList items={io.outputs} label="出力の一覧" />
          </Section>
        </>
      )}
    </aside>
  );
}

/** 接続先のひな形を選ぶと、接続の設定（プロパティ）を、まとめて埋める。 */
function ConnectionPresetSelect({
  properties,
  onChange,
}: {
  properties: Record<string, string>;
  onChange: (properties: Record<string, string>) => void;
}) {
  const current = presetOf(properties) ?? CUSTOM_PRESET;
  return (
    <label className="block">
      接続先
      <select
        aria-label="接続先のひな形"
        value={current}
        onChange={(event) => {
          const preset = CONNECTION_PRESETS.find((p) => p.id === event.target.value);
          if (preset) onChange({ ...preset.properties });
        }}
        className="mt-0.5 w-full rounded border px-2 py-1"
      >
        {current === CUSTOM_PRESET && <option value={CUSTOM_PRESET}>（個別に設定した接続）</option>}
        {CONNECTION_PRESETS.map((preset) => (
          <option key={preset.id} value={preset.id}>
            {preset.label}
          </option>
        ))}
      </select>
      <span className="text-xs text-slate-500">
        API キーは <code>{'${環境変数}'}</code> で、エミュレーターの環境変数から読みます。
      </span>
    </label>
  );
}
