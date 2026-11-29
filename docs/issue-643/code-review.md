# code-review 結果

`/code-review high 649`（PR #649）の結果。重大度は、レビューの important を 🟡、nit を 🔵 に当てた。🔴 致命的はなかった。

## 指摘一覧

| # | 重大度 | ファイル | 指摘内容 | 対応 |
|---|---|---|---|---|
| 1 | 🟡 注意 | `waha-emulator/waha_emulator/studio/catalog.py` | 生成AI の候補の Anthropic・GoogleAIStudio は、保存の検証は通るが実行で必ず失敗する | 対応済み |
| 2 | 🟡 注意 | `waha-emulator/ui/src/components/PropertyPanel.tsx` | 候補にない VENDOR（ID 書き・VertexAI など）のノードで、URL・API_KEY・MODEL_NAME をどこからも直せない | 対応済み |
| 3 | 🟡 注意 | `waha-emulator/ui/src/components/ConnectionEditor.tsx` | ノードを替えても API キー欄の状態（入れ方・打ちかけの名前）が前のノードのまま残る | 対応済み |
| 4 | 🔵 提案 | `waha-emulator/ui/src/editor/model.ts` | 線の途中に終了を差し込むと、後ろのノードが知らせなしに切り離される | 対応済み |
| 5 | 🔵 提案 | `waha-emulator/ui/src/components/TopBar.tsx` | 幅 1024px 未満でサービス ID の欄が消える | 対応済み |
| 6 | 🔵 提案 | `waha-emulator/ui/src/editor/useEditor.ts` | 同じ線を引き直しただけで「置き換えました」と出る | 対応済み |
| 7 | 🔵 提案 | `waha-emulator/ui/src/editor/model.ts` | `NODE_IO` の inputs が使われなくなった（CLAUDE.md の不要コードの削除） | 対応済み |
| 8 | 🔵 提案 | `waha-emulator/ui/src/components/FloatingMenu.tsx` | 画面の下端で開いたメニューが画面の外にはみ出す | 対応済み |
| 9 | 🔵 提案 | `waha-emulator/waha_emulator/studio/catalog.py` | 認証のない候補の API が `*_TOKEN`・`*_SECRET` などの環境変数の名前を返す | 一部対応 |

## 詳細

### 1. 実行できない VENDOR を候補に出している（🟡 注意）→ 対応済み

生成AIアダプターが実行できるのは `RUNNABLE_PROVIDERS`（OpenAI・AzureOpenAI・SecuAiGent・Echo・Bedrock）だけで、Anthropic・GoogleAIStudio は `validate_runnable_provider` で「未対応」になる。候補を OpenAI・AzureOpenAI・Bedrock・Echo にし、Anthropic・GoogleAIStudio の定義は消した。`test_property_catalog_lists_vendors` で「候補は `RUNNABLE_PROVIDERS` に含まれる」ことを確かめる。Issue #632 の本文は 6 つを挙げているが、選んでも動かないものを出さない方を取った（PR・01_要件定義.md に記載）。

### 2. 候補にない VENDOR で接続を直せない（🟡 注意）→ 対応済み

- 候補の API が各 VENDOR に `id`（生成AI は `CoreProviderId` の vendor_id、埋め込み・ベクトル DB は ID の表）を返すようにし、画面は名前（大文字小文字を問わない）か ID で候補に当てる（`findVendor`）。`VENDOR: "97"` のノードも Bedrock の欄で編集できる
- 詳細設定から外す名前（`vendorOwnedNames`）は、VENDOR が候補に当たった群だけにした。VertexAI など候補にない VENDOR では、URL・API_KEY・MODEL_NAME・VENDOR が詳細設定に出て直せる
- テスト: `model.test.ts`（`findVendor`・`vendorOwnedNames`）、`PropertyPanel.test.tsx`（候補にない VENDOR・ID 書きの VENDOR）

### 3. ノードを替えても API キー欄の状態が残る（🟡 注意）→ 対応済み

`App.tsx` で `<PropertyPanel key={選んだノードの ID}>` にし、ノードを替えるとパネルを作り直すようにした。詳細設定の秘密の欄も同じパネルの中なので、まとめて作り直される。

### 4. 線の途中に終了を差し込むと切り離される（🔵 提案）→ 対応済み

線の ＋、または線のある出口から開いた「足すノード」のメニューには、終了を出さないようにした（`Canvas.tsx` の `addableTypes`）。`insertOnEdge` の終了の分岐は、呼ばれても線を壊さない守りとして残した。

### 5. 狭い幅でサービス ID が消える（🔵 提案）→ 対応済み

サービス ID の欄はいつも出し、狭い幅（1280px 未満）では「サービス ID」の見出しだけを隠すようにした。

### 6. 同じ線の引き直しで「置き換えました」と出る（🔵 提案）→ 対応済み

`planConnection` の `replaced` から、新しい線と同じ ID の線を外した。テスト「同じ線を引き直しただけなら、置き換えたことにしない」を足した。

### 7. 使われなくなった `NODE_IO.inputs`（🔵 提案）→ 対応済み

`NODE_IO` を、パネルの「出力」に出す `NODE_OUTPUTS` にし、inputs を消した。

### 8. メニューが画面の下にはみ出す（🔵 提案）→ 対応済み

`FloatingMenu` で描いたあとの高さを測り、`top` を `画面の高さ - メニューの高さ - 余白` 以下に抑えた。

### 9. 環境変数の名前を返す範囲（🔵 提案）→ 一部対応

名前の末尾を `_API_KEY`・`_PASSWORD`・`_ENDPOINT`・`_DEPLOYMENT` に絞り、`_TOKEN`・`_SECRET` を外した（`AWS_SESSION_TOKEN` などは出ない。テストで確認）。`_PASSWORD` は、検索ノードの `VDB_PASSWORD` に `${SECUAIGENT_ONPREM_DB_PASSWORD}` を選ぶために残した。

「`${任意の環境変数}` を書いて外部の URL へ送れる」点は、この PR より前から（#520 の設定ファイル・管理用 API で）値に `${環境変数}` を書ける作りであり、候補の一覧とは関係なく起こる。管理用 API は検証用の道具として 127.0.0.1 だけに公開している（`onprem/docker-compose.yml`）ため、この PR の範囲では変えない。
