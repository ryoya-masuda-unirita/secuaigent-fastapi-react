# Toast（`useToastStore` / `ToastContainer`）

移植元: `core/services/toast.service.ts`・`shared/components/toast-container`。右上に積んで表示し、時間が来たら消えます（success 3 秒・error 5 秒・warning 4 秒・info 3 秒。`0` 以下で自動では消えない）。
`ToastContainer` は `main.tsx` に置いてあるので、画面からは呼ぶだけです。

```tsx
const toast = useToastStore();
toast.success(t('ADMIN.USER_MANAGEMENT.CREATED'));

// コンポーネントの外（mutation の onError など）
useToastStore.getState().error(t('COMMON.ERROR'));
```

| 関数 | 説明 |
|---|---|
| `success(message, duration?)` / `error(...)` / `warning(...)` / `info(...)` | トーストを出す |
| `remove(id)` / `clear()` | 消す |

