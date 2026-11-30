import { describe, expect, test } from 'vitest';
import ja from '../../public/i18n/ja.json';
import en from '../../public/i18n/en.json';

// 辞書は「src の本番コードが参照するキーだけを ja・en の両方に持つ」（#662。client/.claude/CLAUDE.md）。
// テストの t() は辞書を読まずキー名を返すため、キーの消し漏れ・足し忘れは画面のテストでは見つからない。ここで見張る

/** 本番コード（テスト・モック・テスト用ヘルパー以外）。キーの参照を探すため文字列のまま読む */
const SOURCES: Record<string, string> = import.meta.glob(
  ['/src/**/*.{ts,tsx}', '!/src/**/*.test.{ts,tsx}', '!/src/mocks/**', '!/src/test/**'],
  { query: '?raw', import: 'default', eager: true },
);

/** 引用符・バッククォートで囲まれた、キーの形（`AAA.BBB_CCC`）の文字列 */
const KEY_LITERAL_PATTERN = /['"`]([A-Z][A-Z0-9_]*(?:\.[A-Z0-9_]+)+)['"`]/g;

/** キーの形をしているが i18n のキーではない文字列の前方一致（コメント中の `API_PATHS.MESSAGES.CONTENT` など） */
const NON_KEY_PREFIXES = ['API_PATHS.'];

/**
 * 前方一致で組み立てるキー。`prefix` の下のキーは、`file` の中の `call(...)` の引数に
 * 残りの部分（`'LEARNING_DATA_CHANGED'` など）がリテラルとして現れれば参照とみなす
 */
const DYNAMIC_KEYS = [
  // notify が `i18n.t(\`FEEDBACK.${message}\`)` で組み立てる
  { prefix: 'FEEDBACK.', file: '/src/components/features/admin/feedback/feedback-learning-operation.ts', call: 'notify' },
];

/** 参照しているが辞書にないことを認めるキー（理由つき） */
const MISSING_KEYS_ALLOWED = new Set([
  // 移植元（group-members.component.html）でも辞書にないまま参照している。移植元と同じ表示にしている
  'AUTH.PERMISSION',
]);

type Dictionary = { [key: string]: string | Dictionary };

/**
 * 辞書のキーを `A.B.C` の形に平らにする。
 *
 * Parameters
 * ----------
 * dictionary : Dictionary
 *     i18n 辞書
 * prefix : string
 *     親のキー（`A.B.`）
 *
 * Returns
 * -------
 * string[]
 *     末端のキーの一覧
 */
function flattenKeys(dictionary: Dictionary, prefix = ''): string[] {
  return Object.entries(dictionary).flatMap(([key, value]) =>
    typeof value === 'string' ? [`${prefix}${key}`] : flattenKeys(value, `${prefix}${key}.`),
  );
}

/**
 * 本番コードに現れる、キーの形の文字列リテラルを集める（i18n のキーではないものを除く）。
 *
 * Returns
 * -------
 * Set<string>
 *     キーの形の文字列リテラル
 */
function collectKeyLiterals(): Set<string> {
  const literals = new Set<string>();
  for (const source of Object.values(SOURCES)) {
    for (const match of source.matchAll(KEY_LITERAL_PATTERN)) {
      if (!NON_KEY_PREFIXES.some((prefix) => match[1].startsWith(prefix))) literals.add(match[1]);
    }
  }
  return literals;
}

/**
 * 前方一致で組み立てるキーのうち、組み立てる呼び出しの引数に現れるものを集める。
 *
 * Returns
 * -------
 * Set<string>
 *     組み立てた結果のキー（`FEEDBACK.LEARNING_DATA_CHANGED` など）
 */
function collectDynamicKeys(): Set<string> {
  const keys = new Set<string>();
  for (const { prefix, file, call } of DYNAMIC_KEYS) {
    const source = SOURCES[file];
    // ファイルの移動・名前の変更で 0 件になり、配下のキーがすべて未参照と誤らないよう、先に確かめる
    if (source === undefined) throw new Error(`動的キーを組み立てるファイルがない: ${file}`);
    for (const callMatch of source.matchAll(new RegExp(`\\b${call}\\(([^;]*?)\\);`, 'g'))) {
      for (const suffix of callMatch[1].matchAll(/'([A-Z][A-Z0-9_]*)'/g)) {
        keys.add(`${prefix}${suffix[1]}`);
      }
    }
  }
  return keys;
}

const jaKeys = flattenKeys(ja as Dictionary);
const enKeys = flattenKeys(en as Dictionary);

describe('i18n 辞書', () => {
  test('本番コードと、動的キーを組み立てる呼び出しを読み込めていること', () => {
    // glob の指定を誤って 0 件になると、下の未参照の検査がすべてのキーを「未参照」と誤る
    expect(Object.keys(SOURCES).length).toBeGreaterThan(100);
    expect(collectDynamicKeys().size).toBeGreaterThan(0);
  });

  test('日本語と英語の辞書が同じキーを持つこと', () => {
    const jaOnly = jaKeys.filter((key) => !enKeys.includes(key));
    const enOnly = enKeys.filter((key) => !jaKeys.includes(key));

    expect({ jaOnly, enOnly }).toEqual({ jaOnly: [], enOnly: [] });
  });

  test('辞書のキーがすべて本番コードから参照されていること', () => {
    const referenced = new Set([...collectKeyLiterals(), ...collectDynamicKeys()]);

    expect(jaKeys.filter((key) => !referenced.has(key))).toEqual([]);
  });

  test('本番コードが参照するキーがすべて辞書にあること', () => {
    const referenced = [...collectKeyLiterals(), ...collectDynamicKeys()];

    expect(referenced.filter((key) => !jaKeys.includes(key) && !MISSING_KEYS_ALLOWED.has(key))).toEqual([]);
  });
});
