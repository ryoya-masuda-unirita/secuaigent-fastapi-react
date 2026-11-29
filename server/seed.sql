\set ON_ERROR_STOP on

-- 開発用シードデータ
-- 実行: docker exec -i secuaigent-postgres psql -U root -d postgres < server/seed.sql

-- テストテナント
INSERT INTO tenants (id, name, owner)
VALUES ('test-tenant', 'テスト用テナント', 'admin')
ON CONFLICT (id) DO NOTHING;

-- 管理者ユーザー (id 固定: 他テーブルから参照しやすくするため)
-- login_id: admin / password: admin@1234 (bcrypt ハッシュ)
INSERT INTO users (id, login_id, tenant_id, name, role, is_required_password_reset)
VALUES (
    '00000000-0000-4000-8000-000000000001',
    'admin',
    'test-tenant',
    '管理者',
    'ADMIN',
    false
)
ON CONFLICT (login_id, tenant_id) DO NOTHING;

-- 管理者ユーザーのパスワード履歴
-- password: admin@1234 (bcrypt ハッシュ)
INSERT INTO password_histories (tenant_id, user_id, password)
SELECT
    'test-tenant',
    '00000000-0000-4000-8000-000000000001',
    '$2b$12$1zvIbDJRtU4CWncRzqLUouA1sSru4pSUPE41qvAODkSPK1qbpcgW.'
WHERE NOT EXISTS (
    SELECT 1 FROM password_histories
    WHERE user_id = '00000000-0000-4000-8000-000000000001'
);

-- 一般ユーザー1 (id 固定: グループ機能の動作確認用)
-- login_id: user01 / password: user01@1234 (bcrypt ハッシュ)
INSERT INTO users (id, login_id, tenant_id, name, role, is_required_password_reset)
VALUES (
    '00000000-0000-4000-8000-000000000002',
    'user01',
    'test-tenant',
    'ユーザー1',
    'USER',
    false
)
ON CONFLICT (login_id, tenant_id) DO NOTHING;

INSERT INTO password_histories (tenant_id, user_id, password)
SELECT
    'test-tenant',
    '00000000-0000-4000-8000-000000000002',
    '$2b$12$ZwBI0QHA5gMqp9S.Zg4r6.bR0Teg1bqePuWTCdWWqZh5iP/m0SYTq'
WHERE NOT EXISTS (
    SELECT 1 FROM password_histories
    WHERE user_id = '00000000-0000-4000-8000-000000000002'
);

-- 一般ユーザー2 (id 固定: グループ機能の動作確認用)
-- login_id: user02 / password: user02@1234 (bcrypt ハッシュ)
INSERT INTO users (id, login_id, tenant_id, name, role, is_required_password_reset)
VALUES (
    '00000000-0000-4000-8000-000000000003',
    'user02',
    'test-tenant',
    'ユーザー2',
    'USER',
    false
)
ON CONFLICT (login_id, tenant_id) DO NOTHING;

INSERT INTO password_histories (tenant_id, user_id, password)
SELECT
    'test-tenant',
    '00000000-0000-4000-8000-000000000003',
    '$2b$12$Om9LRnmrQsLKz/FmBM2T/ejEE3GCo1pmXu9jAHTEqv85z7IcLP6Vi'
WHERE NOT EXISTS (
    SELECT 1 FROM password_histories
    WHERE user_id = '00000000-0000-4000-8000-000000000003'
);

