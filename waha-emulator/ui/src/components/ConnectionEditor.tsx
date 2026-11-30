import { useState } from 'react';

import { MASK, type EnvVar, type VendorField, type VendorSpec } from '../api/types';
import { applyVendor, envReferenceName, findVendor } from '../editor/model';
import { CheckIcon, KeyIcon } from './icons';
import { FIELD_INPUT, FIELD_LABEL as LABEL } from './nodeStyle';

/** 環境変数のプルダウンで、一覧にない名前を打つときの値。 */
const OTHER_ENV = '__other__';
const ENV_NAME_PATTERN = /^[A-Za-z_][A-Za-z0-9_]*$/;

interface SecretProps {
  field: VendorField;
  value: string;
  envVars: readonly EnvVar[];
  onChange: (value: string) => void;
}

/**
 * 秘密の値（API キー・パスワード）の入力。保存済みで伏せた値は「設定済み」と出す。
 * 既定は、環境変数（`${名前}`）から選ぶ（DB に保存するときは、平文を書けないため）。
 */
export function SecretInput({ field, value, envVars, onChange }: SecretProps) {
  const referenced = envReferenceName(value);
  const [mode, setMode] = useState<'env' | 'direct'>(
    // 伏せた値を「変更」したときも、環境変数から選ぶところから始める
    referenced !== null || value === '' || value === MASK ? 'env' : 'direct',
  );
  const known = referenced !== null && envVars.some((env) => env.name === referenced);
  // 一覧にない名前を打っている途中（形が整うまでは値を空にするため、打った文字はここに持つ）
  const [otherName, setOtherName] = useState<string | null>(
    referenced !== null && !known ? referenced : null,
  );
  const label = `${field.label}（${field.name}）`;

  if (value === MASK) {
    return (
      <div>
        <span className={LABEL}>{label}</span>
        <div className="mt-1 flex items-center gap-2 rounded-lg border border-emerald-500/30 bg-emerald-500/8 px-3 py-2 text-sm">
          <CheckIcon size={14} className="text-emerald-600 dark:text-emerald-400" />
          <span className="flex-1 text-emerald-700 dark:text-emerald-300">
            設定済み（保存済みの値を使います）
          </span>
          <button
            type="button"
            onClick={() => onChange('')}
            className="text-xs font-medium text-primary hover:underline"
          >
            変更
          </button>
        </div>
      </div>
    );
  }

  const selected = otherName !== null ? OTHER_ENV : (referenced ?? '');
  const chosen = envVars.find((env) => env.name === referenced);
  const unset = referenced !== null && (!chosen || !chosen.set);

  return (
    <div>
      <div className="flex items-center justify-between">
        <span className={LABEL}>{label}</span>
        <div
          role="group"
          aria-label={`${field.name}の入れ方`}
          className="flex rounded-md bg-subtle p-0.5 text-[11px]"
        >
          {(['env', 'direct'] as const).map((candidate) => (
            <button
              key={candidate}
              type="button"
              aria-pressed={mode === candidate}
              onClick={() => {
                setMode(candidate);
                setOtherName(null);
                onChange('');
              }}
              className={`rounded px-2 py-0.5 font-medium ${
                mode === candidate ? 'bg-surface text-fg shadow-sm' : 'text-muted'
              }`}
            >
              {candidate === 'env' ? '環境変数' : '直接入力'}
            </button>
          ))}
        </div>
      </div>
      {mode === 'env' ? (
        <>
          <div className="relative">
            <KeyIcon
              size={14}
              className="pointer-events-none absolute top-1/2 left-3 mt-0.5 -translate-y-1/2 text-faint"
            />
            <select
              aria-label={`${field.name}の環境変数`}
              value={selected}
              onChange={(event) => {
                const next = event.target.value;
                setOtherName(next === OTHER_ENV ? '' : null);
                onChange(next === OTHER_ENV || next === '' ? '' : `\${${next}}`);
              }}
              className={`${FIELD_INPUT} pl-8`}
            >
              <option value="">環境変数を選ぶ</option>
              {envVars.map((env) => (
                <option key={env.name} value={env.name}>
                  {env.name}
                  {env.set ? '' : '（値が空）'}
                </option>
              ))}
              <option value={OTHER_ENV}>一覧にない名前を入れる…</option>
            </select>
          </div>
          {selected === OTHER_ENV && (
            <input
              aria-label={`${field.name}の環境変数の名前`}
              value={otherName ?? ''}
              placeholder="例: MY_API_KEY"
              onChange={(event) => {
                const next = event.target.value.trim();
                setOtherName(next);
                onChange(ENV_NAME_PATTERN.test(next) ? `\${${next}}` : '');
              }}
              className={`${FIELD_INPUT} font-mono`}
            />
          )}
          {referenced && (
            <p className="mt-1 font-mono text-[11px] text-muted">
              保存する値: {`\${${referenced}}`}
            </p>
          )}
          {unset && (
            <p className="mt-1 text-xs text-amber-600 dark:text-amber-400">
              エミュレーターに、この環境変数の値がありません。保存の検証で失敗します（onprem/.env
              などで設定してください）
            </p>
          )}
        </>
      ) : (
        <>
          <input
            aria-label={`${field.name}の値`}
            type="password"
            autoComplete="off"
            value={value}
            onChange={(event) => onChange(event.target.value)}
            className={FIELD_INPUT}
          />
          <p role={value ? 'alert' : undefined} className="mt-1 text-xs text-amber-600 dark:text-amber-400">
            {field.name} は DB に平文で保存できません。「環境変数」に切り替えて名前を選んでください
          </p>
        </>
      )}
    </div>
  );
}

