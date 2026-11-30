import { useRef, type ReactNode } from 'react';
import type { Edge } from '@xyflow/react';
import type { PropertyCandidate, PropertyCatalog } from '../api/types';
import { previousNode, sourceOptions, type FlowNode, type IoItem } from '../editor/model';
import { FIXED_TEXT, FROM_LINE } from './panelUtils';
import { SecretInput } from './ConnectionEditor';
import { CloseIcon, PlusIcon } from './icons';
import { FIELD_INPUT, FIELD_LABEL } from './nodeStyle';

export function Section({ title, hint, children }: { title: string; hint?: string; children: ReactNode }) {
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
export function IoList({ items, label }: { items: readonly IoItem[]; label: string }) {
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

export function Checkbox({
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
export function SourceSelect({ label, node, nodes, edges, extra, value, onChange }: SourceSelectProps) {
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

interface PropertiesEditorProps {
  properties: Record<string, string>;
  candidates: PropertyCandidate[];
  /** 接続先で扱う名前（ここには出さない）。 */
  hidden: ReadonlySet<string>;
  envVars: PropertyCatalog['envVars'];
  onChange: (properties: Record<string, string>) => void;
}

/** そのほかのプロパティ（TEMPERATURE など）。名前は、アダプターの候補から選ぶ。 */
export function PropertiesEditor({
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
