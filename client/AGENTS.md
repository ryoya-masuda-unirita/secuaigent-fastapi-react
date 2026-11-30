# frontend — Codex 運用ガイド

このディレクトリ配下では、ルート `AGENTS.md` の指示に加えて以下を優先すること。
内容は `client/.claude/CLAUDE.md`（Claude Code 用）と揃えている。片方を直したら、もう片方も同じように直すこと。

## 移植元リポジトリ

Angular 実装: `~/Documents/unirita-develop-pj/secuaigent-ref/client`

**このリポジトリは日々更新される**。実装前に必ず最新の Angular 実装を確認してからポートすること。

---

## 技術スタック

| 種別 | 技術 |
|---|---|
| フレームワーク | Vite + React 19 |
| 言語 | TypeScript |
| ルーティング | React Router v7 |
| スタイル | Tailwind CSS |
| サーバー状態管理 | TanStack Query（`useQuery` / `useMutation`） |
| UI 状態管理 | Zustand |
| HTTP | `fetch` ラッパー（`src/lib/api-client.ts`）でラップ |
| i18n | react-i18next |
| モック | MSW（Mock Service Worker） |
| テスト | Vitest + React Testing Library |

---

## デザイン移行の方針

**Angular のデザインを忠実に React へ移行すること。** 独自の簡易実装で代替しない。

### 移行元のデザインリソース

| リソース | パス |
|---|---|
| グローバル CSS（カラー・フォント・コンポーネント） | `~/Documents/unirita-develop-pj/secuaigent-ref/client/src/styles.css` |
| 翻訳ファイル（日本語） | `~/Documents/unirita-develop-pj/secuaigent-ref/client/public/i18n/ja.json` |
| 翻訳ファイル（英語） | `~/Documents/unirita-develop-pj/secuaigent-ref/client/public/i18n/en.json` |
| 各ページの HTML テンプレート | `*.component.html` |

### 移行手順

1. **Angular の HTML テンプレートを必ず先に読む**（`*.component.html`）
2. **`styles.css` のカスタムカラー・カスタムクラスを `src/index.css` に定義する**（`bg-surface-white`、`text-primary` 等）
3. Tailwind クラスを Angular の HTML と 1:1 で対応させる
4. Angular 固有のクラス（`app-button`、`app-form-input` 等）は同等の React コンポーネントに置き換える

### やってはいけないこと

- `bg-blue-600` などの汎用 Tailwind クラスで Angular のカスタムカラーを代用しない
- Angular HTML を読まずに独自レイアウトを実装しない
- デザインの差異を「移行元と違う」と言われるまで放置しない

---

## Angular → React 対応表

| Angular | React |
|---|---|
| Standalone Component | React Component |
| NgRx signalStore（API 呼び出し部分） | TanStack Query（`useQuery` / `useMutation`） |
| NgRx signalStore（UI 状態部分） | Zustand store |
| `withComputed` | `useMemo` |
| `@Injectable({ providedIn: 'root' })` Service | TanStack Query hooks / Zustand（singleton） |
| Angular Guard（`canActivate`） | ルート要素を包むガードコンポーネント（`src/routes/guards.tsx`。`RequireAuth` 等） |
| `loadComponent`（遅延読み込み） | `src/routes/index.tsx` の `lazyNamed()` + `page()`（`React.lazy` + `Suspense`） |
| `<mat-icon>`（Material Symbols Outlined） | `MatIcon`（`src/components/shared/icons/mat-icon.tsx`） |
| `<app-svg-icon>` | `SvgIcon`（`src/components/shared/icons/svg-icon.tsx`。移植元の全アイコンを移植済み） |
| `<app-admin-page-shell>` | `AdminPageShell`（`src/components/layouts/admin-page-shell.tsx`） |
| AuthStore の `isAdmin`・`isGroupAdmin`・`isGroupAdminOnly`・`canAccessAdminConsole`・`adminGroupIds` | `useAuthStore` の同名の値 |
| `HttpInterceptor`（モック） | MSW（Mock Service Worker） |
| `ngx-translate` | react-i18next |
| `ChangeDetectionStrategy.OnPush` | `React.memo` / `useMemo` / `useCallback` による再レンダリング最適化 |
| `src/types/` | `src/types/` |
| `src/app/core/constants/` | `src/lib/constants/` |