-- 初回ログイン確認用ユーザー (Issue #163: E2Eテスト「初回PW遷移」用)
-- login_id: first-login-user / password: firstlogin@1234 (bcrypt ハッシュ)
INSERT INTO users (id, login_id, tenant_id, name, role, is_required_password_reset)
VALUES (
    '00000000-0000-4000-8000-000000000004',
    'first-login-user',
    'test-tenant',
    '初回ログインユーザー',
    'USER',
    true
)
ON CONFLICT (login_id, tenant_id) DO NOTHING;

INSERT INTO password_histories (tenant_id, user_id, password)
SELECT
    'test-tenant',
    '00000000-0000-4000-8000-000000000004',
    '$2b$12$XeQyTucT5JULKxd7wjh./et9ElfEncbVmE6wB2UxcBsdMyrI35O5K'
WHERE NOT EXISTS (
    SELECT 1 FROM password_histories
    WHERE user_id = '00000000-0000-4000-8000-000000000004'
);

-- パスワード期限切れ確認用ユーザー (Issue #163: E2Eテスト「期限切れPW遷移」用)
-- login_id: expired-password-user / password: expired@1234 (bcrypt ハッシュ)
-- password_histories.expired_at を過去日時にすることで有効期限切れ状態を再現する
INSERT INTO users (id, login_id, tenant_id, name, role, is_required_password_reset)
VALUES (
    '00000000-0000-4000-8000-000000000005',
    'expired-password-user',
    'test-tenant',
    'パスワード期限切れユーザー',
    'USER',
    false
)
ON CONFLICT (login_id, tenant_id) DO NOTHING;

INSERT INTO password_histories (tenant_id, user_id, password, expired_at)
SELECT
    'test-tenant',
    '00000000-0000-4000-8000-000000000005',
    '$2b$12$tLZYNeuzRaPKUPkzYYtBNuTzv/F7kBlZTtw9XfQ.GlZfEhCgvaAYq',
    now() - interval '1 day'
WHERE NOT EXISTS (
    SELECT 1 FROM password_histories
    WHERE user_id = '00000000-0000-4000-8000-000000000005'
);

-- パスワード再設定「新旧パスワード同一」確認用ユーザー (Issue #166: 05_パスワード再設定 項番21用)
-- login_id: password-reuse-user / password: ReuseTest1234! (bcrypt ハッシュ、test-tenantの最小長12文字以上)
-- 既存シードユーザーのパスワードは全て12文字未満(test-tenantのpw_policy_min_length=12)で
-- 「新パスワード=旧パスワード」を試すと最小長エラーが先に出てしまうため、専用ユーザーを用意する
INSERT INTO users (id, login_id, tenant_id, name, role, is_required_password_reset)
VALUES (
    '00000000-0000-4000-8000-000000000006',
    'password-reuse-user',
    'test-tenant',
    'パスワード再利用確認ユーザー',
    'USER',
    false
)
ON CONFLICT (login_id, tenant_id) DO NOTHING;

INSERT INTO password_histories (tenant_id, user_id, password)
SELECT
    'test-tenant',
    '00000000-0000-4000-8000-000000000006',
    '$2b$12$SRIM0lKcCwOOqwbHOYvVRe.Bn1Q1CkWVHZOAAbJh9vuY6Ah8dqh/q'
WHERE NOT EXISTS (
    SELECT 1 FROM password_histories
    WHERE user_id = '00000000-0000-4000-8000-000000000006'
);

-- ユーザー管理 ページ送り確認用ユーザー (Issue #166: 13_ユーザー管理 項番12用)
-- 一覧の1ページあたり件数(10件)を超える状態を作り、ページ送りを再現する
INSERT INTO users (id, login_id, tenant_id, name, role, is_required_password_reset)
VALUES
(
    '00000000-0000-4000-8000-000000000011',
    'page-user01',
    'test-tenant',
    'ページ送り確認用ユーザー01',
    'USER',
    false
),
(
    '00000000-0000-4000-8000-000000000012',
    'page-user02',
    'test-tenant',
    'ページ送り確認用ユーザー02',
    'USER',
    false
),
(
    '00000000-0000-4000-8000-000000000013',
    'page-user03',
    'test-tenant',
    'ページ送り確認用ユーザー03',
    'USER',
    false
),
(
    '00000000-0000-4000-8000-000000000014',
    'page-user04',
    'test-tenant',
    'ページ送り確認用ユーザー04',
    'USER',
    false
),
(
    '00000000-0000-4000-8000-000000000015',
    'page-user05',
    'test-tenant',
    'ページ送り確認用ユーザー05',
    'USER',
    false
)
ON CONFLICT (login_id, tenant_id) DO NOTHING;

-- アシスタント (id 固定: 動作確認用)
-- 以降のroomsがdefault_assistant_idで参照するため、rooms系のINSERTより前に置く必要がある
INSERT INTO assistants (id, tenant_id, type, name, description, include_history)
VALUES (
    '10000000000040008000000000000001',
    'test-tenant',
    'SAAS_CHAT',
    '汎用アシスタント',
    '一般的な質問に回答するアシスタント',
    true
)
ON CONFLICT (id) DO NOTHING;

-- チャット検索 ページ送り確認用ルーム (Issue #166: 08_チャット検索 項番8/14用)
-- user01(test-tenant)が20件超のルームを持つ状態を作り、検索結果のページ送りを再現する
INSERT INTO rooms (id, tenant_id, name, default_assistant_id, user_id, rating)
VALUES
(
    '61000000000040008000000000000001',
    'test-tenant',
    '検索確認用ルーム01',
    '10000000000040008000000000000001',
    '00000000-0000-4000-8000-000000000002',
    NULL
),
(
    '61000000000040008000000000000002',
    'test-tenant',
    '検索確認用ルーム02',
    '10000000000040008000000000000001',
    '00000000-0000-4000-8000-000000000002',
    NULL
),
(
    '61000000000040008000000000000003',
    'test-tenant',
    '検索確認用ルーム03',
    '10000000000040008000000000000001',
    '00000000-0000-4000-8000-000000000002',
    NULL
),
(
    '61000000000040008000000000000004',
    'test-tenant',
    '検索確認用ルーム04',
    '10000000000040008000000000000001',
    '00000000-0000-4000-8000-000000000002',
    NULL
),
(
    '61000000000040008000000000000005',
    'test-tenant',
    '検索確認用ルーム05',
    '10000000000040008000000000000001',
    '00000000-0000-4000-8000-000000000002',
    NULL
),
(
    '61000000000040008000000000000006',
    'test-tenant',
    '検索確認用ルーム06',
    '10000000000040008000000000000001',
    '00000000-0000-4000-8000-000000000002',
    NULL
),
(
    '61000000000040008000000000000007',
    'test-tenant',
    '検索確認用ルーム07',
    '10000000000040008000000000000001',
    '00000000-0000-4000-8000-000000000002',
    NULL
),
(
    '61000000000040008000000000000008',
    'test-tenant',
    '検索確認用ルーム08',
    '10000000000040008000000000000001',
    '00000000-0000-4000-8000-000000000002',
    NULL
),
(
    '61000000000040008000000000000009',
    'test-tenant',
    '検索確認用ルーム09',
    '10000000000040008000000000000001',
    '00000000-0000-4000-8000-000000000002',
    NULL
),
(
    '61000000000040008000000000000010',
    'test-tenant',
    '検索確認用ルーム10',
    '10000000000040008000000000000001',
    '00000000-0000-4000-8000-000000000002',
    NULL
),
(
    '61000000000040008000000000000011',
    'test-tenant',
    '検索確認用ルーム11',
    '10000000000040008000000000000001',
    '00000000-0000-4000-8000-000000000002',
    NULL
),
(
    '61000000000040008000000000000012',
    'test-tenant',
    '検索確認用ルーム12',
    '10000000000040008000000000000001',
    '00000000-0000-4000-8000-000000000002',
    NULL
),
(
    '61000000000040008000000000000013',
    'test-tenant',
    '検索確認用ルーム13',
    '10000000000040008000000000000001',
    '00000000-0000-4000-8000-000000000002',
    NULL
),
(
    '61000000000040008000000000000014',
    'test-tenant',
    '検索確認用ルーム14',
    '10000000000040008000000000000001',
    '00000000-0000-4000-8000-000000000002',
    NULL
),
(
    '61000000000040008000000000000015',
    'test-tenant',
    '検索確認用ルーム15',
    '10000000000040008000000000000001',
    '00000000-0000-4000-8000-000000000002',
    NULL
),
(
    '61000000000040008000000000000016',
    'test-tenant',
    '検索確認用ルーム16',
    '10000000000040008000000000000001',
    '00000000-0000-4000-8000-000000000002',
    NULL
),
(
    '61000000000040008000000000000017',
    'test-tenant',
    '検索確認用ルーム17',
    '10000000000040008000000000000001',
    '00000000-0000-4000-8000-000000000002',
    NULL
),
(
    '61000000000040008000000000000018',
    'test-tenant',
    '検索確認用ルーム18',
    '10000000000040008000000000000001',
    '00000000-0000-4000-8000-000000000002',
    NULL
),
(
    '61000000000040008000000000000019',
    'test-tenant',
    '検索確認用ルーム19',
    '10000000000040008000000000000001',
    '00000000-0000-4000-8000-000000000002',
    NULL
),
(
    '61000000000040008000000000000020',
    'test-tenant',
    '検索確認用ルーム20',
    '10000000000040008000000000000001',
    '00000000-0000-4000-8000-000000000002',
    NULL
),
(
    '61000000000040008000000000000021',
    'test-tenant',
    '検索確認用ルーム21',
    '10000000000040008000000000000001',
    '00000000-0000-4000-8000-000000000002',
    NULL
),
(
    '61000000000040008000000000000022',
    'test-tenant',
    '検索確認用ルーム22',
    '10000000000040008000000000000001',
    '00000000-0000-4000-8000-000000000002',
    NULL
),
(
    '61000000000040008000000000000023',
    'test-tenant',
    '検索確認用ルーム23',
    '10000000000040008000000000000001',
    '00000000-0000-4000-8000-000000000002',
    NULL
),
(
    '61000000000040008000000000000024',
    'test-tenant',
    '検索確認用ルーム24',
    '10000000000040008000000000000001',
    '00000000-0000-4000-8000-000000000002',
    NULL
),
(
    '61000000000040008000000000000025',
    'test-tenant',
    '検索確認用ルーム25',
    '10000000000040008000000000000001',
    '00000000-0000-4000-8000-000000000002',
    NULL
)
ON CONFLICT (id) DO NOTHING;

-- チャットルーム個別操作確認用ルーム (Issue #166: 10_チャットルーム用)
-- 名前変更・ピン留め・削除等で状態を破壊的に変更するテストのため、検索確認用ルームとは別に用意する
INSERT INTO rooms (id, tenant_id, name, default_assistant_id, user_id, rating)
VALUES
(
    '62000000000040008000000000000001',
    'test-tenant',
    'チャットルーム操作確認用ルーム1',
    '10000000000040008000000000000001',
    '00000000-0000-4000-8000-000000000002',
    NULL
),
(
    '62000000000040008000000000000002',
    'test-tenant',
    'チャットルーム操作確認用ルーム2',
    '10000000000040008000000000000001',
    '00000000-0000-4000-8000-000000000002',
    NULL
),
(
    '62000000000040008000000000000003',
    'test-tenant',
    'チャットルーム操作確認用ルーム3',
    '10000000000040008000000000000001',
    '00000000-0000-4000-8000-000000000002',
    NULL
)
ON CONFLICT (id) DO NOTHING;

-- チャットルーム操作確認用ルーム1の過去メッセージ (項番1: ルーム遷移時の過去メッセージ表示確認用)
INSERT INTO messages (id, tenant_id, room_id, assistant_id)
VALUES (
    '72000000000040008000000000000001',
    'test-tenant',
    '62000000000040008000000000000001',
    '10000000000040008000000000000001'
)
ON CONFLICT (id) DO NOTHING;

INSERT INTO message_contents (
    id,
    tenant_id,
    message_id,
    status,
    question,
    answer
)
VALUES (
    '92000000000040008000000000000001',
    'test-tenant',
    '72000000000040008000000000000001',
    'OK',
    'チャットルーム操作確認用の質問メッセージ',
    'チャットルーム操作確認用の回答メッセージ'
)
ON CONFLICT (id) DO NOTHING;

-- 動作確認用グループ (id 固定: アシスタント機能の動作確認用)
INSERT INTO groups (id, tenant_id, name)
VALUES (
    '20000000000040008000000000000001',
    'test-tenant',
    '動作確認用グループ'
)
ON CONFLICT (id) DO NOTHING;

-- user01を動作確認用グループに追加
INSERT INTO groups_users (group_id, tenant_id, user_id, is_admin)
VALUES (
    '20000000000040008000000000000001',
    'test-tenant',
    '00000000-0000-4000-8000-000000000002',
    false
)
ON CONFLICT (group_id, user_id, tenant_id) DO NOTHING;

-- 動作確認用グループにアシスタントを紐付け
INSERT INTO groups_assistants (group_id, assistant_id, tenant_id)
VALUES (
    '20000000000040008000000000000001',
    '10000000000040008000000000000001',
    'test-tenant'
)
ON CONFLICT (group_id, assistant_id, tenant_id) DO NOTHING;

-- 動作確認用テナントエンドポイント (id 固定)
INSERT INTO tenant_endpoints (id, tenant_id, type, endpoint_name, endpoint, api_key)
VALUES (
    '30000000000040008000000000000001',
    'test-tenant',
    'AZURE_OPENAI_CHAT',
    'Azure OpenAI (動作確認用)',
    'https://example.openai.azure.com',
    'dummy-api-key-for-seed'
)
ON CONFLICT (id) DO NOTHING;

-- 動作確認用アシスタントとエンドポイントの紐付け
INSERT INTO assistants_endpoints (assistant_id, endpoint_id, tenant_id, model)
VALUES (
    '10000000000040008000000000000001',
    '30000000000040008000000000000001',
    'test-tenant',
    'gpt-4o'
)
ON CONFLICT (assistant_id, endpoint_id) DO NOTHING;

-- プロンプトテンプレート (id 固定: 動作確認用グループに紐付け済み)
INSERT INTO prompt_templates (id, tenant_id, name, description, system_prompt)
VALUES (
    '40000000000040008000000000000001',
    'test-tenant',
    '丁寧な回答テンプレート',
    '丁寧な口調で回答するテンプレート',
    'あなたは丁寧な口調で回答するアシスタントです。'
)
ON CONFLICT (id) DO NOTHING;

-- 動作確認用グループにプロンプトテンプレートを紐付け
INSERT INTO groups_prompt_templates (group_id, prompt_template_id, tenant_id)
VALUES (
    '20000000000040008000000000000001',
    '40000000000040008000000000000001',
    'test-tenant'
)
ON CONFLICT (group_id, prompt_template_id, tenant_id) DO NOTHING;

-- プロンプトテンプレート (id 固定: グループ未紐付け、除外フィルタの動作確認用)
INSERT INTO prompt_templates (id, tenant_id, name, description, system_prompt)
VALUES (
    '40000000000040008000000000000002',
    'test-tenant',
    '未紐付けテンプレート',
    'どのグループにも紐付いていないテンプレート',
    'あなたは簡潔に回答するアシスタントです。'
)
ON CONFLICT (id) DO NOTHING;

-- プロンプトテンプレート ページ送り確認用 (Issue #166: 19_テンプレート 項番14/15用)
-- 一覧の1ページあたり件数(10件)を超える状態を作り、ページ送りを再現する
INSERT INTO prompt_templates (id, tenant_id, name, description, system_prompt)
VALUES
(
    '40000000000040008000000000000011',
    'test-tenant',
    'ページ送り確認用テンプレート01',
    NULL,
    'ページ送り確認用のシステムプロンプト01'
),
(
    '40000000000040008000000000000012',
    'test-tenant',
    'ページ送り確認用テンプレート02',
    NULL,
    'ページ送り確認用のシステムプロンプト02'
),
(
    '40000000000040008000000000000013',
    'test-tenant',
    'ページ送り確認用テンプレート03',
    NULL,
    'ページ送り確認用のシステムプロンプト03'
),
(
    '40000000000040008000000000000014',
    'test-tenant',
    'ページ送り確認用テンプレート04',
    NULL,
    'ページ送り確認用のシステムプロンプト04'
),
(
    '40000000000040008000000000000015',
    'test-tenant',
    'ページ送り確認用テンプレート05',
    NULL,
    'ページ送り確認用のシステムプロンプト05'
),
(
    '40000000000040008000000000000016',
    'test-tenant',
    'ページ送り確認用テンプレート06',
    NULL,
    'ページ送り確認用のシステムプロンプト06'
),
(
    '40000000000040008000000000000017',
    'test-tenant',
    'ページ送り確認用テンプレート07',
    NULL,
    'ページ送り確認用のシステムプロンプト07'
),
(
    '40000000000040008000000000000018',
    'test-tenant',
    'ページ送り確認用テンプレート08',
    NULL,
    'ページ送り確認用のシステムプロンプト08'
),
(
    '40000000000040008000000000000019',
    'test-tenant',
    'ページ送り確認用テンプレート09',
    NULL,
    'ページ送り確認用のシステムプロンプト09'
)
ON CONFLICT (id) DO NOTHING;

-- アシスタントカテゴリ (id 固定: 動作確認用)
INSERT INTO assistant_categories (id, tenant_id, name, description, updated_user_id)
VALUES (
    '50000000000040008000000000000001',
    'test-tenant',
    '業務効率化',
    '業務効率化を目的としたアシスタントのカテゴリ',
    '00000000-0000-4000-8000-000000000001'
)
ON CONFLICT (id) DO NOTHING;

-- 動作確認用アシスタントとカテゴリの紐付け
INSERT INTO assistant_category_mappings (assistant_id, category_id, tenant_id)
VALUES (
    '10000000000040008000000000000001',
    '50000000000040008000000000000001',
    'test-tenant'
)
ON CONFLICT (assistant_id, category_id) DO NOTHING;

-- AIモデル (id自動採番: 動作確認用アシスタント作成・編集画面のモデル選択肢)
INSERT INTO ai_models (endpoint_type, name, max_tokens, active, token_weight)
SELECT 'AZURE_OPENAI_CHAT', 'gpt-4o', 128000, true, 1.0
WHERE NOT EXISTS (SELECT 1 FROM ai_models WHERE name = 'gpt-4o');

INSERT INTO ai_models (endpoint_type, name, max_tokens, active, token_weight)
SELECT 'CLAUDE_CHAT', 'claude-3-5-sonnet', 200000, true, 1.0
WHERE NOT EXISTS (SELECT 1 FROM ai_models WHERE name = 'claude-3-5-sonnet');

INSERT INTO ai_models (endpoint_type, name, max_tokens, active, token_weight)
SELECT 'BEDROCK_CHAT', 'anthropic.claude-haiku-4-5', 64000, true, 1.0
WHERE NOT EXISTS (SELECT 1 FROM ai_models WHERE name = 'anthropic.claude-haiku-4-5');

-- クラウドの RAG・埋め込み API で使う Bedrock の埋め込みモデル（Titan G1、1536 次元）。bedrock-ext
INSERT INTO ai_models (endpoint_type, name, max_tokens, active, token_weight)
SELECT 'BEDROCK_EMBEDDING', 'amazon.titan-embed-text-v1', 8192, true, 1.0
WHERE NOT EXISTS (SELECT 1 FROM ai_models WHERE name = 'amazon.titan-embed-text-v1');

-- 動作確認用Bedrockエンドポイント (id固定)
-- 実機確認する場合は api_key を実際のBedrock API keyに、endpointを実際のリージョンの
-- Bedrock Mantleエンドポイントに書き換えること
INSERT INTO tenant_endpoints (id, tenant_id, type, endpoint_name, endpoint, api_key)
VALUES (
    '30000000000040008000000000000003',
    'test-tenant',
    'BEDROCK_CHAT',
    'AWS Bedrock (動作確認用)',
    'https://bedrock-mantle.ap-northeast-1.api.aws/anthropic',
    'dummy-bedrock-api-key-for-seed'
)
ON CONFLICT (id) DO NOTHING;

-- フィードバックユーザー一覧API 動作確認用ルーム
INSERT INTO rooms (id, tenant_id, name, default_assistant_id, user_id, rating)
VALUES
(
    '60000000000040008000000000000001',
    'test-tenant',
    'フィードバック確認用ルーム1',
    '10000000000040008000000000000001',
    '00000000-0000-4000-8000-000000000002',
    'EXCELLENT'
),
(
    '60000000000040008000000000000002',
    'test-tenant',
    'フィードバック確認用ルーム2',
    '10000000000040008000000000000001',
    '00000000-0000-4000-8000-000000000002',
    'GOOD'
)
ON CONFLICT (id) DO NOTHING;

-- フィードバックユーザー一覧API 動作確認用メッセージ
INSERT INTO messages (id, tenant_id, room_id, assistant_id)
VALUES (
    '70000000000040008000000000000001',
    'test-tenant',
    '60000000000040008000000000000001',
    '10000000000040008000000000000001'
)
ON CONFLICT (id) DO NOTHING;

-- フィードバックユーザー一覧API 動作確認用メッセージフィードバック
INSERT INTO message_feedbacks (id, tenant_id, user_id, message_id, rating, index_id)
VALUES (
    '80000000000040008000000000000001',
    'test-tenant',
    '00000000-0000-4000-8000-000000000002',
    '70000000000040008000000000000001',
    'GOOD',
    NULL
)
ON CONFLICT (message_id) DO NOTHING;

-- フィードバックメッセージ取得API 動作確認用アシスタント（LOCAL_SERVER連携確認用）
INSERT INTO assistants (id, tenant_id, type, name, description, include_history)
VALUES (
    '10000000000040008000000000000002',
    'test-tenant',
    'SECURE',
    'ローカル連携アシスタント',
    'message.content欠損時のassistantIdToServerMap確認用',
    false
)
ON CONFLICT (id) DO NOTHING;

-- フィードバックメッセージ取得API 動作確認用LOCAL_SERVERエンドポイント
INSERT INTO tenant_endpoints (id, tenant_id, type, endpoint_name, endpoint, api_key)
VALUES (
    '30000000000040008000000000000002',
    'test-tenant',
    'LOCAL_SERVER',
    'Local Server (feedbackMessage確認用)',
    'http://local-server.example',
    'local-server-key'
)
ON CONFLICT (id) DO NOTHING;

-- ローカル連携アシスタントとLOCAL_SERVERエンドポイントの紐付け
INSERT INTO assistants_endpoints (assistant_id, endpoint_id, tenant_id, model)
VALUES (
    '10000000000040008000000000000002',
    '30000000000040008000000000000002',
    'test-tenant',
    'local-server-model'
)
ON CONFLICT (assistant_id, endpoint_id) DO NOTHING;

-- フィードバックメッセージ取得API 動作確認用ルーム
INSERT INTO rooms (id, tenant_id, name, default_assistant_id, user_id, rating)
VALUES (
    '60000000000040008000000000000003',
    'test-tenant',
    'フィードバックメッセージ確認用ルーム',
    '10000000000040008000000000000001',
    '00000000-0000-4000-8000-000000000002',
    'VERY_GOOD'
)
ON CONFLICT (id) DO NOTHING;

-- フィードバックメッセージ取得API 動作確認用メッセージ
INSERT INTO messages (id, tenant_id, room_id, assistant_id)
VALUES
(
    '70000000000040008000000000000002',
    'test-tenant',
    '60000000000040008000000000000003',
    '10000000000040008000000000000001'
),
(
    '70000000000040008000000000000003',
    'test-tenant',
    '60000000000040008000000000000003',
    '10000000000040008000000000000002'
)
ON CONFLICT (id) DO NOTHING;

-- フィードバックメッセージ取得API 動作確認用メッセージ本文
INSERT INTO message_contents (
    id,
    tenant_id,
    message_id,
    status,
    question,
    answer
)
VALUES (
    '90000000000040008000000000000001',
    'test-tenant',
    '70000000000040008000000000000002',
    'OK',
    'Responded question',
    'Responded answer'
)
ON CONFLICT (id) DO NOTHING;

-- フィードバックメッセージ取得API 動作確認用メッセージフィードバック
INSERT INTO message_feedbacks (id, tenant_id, user_id, message_id, rating, index_id)
VALUES
(
    '80000000000040008000000000000002',
    'test-tenant',
    '00000000-0000-4000-8000-000000000002',
    '70000000000040008000000000000002',
    'GOOD',
    'folder-responded'
),
(
    '80000000000040008000000000000003',
    'test-tenant',
    '00000000-0000-4000-8000-000000000002',
    '70000000000040008000000000000003',
    'BAD',
    NULL
)
ON CONFLICT (message_id) DO NOTHING;

-- クレジット利用状況ダッシュボードAPI 動作確認用プラン
INSERT INTO plans (id, name, max_users, max_credits_per_month)
VALUES ('plan-standard', 'Standard', 50, 100000)
ON CONFLICT (id) DO NOTHING;

-- クレジット利用状況ダッシュボードAPI 動作確認用サブスクリプション
-- 契約開始日は当月1日固定（動作確認時点で常に有効な請求期間になるようにするため）
INSERT INTO subscriptions (id, tenant_id, plan_id, status, start_date)
VALUES (
    'subscription-test-tenant',
    'test-tenant',
    'plan-standard',
    'ACTIVE',
    date_trunc('month', CURRENT_DATE)
)
ON CONFLICT (id) DO NOTHING;
-- ============================================================
-- 実データに近い規模のダミーデータ (issue-152)
-- dev/staging RDS（Spring Boot版）の件数・構成パターンを参考に
-- （実データそのものはコピーせず）新規に作成する。
-- 追加テナントのユーザーは全員 password: admin@1234 でログインできる
-- （'admin'ユーザーと同じbcryptハッシュを使い回すため）。
-- ============================================================

-- 追加テナント
INSERT INTO tenants (id, name, owner)
VALUES
    ('tenant-demo-a', 'デモ株式会社A', 'demo-a-admin'),
    ('tenant-demo-b', 'デモ株式会社B', 'demo-b-admin')
ON CONFLICT (id) DO NOTHING;

-- 各追加テナントに15名のユーザーを生成 (1人目をADMIN、残りをUSERにする)
INSERT INTO users (login_id, tenant_id, name, role, is_required_password_reset)
SELECT
    t.tenant_id || '-user' || lpad(s::text, 2, '0'),
    t.tenant_id,
    'デモユーザー' || lpad(s::text, 2, '0'),
    (CASE WHEN s = 1 THEN 'ADMIN' ELSE 'USER' END)::userrole,
    false
FROM (VALUES ('tenant-demo-a'), ('tenant-demo-b')) AS t(tenant_id)
CROSS JOIN generate_series(1, 15) AS s
ON CONFLICT (login_id, tenant_id) DO NOTHING;

-- 生成した全ユーザーのパスワード履歴 (password: admin@1234 の bcrypt ハッシュを使い回す)
INSERT INTO password_histories (tenant_id, user_id, password)
SELECT u.tenant_id, u.id, '$2b$12$1zvIbDJRtU4CWncRzqLUouA1sSru4pSUPE41qvAODkSPK1qbpcgW.'
FROM users u
WHERE u.tenant_id IN ('tenant-demo-a', 'tenant-demo-b')
  AND NOT EXISTS (SELECT 1 FROM password_histories ph WHERE ph.user_id = u.id);

-- 各テナントに4グループ
INSERT INTO groups (id, tenant_id, name)
SELECT
    md5(t.tenant_id || '-group-' || s::text),
    t.tenant_id,
    t.tenant_id || ' グループ' || s::text
FROM (VALUES ('tenant-demo-a'), ('tenant-demo-b')) AS t(tenant_id)
CROSS JOIN generate_series(1, 4) AS s
ON CONFLICT (id) DO NOTHING;

-- ユーザーをグループに割り当てる (ユーザー番号を4で割った余りで主グループを決定)
INSERT INTO groups_users (group_id, tenant_id, user_id, is_admin)
SELECT
    md5(u.tenant_id || '-group-' || ((row_number() OVER (PARTITION BY u.tenant_id ORDER BY u.login_id) - 1) % 4 + 1)::text),
    u.tenant_id,
    u.id,
    false
FROM users u
WHERE u.tenant_id IN ('tenant-demo-a', 'tenant-demo-b')
ON CONFLICT (group_id, user_id, tenant_id) DO NOTHING;

-- 各テナントに3カテゴリ
INSERT INTO assistant_categories (id, tenant_id, name, description, updated_user_id)
SELECT
    md5(t.tenant_id || '-category-' || s::text),
    t.tenant_id,
    (ARRAY['業務効率化', '情報検索', 'コミュニケーション支援'])[s],
    (ARRAY['業務効率化を目的としたアシスタントのカテゴリ', '情報検索を目的としたアシスタントのカテゴリ', 'コミュニケーション支援を目的としたアシスタントのカテゴリ'])[s],
    (SELECT u.id FROM users u WHERE u.tenant_id = t.tenant_id AND u.login_id = t.tenant_id || '-user01')
FROM (VALUES ('tenant-demo-a'), ('tenant-demo-b')) AS t(tenant_id)
CROSS JOIN generate_series(1, 3) AS s
ON CONFLICT (id) DO NOTHING;

-- 各テナントに6アシスタント (種別を交互に変える)
INSERT INTO assistants (id, tenant_id, type, name, description, include_history)
SELECT
    md5(t.tenant_id || '-assistant-' || s::text),
    t.tenant_id,
    (CASE (s % 3) WHEN 1 THEN 'SAAS_CHAT' WHEN 2 THEN 'SAAS_RAG' ELSE 'SECURE' END)::assistanttype,
    t.tenant_id || ' アシスタント' || s::text,
    'デモ用アシスタント' || s::text || 'の説明',
    true
FROM (VALUES ('tenant-demo-a'), ('tenant-demo-b')) AS t(tenant_id)
CROSS JOIN generate_series(1, 6) AS s
ON CONFLICT (id) DO NOTHING;

-- アシスタントをカテゴリに割り当てる (3で割った余りでカテゴリを決定)
INSERT INTO assistant_category_mappings (assistant_id, category_id, tenant_id)
SELECT
    md5(t.tenant_id || '-assistant-' || s::text),
    md5(t.tenant_id || '-category-' || ((s - 1) % 3 + 1)::text),
    t.tenant_id
FROM (VALUES ('tenant-demo-a'), ('tenant-demo-b')) AS t(tenant_id)
CROSS JOIN generate_series(1, 6) AS s
ON CONFLICT (assistant_id, category_id) DO NOTHING;

-- アシスタントをグループに割り当てる (6件を4グループへ順繰りに割り当てるため、
-- グループ1・2は2件ずつ、グループ3・4は1件ずつになる)
INSERT INTO groups_assistants (group_id, assistant_id, tenant_id)
SELECT
    md5(t.tenant_id || '-group-' || ((s - 1) % 4 + 1)::text),
    md5(t.tenant_id || '-assistant-' || s::text),
    t.tenant_id
FROM (VALUES ('tenant-demo-a'), ('tenant-demo-b')) AS t(tenant_id)
CROSS JOIN generate_series(1, 6) AS s
ON CONFLICT (group_id, assistant_id, tenant_id) DO NOTHING;

-- 各テナントに6プロンプトテンプレート (最後の1件はどのグループにも紐付けない)
INSERT INTO prompt_templates (id, tenant_id, name, description, system_prompt)
SELECT
    md5(t.tenant_id || '-prompt-' || s::text),
    t.tenant_id,
    t.tenant_id || ' テンプレート' || s::text,
    'デモ用プロンプトテンプレート' || s::text || 'の説明',
    'あなたはテンプレート' || s::text || 'の口調で回答するアシスタントです。'
FROM (VALUES ('tenant-demo-a'), ('tenant-demo-b')) AS t(tenant_id)
CROSS JOIN generate_series(1, 6) AS s
ON CONFLICT (id) DO NOTHING;

INSERT INTO groups_prompt_templates (group_id, prompt_template_id, tenant_id)
SELECT
    md5(t.tenant_id || '-group-' || ((s - 1) % 4 + 1)::text),
    md5(t.tenant_id || '-prompt-' || s::text),
    t.tenant_id
FROM (VALUES ('tenant-demo-a'), ('tenant-demo-b')) AS t(tenant_id)
CROSS JOIN generate_series(1, 5) AS s
ON CONFLICT (group_id, prompt_template_id, tenant_id) DO NOTHING;

-- 各テナントに1つAzure OpenAIエンドポイント (ダミー)
INSERT INTO tenant_endpoints (id, tenant_id, type, endpoint_name, endpoint, api_key)
SELECT
    md5(t.tenant_id || '-endpoint-azure'),
    t.tenant_id,
    'AZURE_OPENAI_CHAT',
    t.tenant_id || ' Azure OpenAI (デモ用)',
    'https://example.openai.azure.com',
    'dummy-api-key-for-seed-' || t.tenant_id
FROM (VALUES ('tenant-demo-a'), ('tenant-demo-b')) AS t(tenant_id)
ON CONFLICT (id) DO NOTHING;

-- 全アシスタントをこのエンドポイントに紐付ける
INSERT INTO assistants_endpoints (assistant_id, endpoint_id, tenant_id, model)
SELECT
    md5(t.tenant_id || '-assistant-' || s::text),
    md5(t.tenant_id || '-endpoint-azure'),
    t.tenant_id,
    'gpt-4o'
FROM (VALUES ('tenant-demo-a'), ('tenant-demo-b')) AS t(tenant_id)
CROSS JOIN generate_series(1, 6) AS s
ON CONFLICT (assistant_id, endpoint_id) DO NOTHING;

-- 各テナントに12ルーム (ユーザー1〜12番を所有者に、アシスタントを順繰りに割り当て)
INSERT INTO rooms (id, tenant_id, name, default_assistant_id, user_id, rating)
SELECT
    md5(u.tenant_id || '-room-' || rn::text),
    u.tenant_id,
    u.tenant_id || ' ルーム' || rn::text,
    md5(u.tenant_id || '-assistant-' || ((rn - 1) % 6 + 1)::text),
    u.id,
    (ARRAY['EXCELLENT', 'VERY_GOOD', 'GOOD', 'AVERAGE', 'POOR'])[((rn - 1) % 5) + 1]::roomrating
FROM (
    SELECT
        id, tenant_id,
        row_number() OVER (PARTITION BY tenant_id ORDER BY login_id) AS rn
    FROM users
    WHERE tenant_id IN ('tenant-demo-a', 'tenant-demo-b')
) u
WHERE rn <= 12
ON CONFLICT (id) DO NOTHING;

-- ルームごとに1メッセージ
INSERT INTO messages (id, tenant_id, room_id, assistant_id)
SELECT
    md5(r.tenant_id || '-message-' || r.id),
    r.tenant_id,
    r.id,
    r.default_assistant_id
FROM rooms r
WHERE r.tenant_id IN ('tenant-demo-a', 'tenant-demo-b')
ON CONFLICT (id) DO NOTHING;

-- メッセージの半数にフィードバックを付ける (GOOD/BADを交互に)
INSERT INTO message_feedbacks (id, tenant_id, user_id, message_id, rating, index_id)
SELECT
    md5(sub.tenant_id || '-feedback-' || sub.id),
    sub.tenant_id,
    sub.user_id,
    sub.id,
    (CASE WHEN sub.rn % 2 = 0 THEN 'BAD' ELSE 'GOOD' END)::messagerating,
    NULL
FROM (
    SELECT
        m.id, m.tenant_id, r.user_id,
        row_number() OVER (PARTITION BY m.tenant_id ORDER BY m.id) AS rn
    FROM messages m
    JOIN rooms r ON r.id = m.room_id AND r.tenant_id = m.tenant_id
    WHERE m.tenant_id IN ('tenant-demo-a', 'tenant-demo-b')
) sub
WHERE sub.rn <= 6
ON CONFLICT (message_id) DO NOTHING;

-- 各テナントにプラン・有効なサブスクリプション (クレジット利用状況ダッシュボードAPI用)
INSERT INTO plans (id, name, max_users, max_credits_per_month)
VALUES ('plan-demo', 'Demo', 20, 50000)
ON CONFLICT (id) DO NOTHING;

INSERT INTO subscriptions (id, tenant_id, plan_id, status, start_date)
SELECT
    'subscription-' || t.tenant_id,
    t.tenant_id,
    'plan-demo',
    'ACTIVE',
    date_trunc('month', CURRENT_DATE)
FROM (VALUES ('tenant-demo-a'), ('tenant-demo-b')) AS t(tenant_id)
ON CONFLICT (id) DO NOTHING;

-- ライブラリ確認用データ (Issue #166: 09_ライブラリ用)
-- ライブラリはmessagesを参照するため、専用メッセージを追加してから紐付ける
INSERT INTO messages (id, tenant_id, room_id, assistant_id)
VALUES
(
    '75000000000040008000000000000001',
    'test-tenant',
    '62000000000040008000000000000001',
    '10000000000040008000000000000001'
),
(
    '75000000000040008000000000000002',
    'test-tenant',
    '62000000000040008000000000000001',
    '10000000000040008000000000000001'
),
(
    '75000000000040008000000000000003',
    'test-tenant',
    '62000000000040008000000000000001',
    '10000000000040008000000000000001'
),
(
    '75000000000040008000000000000004',
    'test-tenant',
    '62000000000040008000000000000001',
    '10000000000040008000000000000001'
),
(
    '75000000000040008000000000000005',
    'test-tenant',
    '62000000000040008000000000000001',
    '10000000000040008000000000000001'
),
(
    '75000000000040008000000000000006',
    'test-tenant',
    '62000000000040008000000000000001',
    '10000000000040008000000000000001'
),
(
    '75000000000040008000000000000007',
    'test-tenant',
    '62000000000040008000000000000001',
    '10000000000040008000000000000001'
)
ON CONFLICT (id) DO NOTHING;

-- ライブラリ確認用メッセージのmessage_contents（11_チャット詳細のビューアパネル表示確認は
-- messages.role=assistantの有無で判定するため、これがないとチャット詳細画面でビューアパネルが表示されない）
INSERT INTO message_contents (id, tenant_id, message_id, status, question, answer)
VALUES
('78000000000040008000000000000001', 'test-tenant', '75000000000040008000000000000001', 'OK', 'ライブラリ確認用の質問', 'ライブラリ確認用の回答内容です。'),
('78000000000040008000000000000002', 'test-tenant', '75000000000040008000000000000002', 'OK', 'ライブラリ確認用の質問', 'ライブラリ確認用の回答内容です。'),
('78000000000040008000000000000003', 'test-tenant', '75000000000040008000000000000003', 'OK', 'ライブラリ確認用の質問', 'ライブラリ確認用の回答内容です。'),
('78000000000040008000000000000004', 'test-tenant', '75000000000040008000000000000004', 'OK', 'ライブラリ確認用の質問', 'ライブラリ確認用の回答内容です。'),
('78000000000040008000000000000005', 'test-tenant', '75000000000040008000000000000005', 'OK', 'ライブラリ確認用の質問', 'ライブラリ確認用の回答内容です。'),
('78000000000040008000000000000006', 'test-tenant', '75000000000040008000000000000006', 'OK', 'ライブラリ確認用の質問', 'ライブラリ確認用の回答内容です。'),
('78000000000040008000000000000007', 'test-tenant', '75000000000040008000000000000007', 'OK', 'ライブラリ確認用の質問', 'ライブラリ確認用の回答内容です。')
ON CONFLICT (id) DO NOTHING;

-- ライブラリ確認用タグ
INSERT INTO library_tags (id, tenant_id, name, description)
VALUES
('76000000000040008000000000000001', 'test-tenant', 'ライブラリ確認用タグA', 'E2E確認用タグA'),
('76000000000040008000000000000002', 'test-tenant', 'ライブラリ確認用タグB', 'E2E確認用タグB')
ON CONFLICT (tenant_id, name) DO NOTHING;

-- ライブラリ確認用ライブラリ (6件はuser01所有、ページ送り確認(5件/ページ)に十分な件数、1件はadmin所有)
INSERT INTO libraries (id, tenant_id, message_id, user_id, title)
VALUES
('77000000000040008000000000000001', 'test-tenant', '75000000000040008000000000000001', '00000000-0000-4000-8000-000000000002', 'ライブラリ確認用資料01'),
('77000000000040008000000000000002', 'test-tenant', '75000000000040008000000000000002', '00000000-0000-4000-8000-000000000002', 'ライブラリ確認用資料02'),
('77000000000040008000000000000003', 'test-tenant', '75000000000040008000000000000003', '00000000-0000-4000-8000-000000000002', 'ライブラリ確認用資料03'),
('77000000000040008000000000000004', 'test-tenant', '75000000000040008000000000000004', '00000000-0000-4000-8000-000000000002', 'ライブラリ確認用資料04'),
('77000000000040008000000000000005', 'test-tenant', '75000000000040008000000000000005', '00000000-0000-4000-8000-000000000002', 'ライブラリ確認用資料05'),
('77000000000040008000000000000006', 'test-tenant', '75000000000040008000000000000006', '00000000-0000-4000-8000-000000000002', 'ライブラリ確認用資料06'),
('77000000000040008000000000000007', 'test-tenant', '75000000000040008000000000000007', '00000000-0000-4000-8000-000000000001', 'ライブラリ確認用資料（管理者所有）')
ON CONFLICT (id) DO NOTHING;

-- ライブラリ本文（#307 で libraries.content から library_contents に分けた）
INSERT INTO library_contents (library_id, tenant_id, content)
VALUES
('77000000000040008000000000000001', 'test-tenant', 'ライブラリ確認用資料01の本文です。'),
('77000000000040008000000000000002', 'test-tenant', 'ライブラリ確認用資料02の本文です。'),
('77000000000040008000000000000003', 'test-tenant', 'ライブラリ確認用資料03の本文です。'),
('77000000000040008000000000000004', 'test-tenant', 'ライブラリ確認用資料04の本文です。'),
('77000000000040008000000000000005', 'test-tenant', 'ライブラリ確認用資料05の本文です。'),
('77000000000040008000000000000006', 'test-tenant', 'ライブラリ確認用資料06の本文です。'),
('77000000000040008000000000000007', 'test-tenant', '管理者所有のライブラリ確認用資料です。')
ON CONFLICT (library_id) DO NOTHING;

-- ライブラリとタグの紐付け（資料01にタグA、資料02にタグB、その他は未タグ付け）
INSERT INTO library_tag_mappings (tenant_id, library_id, library_tag_id)
VALUES
('test-tenant', '77000000000040008000000000000001', '76000000000040008000000000000001'),
('test-tenant', '77000000000040008000000000000002', '76000000000040008000000000000002')
ON CONFLICT (library_id, library_tag_id) DO NOTHING;

-- ============================================================
-- 学習データ確認用データ (Issue #166: 17_学習データ用)
-- ============================================================

-- ローカル/クラウドフォルダ作成に必要なエンドポイント（既存seedにはAZURE_OPENAI_CHATしかなく、
-- LOCAL_SERVER(ローカル用)・VDB+AZURE_OPENAI_EMBEDDING(クラウド用、2件セットが必須)が存在しなかったため追加）
INSERT INTO tenant_endpoints (id, tenant_id, type, endpoint_name, endpoint, api_key)
VALUES
(
    'e1000000000040008000000000000001',
    'test-tenant',
    'LOCAL_SERVER',
    'ローカルサーバー (学習データ確認用)',
    'https://local-server.example.com',
    'dummy-local-server-key'
),
(
    'e1000000000040008000000000000002',
    'test-tenant',
    'VDB',
    'ベクトルDB (学習データ確認用)',
    'https://vdb.example.com',
    'dummy-vdb-key'
),
(
    'e1000000000040008000000000000003',
    'test-tenant',
    'AZURE_OPENAI_EMBEDDING',
    'Azure OpenAI Embedding (学習データ確認用)',
    'https://example-embedding.openai.azure.com',
    'dummy-embedding-key'
)
ON CONFLICT (id) DO NOTHING;

-- 学習先フォルダ (ローカル1件・クラウド1件・0件確認用1件)
INSERT INTO indexes (id, tenant_id, type, name, description, add, delete, get, created_at, updated_at)
VALUES
(
    'f1000000000040008000000000000001',
    'test-tenant',
    'LOCAL',
    '学習データ確認用ローカルフォルダ',
    'E2E確認用のローカル接続フォルダ',
    'svc-learn-001',
    'svc-delete-001',
    'svc-fetch-001',
    CURRENT_TIMESTAMP,
    CURRENT_TIMESTAMP
),
(
    'f1000000000040008000000000000002',
    'test-tenant',
    'SAAS_GLOBAL',
    '学習データ確認用クラウドフォルダ',
    'E2E確認用のクラウド接続フォルダ',
    NULL,
    NULL,
    NULL,
    CURRENT_TIMESTAMP,
    CURRENT_TIMESTAMP
),
(
    'f1000000000040008000000000000003',
    'test-tenant',
    'LOCAL',
    '学習データ確認用0件フォルダ',
    'E2E確認用のデータ0件フォルダ',
    'svc-learn-003',
    'svc-delete-003',
    'svc-fetch-003',
    CURRENT_TIMESTAMP,
    CURRENT_TIMESTAMP
)
ON CONFLICT (id) DO NOTHING;

-- フォルダとエンドポイントの紐付け（ローカルはLOCAL_SERVER1件、クラウドはVDB+EMBEDDINGの2件）
INSERT INTO indexes_endpoints (index_id, tenant_id, endpoint_id)
VALUES
('f1000000000040008000000000000001', 'test-tenant', 'e1000000000040008000000000000001'),
('f1000000000040008000000000000002', 'test-tenant', 'e1000000000040008000000000000002'),
('f1000000000040008000000000000002', 'test-tenant', 'e1000000000040008000000000000003'),
('f1000000000040008000000000000003', 'test-tenant', 'e1000000000040008000000000000001')
ON CONFLICT (index_id, endpoint_id) DO NOTHING;

-- ローカルフォルダの学習データ (1ページ10件のため11件用意し、検索・ユーザーフィルター・期間フィルター・
-- 設定フィルター・並べ替え・ページ送り・個別削除・一括削除・一括名前変更の確認を1フォルダ内で行う)
-- ファイル01: 管理者所有・学習設定ON・本日更新     (検索/期間「今日」/設定「ON」確認用)
-- ファイル02: 管理者所有・学習設定OFF・本日更新    (設定「OFF」確認用)
-- ファイル03: user01所有・学習設定ON・本日更新     (ユーザーフィルター確認用)
-- ファイル04・08・09・11: 管理者所有・学習設定ON・本日更新 (件数確保用の汎用データ)
-- ファイル05: 管理者所有・学習設定ON・本日更新     (一括名前変更確認用)
-- ファイル06・07: 管理者所有・学習設定ON・本日更新 (一括削除確認用)
-- ファイル10: 管理者所有・学習設定ON・40日前更新   (期間フィルターの対象外・ページ送り2ページ目確認用)
INSERT INTO files (id, tenant_id, name, display_name, status, user_id, index_id, created_at, updated_at)
VALUES
('f2000000000040008000000000000001', 'test-tenant', 'gakushu-file-01.txt', '学習データ確認用ファイル01', 0, '00000000-0000-4000-8000-000000000001', 'f1000000000040008000000000000002', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
('f2000000000040008000000000000002', 'test-tenant', 'gakushu-file-02.txt', '学習データ確認用ファイル02', 1, '00000000-0000-4000-8000-000000000001', 'f1000000000040008000000000000002', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
('f2000000000040008000000000000003', 'test-tenant', 'gakushu-file-03.txt', '学習データ確認用ファイル03', 0, '00000000-0000-4000-8000-000000000002', 'f1000000000040008000000000000002', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
('f2000000000040008000000000000004', 'test-tenant', 'gakushu-file-04.txt', '学習データ確認用ファイル04', 0, '00000000-0000-4000-8000-000000000001', 'f1000000000040008000000000000002', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
('f2000000000040008000000000000005', 'test-tenant', 'gakushu-file-05.txt', '学習データ確認用ファイル05', 0, '00000000-0000-4000-8000-000000000001', 'f1000000000040008000000000000002', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
('f2000000000040008000000000000006', 'test-tenant', 'gakushu-file-06.txt', '学習データ確認用ファイル06', 0, '00000000-0000-4000-8000-000000000001', 'f1000000000040008000000000000002', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
('f2000000000040008000000000000007', 'test-tenant', 'gakushu-file-07.txt', '学習データ確認用ファイル07', 0, '00000000-0000-4000-8000-000000000001', 'f1000000000040008000000000000002', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
('f2000000000040008000000000000008', 'test-tenant', 'gakushu-file-08.txt', '学習データ確認用ファイル08', 0, '00000000-0000-4000-8000-000000000001', 'f1000000000040008000000000000002', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
('f2000000000040008000000000000009', 'test-tenant', 'gakushu-file-09.txt', '学習データ確認用ファイル09', 0, '00000000-0000-4000-8000-000000000001', 'f1000000000040008000000000000002', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
('f2000000000040008000000000000010', 'test-tenant', 'gakushu-file-10.txt', '学習データ確認用ファイル10', 0, '00000000-0000-4000-8000-000000000001', 'f1000000000040008000000000000002', CURRENT_TIMESTAMP - INTERVAL '40 days', CURRENT_TIMESTAMP - INTERVAL '40 days'),
('f2000000000040008000000000000011', 'test-tenant', 'gakushu-file-11.txt', '学習データ確認用ファイル11', 0, '00000000-0000-4000-8000-000000000001', 'f1000000000040008000000000000002', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
ON CONFLICT (id) DO NOTHING;

-- アシスタント確認用カテゴリ (Issue #166: 15_アシスタント用。ページ送り確認(10件/ページ)に十分な件数)
INSERT INTO assistant_categories (id, tenant_id, name, description, updated_user_id)
VALUES
('c1000000000040008000000000000001', 'test-tenant', 'アシスタント確認用カテゴリ01', 'E2E確認用カテゴリ01', '00000000-0000-4000-8000-000000000001'),
('c1000000000040008000000000000002', 'test-tenant', 'アシスタント確認用カテゴリ02', 'E2E確認用カテゴリ02', '00000000-0000-4000-8000-000000000001'),
('c1000000000040008000000000000003', 'test-tenant', 'アシスタント確認用カテゴリ03', 'E2E確認用カテゴリ03', '00000000-0000-4000-8000-000000000001'),
('c1000000000040008000000000000004', 'test-tenant', 'アシスタント確認用カテゴリ04', 'E2E確認用カテゴリ04', '00000000-0000-4000-8000-000000000001'),
('c1000000000040008000000000000005', 'test-tenant', 'アシスタント確認用カテゴリ05', 'E2E確認用カテゴリ05', '00000000-0000-4000-8000-000000000001'),
('c1000000000040008000000000000006', 'test-tenant', 'アシスタント確認用カテゴリ06', 'E2E確認用カテゴリ06', '00000000-0000-4000-8000-000000000001'),
('c1000000000040008000000000000007', 'test-tenant', 'アシスタント確認用カテゴリ07', 'E2E確認用カテゴリ07', '00000000-0000-4000-8000-000000000001'),
('c1000000000040008000000000000008', 'test-tenant', 'アシスタント確認用カテゴリ08', 'E2E確認用カテゴリ08', '00000000-0000-4000-8000-000000000001'),
('c1000000000040008000000000000009', 'test-tenant', 'アシスタント確認用カテゴリ09', 'E2E確認用カテゴリ09', '00000000-0000-4000-8000-000000000001'),
('c1000000000040008000000000000010', 'test-tenant', 'アシスタント確認用カテゴリ10', 'E2E確認用カテゴリ10', '00000000-0000-4000-8000-000000000001'),
('c1000000000040008000000000000011', 'test-tenant', 'アシスタント確認用カテゴリ11', 'E2E確認用カテゴリ11', '00000000-0000-4000-8000-000000000001')
ON CONFLICT (tenant_id, name) DO NOTHING;

-- アシスタント確認用アシスタント (ページ送り確認用に10件。01はカテゴリ01・動作確認用グループに紐付け、
-- 02は履歴送信OFF、09はSECURE(ローカル)、10はSAAS_RAG(クラウド学習先指定)でサーバーフィルター確認用)
INSERT INTO assistants (id, tenant_id, type, index_id, name, include_history)
VALUES
('a1000000000040008000000000000001', 'test-tenant', 'SAAS_CHAT', NULL, 'アシスタント確認用01', true),
('a1000000000040008000000000000002', 'test-tenant', 'SAAS_CHAT', NULL, 'アシスタント確認用02', false),
('a1000000000040008000000000000003', 'test-tenant', 'SAAS_CHAT', NULL, 'アシスタント確認用03', true),
('a1000000000040008000000000000004', 'test-tenant', 'SAAS_CHAT', NULL, 'アシスタント確認用04', true),
('a1000000000040008000000000000005', 'test-tenant', 'SAAS_CHAT', NULL, 'アシスタント確認用05', true),
('a1000000000040008000000000000006', 'test-tenant', 'SAAS_CHAT', NULL, 'アシスタント確認用06', true),
('a1000000000040008000000000000007', 'test-tenant', 'SAAS_CHAT', NULL, 'アシスタント確認用07', true),
('a1000000000040008000000000000008', 'test-tenant', 'SAAS_CHAT', NULL, 'アシスタント確認用08', true),
('a1000000000040008000000000000009', 'test-tenant', 'SECURE', NULL, 'アシスタント確認用09', true),
('a1000000000040008000000000000010', 'test-tenant', 'SAAS_RAG', 'f1000000000040008000000000000002', 'アシスタント確認用10', true)
ON CONFLICT (id) DO NOTHING;

INSERT INTO assistants_endpoints (assistant_id, endpoint_id, tenant_id, model)
VALUES
('a1000000000040008000000000000001', '30000000000040008000000000000001', 'test-tenant', 'gpt-4o'),
('a1000000000040008000000000000002', '30000000000040008000000000000001', 'test-tenant', 'gpt-4o'),
('a1000000000040008000000000000003', '30000000000040008000000000000001', 'test-tenant', 'gpt-4o'),
('a1000000000040008000000000000004', '30000000000040008000000000000001', 'test-tenant', 'gpt-4o'),
('a1000000000040008000000000000005', '30000000000040008000000000000001', 'test-tenant', 'gpt-4o'),
('a1000000000040008000000000000006', '30000000000040008000000000000001', 'test-tenant', 'gpt-4o'),
('a1000000000040008000000000000007', '30000000000040008000000000000001', 'test-tenant', 'gpt-4o'),
('a1000000000040008000000000000008', '30000000000040008000000000000001', 'test-tenant', 'gpt-4o'),
('a1000000000040008000000000000009', 'e1000000000040008000000000000001', 'test-tenant', 'local-server-model'),
('a1000000000040008000000000000010', 'e1000000000040008000000000000002', 'test-tenant', 'gpt-4o'),
('a1000000000040008000000000000010', 'e1000000000040008000000000000003', 'test-tenant', 'text-embedding-3-large')
ON CONFLICT (assistant_id, endpoint_id) DO NOTHING;

-- アシスタント確認用01のみカテゴリ01・動作確認用グループに紐付け（カテゴリ/チームフィルター確認用）
INSERT INTO assistant_category_mappings (assistant_id, category_id, tenant_id)
VALUES ('a1000000000040008000000000000001', 'c1000000000040008000000000000001', 'test-tenant')
ON CONFLICT (assistant_id, category_id) DO NOTHING;

INSERT INTO groups_assistants (group_id, assistant_id, tenant_id)
VALUES ('20000000000040008000000000000001', 'a1000000000040008000000000000001', 'test-tenant')
ON CONFLICT (group_id, assistant_id, tenant_id) DO NOTHING;

-- フィードバック管理確認用ルーム (Issue #166: 18_フィードバック管理用。
-- 回答精度評価タブのメッセージ紐付け用。r01はアシスタント確認用01所有、r02はアシスタント確認用02所有)
INSERT INTO rooms (id, tenant_id, name, default_assistant_id, user_id)
VALUES
('63000000000040008000000000000001', 'test-tenant', 'フィードバック管理確認用ルーム01', 'a1000000000040008000000000000001', '00000000-0000-4000-8000-000000000002'),
('63000000000040008000000000000002', 'test-tenant', 'フィードバック管理確認用ルーム02', 'a1000000000040008000000000000002', '00000000-0000-4000-8000-000000000001')
ON CONFLICT (id) DO NOTHING;

-- 回答精度評価確認用メッセージ・回答内容 (6件: ページ送り確認(5件/ページ)用。01〜05はルーム01/アシスタント確認用01、
-- 06はルーム02/アシスタント確認用02(アシスタントフィルター確認用))
INSERT INTO messages (id, tenant_id, room_id, assistant_id)
VALUES
('78000000000040008000000000000001', 'test-tenant', '63000000000040008000000000000001', 'a1000000000040008000000000000001'),
('78000000000040008000000000000002', 'test-tenant', '63000000000040008000000000000001', 'a1000000000040008000000000000001'),
('78000000000040008000000000000003', 'test-tenant', '63000000000040008000000000000001', 'a1000000000040008000000000000001'),
('78000000000040008000000000000004', 'test-tenant', '63000000000040008000000000000001', 'a1000000000040008000000000000001'),
('78000000000040008000000000000005', 'test-tenant', '63000000000040008000000000000001', 'a1000000000040008000000000000001'),
('78000000000040008000000000000006', 'test-tenant', '63000000000040008000000000000002', 'a1000000000040008000000000000002')
ON CONFLICT (id) DO NOTHING;

INSERT INTO message_contents (id, tenant_id, message_id, status, question, answer)
VALUES
('79000000000040008000000000000001', 'test-tenant', '78000000000040008000000000000001', 'OK', '精度確認用質問01', '精度確認用回答01'),
('79000000000040008000000000000002', 'test-tenant', '78000000000040008000000000000002', 'OK', '精度確認用質問02', '精度確認用回答02'),
('79000000000040008000000000000003', 'test-tenant', '78000000000040008000000000000003', 'OK', '精度確認用質問03', '精度確認用回答03'),
('79000000000040008000000000000004', 'test-tenant', '78000000000040008000000000000004', 'OK', '精度確認用質問04', '精度確認用回答04'),
('79000000000040008000000000000005', 'test-tenant', '78000000000040008000000000000005', 'OK', '精度確認用質問05', '精度確認用回答05'),
('79000000000040008000000000000006', 'test-tenant', '78000000000040008000000000000006', 'OK', '精度確認用質問06', '精度確認用回答06')
ON CONFLICT (id) DO NOTHING;

-- 精度確認用フィードバック (01は正確+学習先フォルダ指定済み、02〜04は正確、05は不正確、06は正確(アシスタント確認用02所有))
INSERT INTO message_feedbacks (id, tenant_id, user_id, message_id, rating, index_id)
VALUES
('81000000000040008000000000000001', 'test-tenant', '00000000-0000-4000-8000-000000000002', '78000000000040008000000000000001', 'GOOD', 'f1000000000040008000000000000002'),
('81000000000040008000000000000002', 'test-tenant', '00000000-0000-4000-8000-000000000002', '78000000000040008000000000000002', 'GOOD', NULL),
('81000000000040008000000000000003', 'test-tenant', '00000000-0000-4000-8000-000000000002', '78000000000040008000000000000003', 'GOOD', NULL),
('81000000000040008000000000000004', 'test-tenant', '00000000-0000-4000-8000-000000000002', '78000000000040008000000000000004', 'GOOD', NULL),
('81000000000040008000000000000005', 'test-tenant', '00000000-0000-4000-8000-000000000002', '78000000000040008000000000000005', 'BAD', NULL),
('81000000000040008000000000000006', 'test-tenant', '00000000-0000-4000-8000-000000000001', '78000000000040008000000000000006', 'GOOD', NULL)
ON CONFLICT (id) DO NOTHING;

-- チャット満足度確認用ルーム (6件: ページ送り確認(5件/ページ)用。01はアシスタント確認用01/★5、
-- 02〜05はアシスタント確認用01で★4,3,2,1、06はアシスタント確認用02所有(アシスタントフィルター確認用)/★5)
INSERT INTO rooms (id, tenant_id, name, default_assistant_id, user_id, rating)
VALUES
('63000000000040008000000000000011', 'test-tenant', '満足度確認用ルーム01', 'a1000000000040008000000000000001', '00000000-0000-4000-8000-000000000002', 'EXCELLENT'),
('63000000000040008000000000000012', 'test-tenant', '満足度確認用ルーム02', 'a1000000000040008000000000000001', '00000000-0000-4000-8000-000000000002', 'VERY_GOOD'),
('63000000000040008000000000000013', 'test-tenant', '満足度確認用ルーム03', 'a1000000000040008000000000000001', '00000000-0000-4000-8000-000000000002', 'GOOD'),
('63000000000040008000000000000014', 'test-tenant', '満足度確認用ルーム04', 'a1000000000040008000000000000001', '00000000-0000-4000-8000-000000000002', 'AVERAGE'),
('63000000000040008000000000000015', 'test-tenant', '満足度確認用ルーム05', 'a1000000000040008000000000000001', '00000000-0000-4000-8000-000000000002', 'POOR'),
('63000000000040008000000000000016', 'test-tenant', '満足度確認用ルーム06', 'a1000000000040008000000000000002', '00000000-0000-4000-8000-000000000001', 'EXCELLENT')
ON CONFLICT (id) DO NOTHING;

-- 07_チャット送信用 (Issue #166): 管理者(admin)を動作確認用グループに追加する。
-- アシスタント一覧APIはグループ紐付けのみで絞り込まれ、role=ADMINでも特別扱いされないため、
-- グループ未所属のadminはチャット送信でアシスタントを選択できず送信そのものができない。
INSERT INTO groups_users (group_id, tenant_id, user_id, is_admin)
VALUES (
    '20000000000040008000000000000001',
    'test-tenant',
    '00000000-0000-4000-8000-000000000001',
    true
)
ON CONFLICT (group_id, user_id, tenant_id) DO NOTHING;

-- 14_チーム管理用 (Issue #166)
-- チーム一覧のページ送り(5件/ページ)・検索・並べ替え確認用に、既存の「動作確認用グループ」
-- 1件に加えて5件追加する（うち1件は所属ユーザー/テンプレート/アシスタント0件の空状態確認用）。
INSERT INTO groups (id, tenant_id, name)
VALUES
('20000000000040008000000000000011', 'test-tenant', 'チーム管理確認用チーム02'),
('20000000000040008000000000000012', 'test-tenant', 'チーム管理確認用チーム03'),
('20000000000040008000000000000013', 'test-tenant', 'チーム管理確認用チーム04'),
('20000000000040008000000000000014', 'test-tenant', 'チーム管理確認用チーム05'),
('20000000000040008000000000000015', 'test-tenant', 'チーム管理確認用チーム06(空)')
ON CONFLICT (id) DO NOTHING;

-- 「動作確認用グループ」の所属ユーザーを追加（検索・並べ替え・権限フィルター確認用）
INSERT INTO groups_users (group_id, tenant_id, user_id, is_admin)
VALUES
('20000000000040008000000000000001', 'test-tenant', '00000000-0000-4000-8000-000000000011', true),
('20000000000040008000000000000001', 'test-tenant', '00000000-0000-4000-8000-000000000012', false),
('20000000000040008000000000000001', 'test-tenant', '00000000-0000-4000-8000-000000000013', false)
ON CONFLICT (group_id, user_id, tenant_id) DO NOTHING;

-- 「動作確認用グループ」の所属テンプレートを追加（検索・並べ替え確認用）
INSERT INTO groups_prompt_templates (group_id, tenant_id, prompt_template_id)
VALUES
('20000000000040008000000000000001', 'test-tenant', '40000000000040008000000000000002'),
('20000000000040008000000000000001', 'test-tenant', '40000000000040008000000000000011')
ON CONFLICT (group_id, prompt_template_id, tenant_id) DO NOTHING;

-- 「動作確認用グループ」の所属アシスタントを追加（接続サーバー種別フィルター確認用。
-- a1...0009はSECURE(ローカル)、a1...0010はSAAS_RAG(クラウド指定)）
INSERT INTO groups_assistants (group_id, assistant_id, tenant_id)
VALUES
('20000000000040008000000000000001', 'a1000000000040008000000000000009', 'test-tenant'),
('20000000000040008000000000000001', 'a1000000000040008000000000000010', 'test-tenant')
ON CONFLICT (group_id, assistant_id, tenant_id) DO NOTHING;

-- 14_チーム管理用: 削除系テスト専用の追加所属データ（検索・並べ替えテストが依存する
-- 既存所属データ数を壊さないよう、削除テストはこれら専用の行に対してのみ行う）
INSERT INTO groups_users (group_id, tenant_id, user_id, is_admin)
VALUES
('20000000000040008000000000000001', 'test-tenant', '00000000-0000-4000-8000-000000000014', false),
('20000000000040008000000000000001', 'test-tenant', '00000000-0000-4000-8000-000000000015', false)
ON CONFLICT (group_id, user_id, tenant_id) DO NOTHING;

INSERT INTO groups_prompt_templates (group_id, tenant_id, prompt_template_id)
VALUES
('20000000000040008000000000000001', 'test-tenant', '40000000000040008000000000000012'),
('20000000000040008000000000000001', 'test-tenant', '40000000000040008000000000000013'),
('20000000000040008000000000000001', 'test-tenant', '40000000000040008000000000000014')
ON CONFLICT (group_id, prompt_template_id, tenant_id) DO NOTHING;

INSERT INTO groups_assistants (group_id, assistant_id, tenant_id)
VALUES
('20000000000040008000000000000001', 'a1000000000040008000000000000002', 'test-tenant'),
('20000000000040008000000000000001', 'a1000000000040008000000000000003', 'test-tenant'),
('20000000000040008000000000000001', 'a1000000000040008000000000000004', 'test-tenant')
ON CONFLICT (group_id, assistant_id, tenant_id) DO NOTHING;

-- 11_チャット詳細用 (Issue #166)
-- メッセージ操作(コピー・評価・削除・バージョン切替等)確認用の専用ルーム。
-- 送信・編集・削除・評価等の操作は各テストが/dashboardから作成した専用ルーム内で行うため
-- (Issue #182: 既存ルームへの再入室送信が別バージョン扱いになる不具合の回避)、
-- ここでは1メッセージのみのベース状態を用意する
INSERT INTO rooms (id, tenant_id, name, default_assistant_id, user_id)
VALUES (
    '64000000000040008000000000000001',
    'test-tenant',
    'チャット詳細確認用ルーム',
    'a1000000000040008000000000000001',
    '00000000-0000-4000-8000-000000000002'
)
ON CONFLICT (id) DO NOTHING;

INSERT INTO messages (id, tenant_id, room_id, assistant_id)
VALUES (
    '65000000000040008000000000000001',
    'test-tenant',
    '64000000000040008000000000000001',
    'a1000000000040008000000000000001'
)
ON CONFLICT (id) DO NOTHING;

INSERT INTO message_contents (id, tenant_id, message_id, status, question, answer)
VALUES (
    '66000000000040008000000000000001',
    'test-tenant',
    '65000000000040008000000000000001',
    'OK',
    'チャット詳細確認用の質問メッセージ',
    'チャット詳細確認用の回答メッセージ'
)
ON CONFLICT (id) DO NOTHING;

-- アシスタントが削除済み（assistant_id=NULL）のメッセージ確認用ルーム (項番77: 不明なアシスタント表示確認用)
-- チャット詳細確認用ルームとは別のルームに分離する。同一ルーム内に置くと、新規送信時の
-- 会話継続処理がNULLアシスタントを起点に解決できず、以降の送信テストが軒並み失敗したため
INSERT INTO rooms (id, tenant_id, name, default_assistant_id, user_id)
VALUES (
    '64000000000040008000000000000002',
    'test-tenant',
    'アシスタント削除済み確認用ルーム',
    'a1000000000040008000000000000001',
    '00000000-0000-4000-8000-000000000002'
)
ON CONFLICT (id) DO NOTHING;

INSERT INTO messages (id, tenant_id, room_id, assistant_id)
VALUES (
    '65000000000040008000000000000002',
    'test-tenant',
    '64000000000040008000000000000002',
    NULL
)
ON CONFLICT (id) DO NOTHING;

INSERT INTO message_contents (id, tenant_id, message_id, status, question, answer)
VALUES (
    '66000000000040008000000000000002',
    'test-tenant',
    '65000000000040008000000000000002',
    'OK',
    'アシスタント削除済み確認用の質問メッセージ',
    'アシスタント削除済み確認用の回答メッセージ'
)
ON CONFLICT (id) DO NOTHING;
