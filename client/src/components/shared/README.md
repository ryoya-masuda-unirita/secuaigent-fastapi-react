# 共通 UI 部品（`src/components/shared/`）

画面で使う共通 UI 部品（ボタン・ダイアログ・表・フォーム・選択など）の API リファレンスです（Issue #278）。移植元 `secuaigent/client` の `shared/components/*` と `core/services`（toast・dropdown）を移したものです。
読み手は、画面を移植・実装する人です。移植元テンプレートの `<app-xxx>` を、ここの部品に置き換えてください。
読み方は、まず「共通の約束事」を読み、あとは下の目次から部品の説明へ進みます。各節は「使い方の例 → props → 注意点」の順です。

## 共通の約束事

### 移植元との対応

| 移植元（Angular） | React |
|---|---|
| `<app-xxx class="...">`（ホスト要素のクラス） | `className` prop。部品のルート要素に `app-xxx` クラスと一緒に付く |
| `model()` / `[(value)]` / ControlValueAccessor（`formControl`） | 制御コンポーネント: `value` + `onValueChange(value)` |
| `output()`（例: `selectionChange`） | `on` + PascalCase の prop（例: `onSelectionChange`） |
| `<ng-content>` | `children` |
| `TemplateRef` の input（例: `actionsTemplate`、`menuTpl`） | `ReactNode` または描画関数（例: `renderActions={(row) => ...}`） |
| `MatDialog.open(DialogComponent, { data })` | `<Dialog open={...} onClose={...} {...data} />` |
| `ToastService` | `useToastStore`（`toast-store.ts`）。API の共通エラートーストは `showErrorToast`（`main.tsx` で接続済み） |
| `DropdownService` | `dropdownService`（`dropdown-service.ts`） |
| `UiStore.isMobile` | `useIsMobile()`（`use-is-mobile.ts`、幅 768px 未満をモバイル） |
| `src/types/common.ts` の `SelectOption`、`tab.type.ts` の `TabItem`、`table.interface.ts` | `types.ts` |

移植元でもどの画面からも使われていない部品（`dropdown-select`・`date-range-select`・`circular-progress`・`radio`）は移植しない（#662 で削除）。ラジオボタンは `FormRadio` を使う。

### 文言

`useTranslation()` の `t()` で翻訳する。props の説明に「i18n キー」とあるものは、キーを渡す（部品の中で翻訳する）。
テストでは i18n を初期化しないので、`t()` はキーをそのまま返す。テストはキーで検証する。
このファイルの例に出てくるキー（`ADMIN.USER_MANAGEMENT.*` など）には説明用の仮のものがある。実際に使うキーは辞書（`public/i18n/*.json`）にあるものにする。

### アイコン

アイコンは `icons/` にある（レイアウト側の #277 と共通）。

- `MatIcon`（`icons/mat-icon.tsx`）: 移植元テンプレートの `<mat-icon class="...">name</mat-icon>`。`name` と大きさ `size`（px）を渡す。`material-symbols-outlined` フォントのリガチャで描画する。旧名（`expand_more` など）も描画できるので `name` は文字列も受け取る
- `AppMatIcon`（`icons/app-mat-icon.tsx`）: 移植元の `<app-mat-icon [icon]="...">`。`icon` を渡し、外側の要素の font-size（`text-[20px]!` など）に合わせて 1em で描画する
- `SvgIcon`（`icons/svg-icon.tsx`）: 移植元の `<app-svg-icon name="...">`。20x20 の SVG パス辞書（`icons/svg-icon-paths.ts`）から描画する

```tsx
<MatIcon name="close" size={20} />
<AppMatIcon icon="check" className="text-[22px]! text-brand-primary" />
<SvgIcon name="arrowDown" className="w-5 h-5 text-text-weak" />
```

### CSS の置き場所

- `src/index.css`: 移植元 `styles.css` をそのまま移したもの（色・文字サイズのトークン、`.dropdown-menu`・`.table-list-row`・`.icon-button`・`.combobox-*` などのグローバルなクラス）。中身は移植元と同じに保ちます
- `<部品名>.css`: 移植元の component SCSS。`:host` は部品のルート要素のクラス（`.app-<部品名>`）に置き換えてスコープしています
- `cdk-overlay.css`・`dialog.css`: 移植元が前提にしている Angular CDK / Material の基本スタイル。`index.css` 側の上書き（`.cdk-overlay-backdrop`、`.mdc-dialog__surface` など）がそのまま効くよう、同じクラス名で DOM を組んでいます
- `host-selectors.css`: 移植元 `styles.css` のうち要素セレクタ（`app-button.dialog-cancel-btn`、`app-checkbox:has(...)`）を使うルールのクラスセレクタ版

