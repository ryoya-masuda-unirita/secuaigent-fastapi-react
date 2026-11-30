# MarkdownView（Markdown・チャート・mermaid の描画）

移植元: `<markdown mermaid appChartBlocks [data] [disableSanitizer]="true">`（ngx-markdown）+ `shared/directives/chart-block.directive.ts` → `markdown-view.tsx`。使い方は `src/components/features/chat/README.md`。

```tsx
<MarkdownView data={message.answer} className="chat-message-bubble" />
```

| props | 型 | 既定値 | 説明 |
|---|---|---|---|
| `data` | `string \| null \| undefined` | （必須） | Markdown 本文。ストリーミング中に逐次更新してよい |
| `className` | `string` | | 移植元と同じく `chat-message-bubble`（チャット）・`chat-message-bubble viewer-markdown`（ビューワー）を渡す |
| `mermaid` | `boolean` | `true` | ` ```mermaid ` を図に描画する |
| `chartBlocks` | `boolean` | `true` | ` ```chart:line｜bar｜pie ` を ECharts のグラフに描画する |
