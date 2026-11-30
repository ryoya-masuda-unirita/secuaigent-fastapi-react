# PeriodFilter（期間フィルター）

移植元: `shared/components/filter/period-filter/`（`period-filter.component.*`）→ `period-filter.tsx`

プリセット（全期間・今日・過去7日間・過去30日間）と「期間を指定」（カレンダーで開始日・終了日を選ぶ）を持つフィルター。PC はトリガーの下にパネル、モバイル（幅 768px 未満）はボトムドロワー。外側クリック・Escape で閉じる。

```tsx
const [period, setPeriod] = useState<string | null>('');
const [range, setRange] = useState<PeriodRange | null>(null);

<PeriodFilter
  value={period}
  range={range}
  onValueChange={setPeriod}
  onRangeChange={setRange}
  testidPrefix="chat-history-period"
/>;
```

| props | 型 | 既定値 | 説明 |
|---|---|---|---|
| `options` | `PeriodOption[]` | 全期間 / 今日 / 7日 / 30日 | `{ value, label(i18n キー) }` |
| `placeholder` | `string` | `'COMMON.PERIOD_FILTER.ALL_PERIODS'` | 未選択時の文言（i18n キー） |
| `size` | `'default' \| 'small'` | `'default'` | 高さ 48px / 36px |
| `disabled` | `boolean` | `false` | |
| `allowCustom` | `boolean` | `true` | 「期間を指定」を出す |
| `testidPrefix` | `string \| null` | `null` | `${prefix}-trigger` / `-option` / `-custom` / `-from-input` / `-to-input` / `-apply-button` / `-calendar-today` を付ける |
| `value` | `string \| null` | `null` | 選択中のキー。期間指定は `'custom'` |
| `range` | `PeriodRange \| null` | `null` | `{ from, to }`（`YYYY/MM/DD`） |
| `onValueChange` | `(value: string) => void` | | |
| `onRangeChange` | `(range: PeriodRange \| null) => void` | | |
| `onSelectionChange` | `(change: PeriodChange) => void` | | `{ value, range }` |
| `className` | `string` | | ホスト要素に足すクラス |

#### period-filter-utils.ts

| 関数 | 説明 |
|---|---|
| `resolvePeriodRange(period, range)` | 選択を暦日 `{ from, to }` にする（プリセットは `YYYY-MM-DD`、custom はそのまま） |
| `toDateTimeRange({ from, to })` | 暦日を「開始日 0:00」「終了日の翌日 0:00」の UTC ISO 文字列にする（API に送る直前に使う） |

```ts
const params = toDateTimeRange(resolvePeriodRange(period ?? '', range));
// => { from: '2026-10-02T15:00:00.000Z', to: '2026-10-09T15:00:00.000Z' }
```

