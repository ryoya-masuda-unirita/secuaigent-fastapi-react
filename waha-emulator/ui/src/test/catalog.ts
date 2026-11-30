import type { PropertyCatalog, VendorSpec } from '../api/types';

/** テストで使う、生成AI の VENDOR の候補（サーバーの返す形）。 */
export const GENERATIVE_VENDORS: VendorSpec[] = [
  {
    name: 'Bedrock',
    id: '97',
    label: 'AWS Bedrock（Claude）',
    fields: [
      {
        name: 'URL',
        label: 'URL',
        default: 'https://bedrock.example/anthropic',
        placeholder: '',
        secret: false,
      },
      {
        name: 'API_KEY',
        label: 'API キー',
        default: '${BEDROCK_API_KEY}',
        placeholder: '',
        secret: true,
      },
      {
        name: 'MODEL_NAME',
        label: 'モデル名',
        default: 'anthropic.claude-haiku-4-5',
        placeholder: '',
        secret: false,
      },
    ],
    fixed: {},
  },
  {
    name: 'Echo',
    id: '99',
    label: 'Echo（確認用）',
    fields: [],
    fixed: { URL: 'http://echo.invalid', API_KEY: 'echo', MODEL_NAME: 'echo' },
  },
];

export const CATALOG: PropertyCatalog = {
  generativeAi: [
    { name: 'API_KEY', secret: true },
    { name: 'MODEL_NAME', secret: false },
    { name: 'TEMPERATURE', secret: false },
  ],
  retrieval: [{ name: 'VDB_TABLE_NAME', secret: false }],
  embedding: [
    { name: 'TENANT_ID', secret: false },
    { name: 'GRAPH_WRITE_ENABLED', secret: false },
  ],
  vendors: {
    generativeAi: GENERATIVE_VENDORS,
    embedding: [GENERATIVE_VENDORS[1]],
    vectorDb: [
      {
        name: 'PostgreSQL(PGVector)',
        id: '1',
        label: 'PostgreSQL（pgvector）',
        fields: [
          {
            name: 'VDB_URL',
            label: 'ホスト:ポート',
            default: '',
            placeholder: 'db:5432',
            secret: false,
          },
        ],
        fixed: {},
      },
    ],
  },
  envVars: [
    { name: 'BEDROCK_API_KEY', set: true },
    { name: 'EMPTY_API_KEY', set: false },
  ],
};
