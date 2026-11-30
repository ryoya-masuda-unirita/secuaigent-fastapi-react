# PageHeader

移植元: `shared/components/page-header`。サイドバーの開閉は `useUiStore().toggleMobileSidebar`、戻るは `navigate(-1)`、言語切替は `i18n.changeLanguage` + `localStorage('language')` です。

```tsx
<PageHeader
  title={t('ADMIN.USER_MANAGEMENT.TITLE')}
  showActions={false}
  actions={<Button onClick={openCreate}>{t('COMMON.CREATE')}</Button>}
/>
```

| prop | 型 | 既定値 | 説明 |
|---|---|---|---|
| `title` | `string` | - | |
| `titleKey` | `string` | - | 指定すると翻訳して title の代わりに出す |
| `showBackButton` | `boolean` | `true` | `lg` 未満で出る戻るボタン |
| `showSidebarToggle` | `boolean` | `true` | `md` 未満で出るサイドバー開閉 |
| `showBackButtonInMobile` | `boolean` | `false` | `onBackClick` を呼ぶ戻るボタン |
| `showActions` / `showShareButton` / `showLikeButton` | `boolean` | `true` | |
| `settingsIcon` | `'tune' \| 'more_vert' \| 'edit'` | `'tune'` | `more_vert` は名前変更・ビューア・共有・評価のメニュー |
| `showSettingsMobileOnly` | `boolean` | `false` | |
| `showTitleEdit` | `boolean` | `false` | タイトル横の編集ボタン |
| `showLanguageToggle` / `showLanguageToggleInMobile` | `boolean` | `true` / `false` | 両方 true のときだけ言語切替を出す（移植元と同じ） |
| `tabs` / `activeTabId` | | - | 下にタブを出す |
| `sticky` | `boolean` | `true` | |
| `actions` | `ReactNode` | - | 右側の末尾（移植元の `[pageHeaderActions]` スロット） |
| `onBackClick` / `onShareClick` / `onLikeClick` / `onSettingsClick` / `onRenameClick` / `onTabChange` | | - | |

