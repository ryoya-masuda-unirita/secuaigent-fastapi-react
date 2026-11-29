-- 初回起動時（データが空のとき）だけ実行される
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pgroonga;
CREATE EXTENSION IF NOT EXISTS age;
-- アダプタのベクトルのテーブルは vector、ワークフローの保存（#644）は waha に置く（#645）。
-- 拡張（vector 型・PGroonga の演算子）は public に残すので、search_path は変えない
CREATE SCHEMA IF NOT EXISTS vector;
CREATE SCHEMA IF NOT EXISTS waha;
ALTER DATABASE secuaigent_onprem SET session_preload_libraries = 'age';
ALTER DATABASE secuaigent_onprem SET search_path = ag_catalog, "$user", public;
LOAD 'age';
SET search_path = ag_catalog, "$user", public;
SELECT create_graph('embedding_graph')
WHERE NOT EXISTS (
  SELECT 1
  FROM ag_catalog.ag_graph
  WHERE name = 'embedding_graph'
);