---

## アーキテクチャ規約

### レイヤー責務

```
Page Component        → ルーティング単位のコンポーネント
TanStack Query hooks  → API 呼び出し・キャッシュ・ローディング・エラー管理
Zustand store         → UI 状態（フィルター・選択状態・ダイアログ開閉等）
api-client.ts         → fetch のラッパー（認証ヘッダー付与等）
```

### TanStack Query のパターン

```typescript
// hooks/use-xxx.ts に切り出す
export function useXxxList(params: XxxListParams) {
  return useQuery({
    queryKey: ['xxx', params],
    queryFn: () => apiClient.get<XxxResponse>('/admin/xxx', { params }),
  });
}

export function useCreateXxx() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: CreateXxxRequest) =>
      apiClient.post<XxxResponse>('/admin/xxx', body),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['xxx'] });
    },
  });
}
```

### Zustand のパターン

```typescript
// store/xxx-store.ts
interface XxxStore {
  selectedId: string | null;
  isDialogOpen: boolean;
  setSelectedId: (id: string | null) => void;
  openDialog: () => void;
  closeDialog: () => void;
}

export const useXxxStore = create<XxxStore>((set) => ({
  selectedId: null,
  isDialogOpen: false,
  setSelectedId: (id) => set({ selectedId: id }),
  openDialog: () => set({ isDialogOpen: true }),
  closeDialog: () => set({ isDialogOpen: false }),
}));
```

### バックエンドのレスポンス形式

```typescript
interface PagedResponse<T> {
  content: T[];
  totalElements: number;
  number: number;   // 0-indexed
  size: number;
}
```

`PagedResponse` は `src/types/api-response.type.ts` にある。ただし backend の一部 API はこの形でない（ユーザー一覧の `page`、`GET /api/admin/groups` の `{ data, total, page, size }` など）。移植元の型と backend の応答の違いは `docs/issue-279/api-backend-diff.md` に一覧がある。画面を移植するときは、使う API の行を先に確認する。

### API パス・型・api-client（#279）

- **API パス**は `src/lib/constants/api-paths.ts` の `API_PATHS` を使い、文字列を直書きしない。移植元 `api-paths.config.ts` のパスのうち React から呼ぶものと、移植元で画面ごとに持っていた定数（`TEMPLATE_LIST_API_PATH`・`ASSISTANT_LIST_API_PATH`・`TRAINING_DATA_API_PATH`・`USER_LIST_API_PATH`）のパスもここにある。キー名は移植元と同じ
  - 呼ばない API のパスは持たない（#662 で、移植元でも呼ばれていない `TAGS.*` などを消した）。画面を移植して使うときに移植元から足す
  - 移植元と違い、値に `/api` を含める（例: 移植元 `/rooms` → `/api/rooms`）。ログイン系の `/auth/...` だけは `/api` を付けない（api-client が `VITE_AUTH_API_URL` を前置する。#240）
  - 足りないパスが見つかったら、画面のファイルではなく `API_PATHS` に足す
- **API の型**は `src/types/` にある（移植元 `src/types/` と同じファイル名・構成。`chat/`・`admin/` 配下も同じ）。画面ごとに API の型を作り直さない。UI だけで使う型は画面側に置いてよい
- **api-client**（`src/lib/api-client.ts`）
  - `get` / `post` / `put` / `patch` / `delete`（`delete` の本文は `options.body`）。どのメソッドも `headers`・`params` を渡せる
  - `params` の配列は同じキーを繰り返して送る（`tagIds=a&tagIds=b`）。`undefined`・`null` は送らない
  - 本文が `FormData` ならそのまま multipart で送る（`Content-Type` を付けない）
  - `responseType: 'text' | 'blob'`（既定 `json`）。204・空の本文は `null` を返す
  - エラーは `ApiError`（`status`・`body`・`method`・`path`。`message` は `HTTP {status}`）を投げる。通信自体の失敗は `status: 0`
  - 共通のエラートーストを出したくない（画面で個別に表示する）ときは `skipGlobalErrorToast: true`
  - `http(s)://` で始まる絶対 URL はベース URL を付けずに送り、401 でもセッションを破棄しない（移植元の `*FromCustomUrl`。ローカルサーバ向け）
  - SSE など `Response` をそのまま読むときは `apiClient.stream(path, { body, headers })`（共通のエラー処理は通らない）
  - 移植元 `errorInterceptor` 相当（エラートースト・401 でログイン画面へ）は `hooks/use-api-error-interceptor.ts` が `main.tsx` で登録している。共通のエラートーストは `main.tsx` で `showErrorToast`（`components/shared/toast-store.ts`）を渡して接続済み（#278）