interface Props {
  title: string;
  /** VENDOR を書くプロパティの名前（生成AI・埋め込みは VENDOR、ベクトル DB は VDB_VENDOR）。 */
  vendorKey: string;
  vendors: readonly VendorSpec[];
  envVars: readonly EnvVar[];
  properties: Record<string, string>;
  onChange: (properties: Record<string, string>) => void;
}

/** 接続先。VENDOR をプルダウンで選ぶと、その VENDOR に要る欄だけを出す。 */
export function ConnectionEditor({
  title,
  vendorKey,
  vendors,
  envVars,
  properties,
  onChange,
}: Props) {
  const current = properties[vendorKey] ?? '';
  // 名前でも ID でも書けるため、どちらでも候補に合わせる
  const vendor = findVendor(vendors, current);
  const set = (name: string, value: string) => onChange({ ...properties, [name]: value });

  return (
    <div className="space-y-3">
      <label className="block">
        <span className={LABEL}>{title}</span>
        <select
          aria-label={title}
          value={vendor?.name ?? current}
          onChange={(event) => {
            const next = vendors.find((v) => v.name === event.target.value);
            if (next) onChange(applyVendor(properties, vendorKey, next, vendors));
          }}
          className={FIELD_INPUT}
        >
          {!vendor && (
            <option value={current}>
              {current ? `${current}（候補にない値）` : '選んでください'}
            </option>
          )}
          {vendors.map((candidate) => (
            <option key={candidate.name} value={candidate.name}>
              {candidate.label}
            </option>
          ))}
        </select>
      </label>
      {vendor && vendor.fields.length === 0 && (
        <p className="rounded-lg bg-subtle px-3 py-2 text-xs text-muted">
          確認用の接続です。外部には送らず、URL・キーは要りません
        </p>
      )}
      {vendor?.fields.map((field) =>
        field.secret ? (
          <SecretInput
            // VENDOR を替えたら、入れ方（環境変数・直接入力）も選び直す
            key={`${vendor.name}-${field.name}`}
            field={field}
            value={properties[field.name] ?? ''}
            envVars={envVars}
            onChange={(value) => set(field.name, value)}
          />
        ) : (
          <label key={`${vendor.name}-${field.name}`} className="block">
            <span className={LABEL}>
              {field.label}（{field.name}）
            </span>
            <input
              aria-label={field.name}
              value={properties[field.name] ?? ''}
              placeholder={field.placeholder || field.default}
              onChange={(event) => set(field.name, event.target.value)}
              className={FIELD_INPUT}
            />
          </label>
        ),
      )}
    </div>
  );
}