### アプリのルートに置くもの

移植元 `app.ts` と同じく、`src/main.tsx` に次の 2 つを置いてある。画面側で置く必要はない。

- `<ToastContainer />`（トーストの表示先）
- `<DropdownBackdrop />`（`dropdownService` がモバイル幅で出す暗幕）

### クラス結合

`class-names.ts` の `cx(...)` で、移植元の `[class.xxx]` / `[ngClass]` を 1 本の className にまとめる。

## 部品の目次

### ボタン・アイコンボタン

- [Button](docs/button.md)
- [IconButton](docs/iconbutton.md)

### チェック・スイッチ

- [Checkbox](docs/checkbox.md)
- [Switch](docs/switch.md)

### ダイアログ・通知

- [Dialog](docs/dialog.md)
- [Toast（`useToastStore` / `ToastContainer`）](docs/toast-usetoaststore-toastcontainer.md)
- [dropdownService / DropdownBackdrop](docs/dropdownservice-dropdownbackdrop.md)

### 一覧・ページ

- [Table](docs/table.md)
- [TableList / TableListItem](docs/tablelist-tablelistitem.md)
- [Pagination](docs/pagination.md)
- [FilterPagination](docs/filter-pagination.md)
- [Tab](docs/tab.md)
- [PageHeader](docs/pageheader.md)
- [ContextMenu](docs/contextmenu.md)

### 選択系（Select ほか）

共通の約束:

- 値は制御コンポーネントとして `value` + `onValueChange` で受け渡す。移植元の `model()` と同じく、親が `value` を更新しなくても部品の中で選んだ値は表示に残る（`[value]` + `(selectionChange)` だけの使い方も移植元どおり動く）。
- 移植元で `<app-xxx class="...">` とホスト要素に付けていたクラスは `className` に渡す。
- 画面幅 768px 未満（`useIsMobile()`）ではボトムドロワーで開く。
- 選択肢の型は `types.ts` の `SelectOption<T>`（`label`・`value`・`disabled?`・`description?`・`category?`）。
- 補助フックは `select-hooks.ts`（`useModelState`・`useLatestRef`・`useDocumentClick`・`useWindowEvent`・`getClippingAncestorBounds`）。

- [Select](docs/select.md)
- [SelectWithSearch](docs/selectwithsearch.md)
- [ChunkSelect](docs/chunkselect.md)
- [MultiSelect](docs/multiselect.md)
- [ComboboxMulti](docs/comboboxmulti.md)
- [FormSelect](docs/formselect.md)

### フォーム部品

フォーム系の部品はどれも制御コンポーネント（`value` を親が持ち、`onValueChange` で受け取って戻す）。`label` などの文言は呼び出し側で `t()` 済みの文字列を渡す（移植元も部品の中では翻訳しない）。エラー・警告は文字列を渡すと表示される。

- [FormInput](docs/forminput.md)
- [FormTextarea](docs/formtextarea.md)
- [FormSwitch](docs/formswitch.md)
- [FormRadio](docs/formradio.md)
- [FormSortInput](docs/formsortinput.md)
- [FormCombobox](docs/formcombobox.md)
- [SearchInput](docs/searchinput.md)
- [FilterSearch / useListFilterInputs](docs/filter-search.md)

### フィルター・ファイル・ローディングほか

- [PeriodFilter（期間フィルター）](docs/periodfilter.md)
- [FileUpload（ファイルのドロップ・選択）](docs/fileupload.md)
- [FileChip（添付ファイルのチップ）](docs/filechip.md)
- [FileImageChip（添付画像のサムネイル）](docs/fileimagechip.md)
- [FileChipDocument（文書ファイルのチップ）](docs/filechipdocument.md)
- [CircularLoading（リングのローディング）](docs/circularloading.md)
- [Skeleton / SkeletonBlock（読み込み中のプレースホルダー）](docs/skeleton-skeletonblock.md)
- [Loading（ロゴつきローディング）](docs/loading.md)
- [OptionalLabel（「任意」ラベル）](docs/optionallabel.md)
- [MarkdownView（Markdown・チャート・mermaid の描画）](docs/markdownview-markdown-mermaid.md)