- **共通 util**: `src/lib/utils/`（`api-datetime`・`display-date`・`validation`・`form-errors`・`scroll-to-error`・`tab-query-param`）、hooks は `use-debounced-value`・`use-tab-query-param`・`use-credit-usage`

### MSW のハンドラー（#279 で決定）

- 置き場所は `src/mocks/handlers/{機能}.ts`（例: `rooms.ts`・`admin-users.ts`）。1ファイルが `xxxHandlers`（名前が `Handlers` で終わる）配列を export するだけでよい。`src/mocks/handlers/index.ts` が `handlers/*.ts` を自動で集める（#324）ので、`index.ts` には何も足さない（並列で画面を作っても衝突しない）
- URL は `mockPath(API_PATHS.X)`（`src/mocks/utils.ts`）で書く。先頭がワイルドカードになり、ベース URL（`VITE_API_URL`・`VITE_AUTH_API_URL`）に関係なく一致する。パスパラメータは `mockPath(API_PATHS.ROOMS.DETAIL(':roomId'))` のように `:名前` を渡す
- `handlers` はテスト全体（`src/test/setup.ts`）の既定の応答。テストごとに変えたい応答は、テストの中で `server.use(...)` で上書きする（`afterEach` で元に戻る）
- 応答の形は backend（`server/app/schemas`）の実際の応答に合わせる。移植元のモック（`core/mocks/handlers/*.mock.ts`）は backend と形が違う場合があるため、そのまま写さない
- 現在 MSW はテストだけで使う（開発サーバーでのモック起動はしていない）

---

## ディレクトリ構造

ページ（ルート 1 つ分の画面）は `src/routes/` に **URL と同じ階層**で置く。移植元の `features/admin/management/*`（URL は `/admin/*`）は `src/routes/admin/*` になる。

```
src/
├── routes/                       # ページ（URL と同じ階層）
│   ├── index.tsx                 # ルート定義（全画面の枠を定義済み。画面の移植では触らない）
│   ├── guards.tsx                # 権限ガード（移植元 core/guards）
│   ├── auth/                     # /auth/login・/auth/password/reset
│   ├── admin/                    # /admin/*（管理コンソール。移植元 features/admin/management）
│   │   ├── users/  groups/  tenant/  chat-history/  assistants/  templates/  feedback/  training-data/
│   ├── chat/                     # /chat/new・/chat/assistant・/chat/:roomId・/chat/viewer/:chatId・/chat/share/:shareId
│   ├── library/                  # /library・/library/:id
│   ├── chat-shared-history/      # /chat-shared-history/:roomId
│   ├── feedback-preview/         # /feedback-preview/:roomId
│   ├── users/                    # /users*（旧ユーザー管理）
│   ├── reports/  settings/
├── components/
│   ├── features/<機能>/          # その画面・機能だけで使う部品（例: features/admin/users/user-table.tsx、features/chat/...）
│   ├── layouts/                  # 管理レイアウト・サイドバー・AdminPageShell・認証レイアウト
│   └── shared/                   # 複数画面で使う共通部品（共通 UI。使い方は `README.md`）。icons/ に SvgIcon・MatIcon・AppMatIcon
├── hooks/                        # TanStack Query hooks（use-xxx.ts）
├── store/                        # Zustand stores
├── lib/
│   ├── api-client.ts             # fetch のラッパー
│   └── constants/                # routes.ts（ルート定数）・layout.ts（サイドバー設定）・api-paths.ts（API パス）
├── types/                        # 型定義（API レスポンス型等）
└── test/                         # テストの共通設定・ヘルパー（render-app.tsx・icon-queries.ts・sort-menu.tsx）。テスト専用のコードは本番の場所に置かない
```

### ルート・ガード・サイドバーの前提（#277 で定義済み）

- **全画面のパス・ルートの枠・ガードは `src/routes/index.tsx` に定義済み**。画面の移植は完了しており、仮画面（`NotPortedPage`）は削除した
- ルート定数は `src/lib/constants/routes.ts` の `ROUTES`（移植元 `routes.config.ts` と同じ名前・同じ値）。遷移先は文字列を直書きせず `ROUTES.APP.ADMIN_GROUP_DETAIL(id)` 等を使う
- ガードの割り当ては移植元と同じ（`/admin/*` は `RequireAdminConsole`、テナント管理者だけの画面は `RequireTenantAdmin`、グループ詳細は `RequireGroupAccess`、旧ユーザー管理・レポート・設定は `RequireAdmin`）。画面の中で権限を見たいときは `useAuthStore` の `isAdmin`・`isGroupAdminOnly`・`adminGroupIds` 等を使う
- サイドバー（`src/components/layouts/sidebar.tsx`）のナビ項目・管理メニュー（権限別）・ユーザーメニューは定義済み。モード（通常・管理・戻る）は URL から決まる（`sidebar-mode.ts`）
- サイドバーから開くダイアログは仮ファイルになっている。担当はそのファイルだけを書き換える（`open`・`onClose` の props は変えない）
  - 新しいチャット: `src/components/features/chat/new-chat-dialog.tsx`（#284）
  - チャット検索: `src/components/features/chat/chat-search-modal.tsx`（#287）
  - クレジット確認: `src/components/layouts/usage-dialog.tsx`（担当未定）
- モバイルでサイドバーを開くボタンは移植元どおり `PageHeader`（`components/shared/page-header.tsx`）が持つ（`AdminLayout` の仮のボタンは #278 で削除した）。画面を作るときは `AdminPageShell` の `header` に `PageHeader` を渡す
- サイドバーは `/dashboard`・`/chat/new` へ移るたびに TanStack Query の `['assistants']`・`['prompt-templates']` を無効化する（移植元と同じ）。アシスタント一覧・テンプレート一覧の query key はこの 2 つを先頭にする
- 用語集（`/glossary` 配下）・データソースは移植元で非表示にした機能のため、ルートもサイドバー項目も作らない
- i18n 辞書（`public/i18n/ja.json`・`en.json`）は、**`src` の本番コードが参照するキーだけを持つ**（#662 で「移植元を丸ごと持つ」から変えた。移植元でも使われていない部品のキーなど、未参照のキーを ja から 465 件・en から 460 件（和集合 486 件）消した）
  - 文言は移植元の辞書と同じにする。画面の移植でキーが要るときは、移植元の `public/i18n/ja.json`・`en.json` から必要なキーだけを値ごと写す。並べる位置は移植元と同じにする（並行作業で衝突したとき機械的に解けるように）
  - ja と en は同じキー集合にする（片方だけのキーは作らない）。移植元が ja にしか持たないキーは、en にも英訳を足す（今は 17 件。`COMMON.COMPLETE`・`LEARNING_DATA.EDIT_*_ID_*`・`VALIDATION.PASSWORD_MISMATCH` など）
  - 使わなくなったキーは消す。`src/lib/i18n-dictionary.test.ts` が「ja・en のキーの一致」「辞書の全キーが本番コードから参照されている」「本番コードが参照するキーが辞書にある」を確かめる。テストの `t()` は辞書を読まずキー名を返すため、画面のテストではキーの消し漏れ・足し忘れは見つからない
  - キーは文字列リテラル（`'COMMON.SAVE'`）で書く。前方一致で組み立てるのは `FEEDBACK.${message}`（`feedback-learning-operation.ts` の notify）だけで、残りの部分（`'LEARNING_DATA_CHANGED'` など）もリテラルで書く。新しく組み立てるときは、テストの `DYNAMIC_KEYS` に足す
  - React 独自のキー（移植元の ja・en のどちらにもない）: `AUTH.LOGIN.TENANT_ID_LABEL`・`AUTH.LOGIN.TENANT_ID_PLACEHOLDER`・`COMMON.CLEAR`・`COMMON.OPEN_MENU`・`COMMON.SELECT_ROW`・`ADMIN.LIBRARY.TAGS.CREATE_FAILED`・`ADMIN.LIBRARY.TAGS.UPDATE_FAILED`・`TENANT.FILTER_USER_SUPPORT`
  - `AUTH.PERMISSION` は移植元でも辞書にないまま参照している（移植元と同じ表示）。テストで例外にしている

### 画面を直す・足す手順

全画面を移植済みで、仮ファイル（`NotPortedPage`）はもうない（#536）。

1. 既存の画面を移植元に合わせて直すときは、`src/routes/index.tsx` で対象のパスと import 先を確認し、その画面のファイル（例: `src/routes/admin/users/user-list.tsx`）だけを直す。i18n のキーが足りなければ、上の「i18n 辞書」の項に従って移植元から写す。**export 名（例: `AdminUserListPage`）は変えない**（`routes/index.tsx` が名前で遅延読み込みしているため）
2. 移植元に新しい画面（ルート）が増えたときだけ、移植元の `routes.config.ts`・`*.routes.ts` に合わせて、`lib/constants/routes.ts` の `ROUTES`（同じ名前・同じ値）、`routes/index.tsx` の `lazyNamed()` とガード、必要ならサイドバー（`components/layouts/sidebar.tsx`・`lib/constants/layout.ts`）を足す。i18n 辞書は上の「i18n 辞書」の項に従う
3. 管理画面は `AdminPageShell` で包み、`header` に共通 UI（#278）の `PageHeader` を渡す（移植元の `<app-admin-page-shell [titleKey]="...">` に相当）

   ```tsx
   export function AdminUserListPage() {
     return (
       <AdminPageShell header={<PageHeader titleKey="ADMIN_CONSOLE.USER_MANAGEMENT" />}>
         ...
       </AdminPageShell>
     );
   }
   ```

4. その画面だけで使う部品は `src/components/features/<機能>/`、API 呼び出しは `src/hooks/use-xxx.ts`、型は `src/types/`、API パスは `src/lib/constants/api-paths.ts`（#279 で整備。足りなければ追加）に置く
5. 子ルートを持つ画面（グループ詳細のタブ）は、親の画面に `<Outlet />` を置く（子ルートは定義済み）
6. テストはページ・部品と同じ場所に、対象と同じ名前で `*.test.tsx` を置く（チケット番号ごとのテストファイルは作らず、対象部品のテストに足す）。ガード・レイアウト込みで描画したいときは `src/test/render-app.tsx` の `renderApp(path)` と `setAuthUser(FIXTURE_TENANT_ADMIN)` 等を使う。`src/routes/index.test.tsx`・`guards.test.tsx` は画面の中身に依存しない（パスの一致と遷移先 URL だけを見る）ため直さなくてよい。ただし画面が描画時に API を呼ぶ場合、`guards.test.tsx` で MSW の未定義リクエストのエラーが出ることがあるので、そのときは `src/mocks/handlers/` に自分の API のハンドラーのファイルを足す（自動で登録される）


---

## 開発コマンド

```bash
# 開発サーバー起動
npm run dev

# ビルド
npm run build

# テスト
npm test

# 型チェック
npm run type-check

# Lint
npm run lint
```

---

## コーディング規約

- `any` 型は使わない。型定義を `src/types/` に作成すること
- 文言の i18n の扱いは `client/.claude/CLAUDE.md` の「コーディング規約」に従う
- コメントは「なぜそうしているか」を書く。コードをそのまま言葉にするコメントは書かない

---

## テスト

### テストフレームワーク

Vitest + React Testing Library を使用する。

```typescript
import { vi, describe, test, expect, beforeEach } from 'vitest';
```

### 命名規則

```typescript
// describe は日本語でグループ化する
describe('XxxComponent', () => {
  describe('初期表示', () => { ... });
});

// test はユーザー視点の振る舞いで書く
test('テンプレートを新規作成できること', ...);
test('名前を入力しないと作成できないこと', ...);

// フィクスチャデータは FIXTURE_ プレフィックス
const FIXTURE_TEMPLATE: Template = { id: '1', name: 'test', ... };
```

---

## HITL 補足

- UI 実装やテストが完了したら、その単位で `06_タスクリスト.md` を更新する
- 動作確認結果は `08_動作確認.md` に事実のみ記録する

## 補足

- frontend 移植 Issue に着手するときは、ルート `AGENTS.md` と `.codex/skills/naw-frontend-issue-workflow/SKILL.md` を先に読むこと
- backend API の実装が未完了なら、frontend 単独で無理に進めず依存関係を整理すること
