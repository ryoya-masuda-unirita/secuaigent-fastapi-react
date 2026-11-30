import type { NodeConfig, NodeType } from '../api/types';
import { DEFAULT_SPLIT_LENGTH } from './nodeDefaults';

/** 入力元（source）があれば、その項目だけを返す（なければ、何も書かない）。 */
function sourceEntry(source: string | null | undefined, valid: Set<string>) {
  return source && valid.has(source) ? { source } : {};
}

/** 保存する設定を、種類ごとに、使う項目だけにする（サーバーは、余分な項目を弾く）。 */
export function cleanConfig(type: NodeType, config: NodeConfig, validSources: Set<string>): NodeConfig {
  switch (type) {
    case 'llm':
      return {
        instruction: config.instruction ?? '',
        properties: { ...(config.properties ?? {}) },
        includeQuestion: config.includeQuestion ?? false,
        includeHistory: config.includeHistory ?? false,
        includeAttachment: config.includeAttachment ?? false,
        ...sourceEntry(config.source, validSources),
      };
    case 'retrieval':
      return {
        properties: { ...(config.properties ?? {}) },
        ...sourceEntry(config.source, validSources),
      };
    case 'branch': {
      const operator = config.operator ?? 'contains';
      return {
        operator,
        ...(operator === 'empty' ? {} : { value: config.value ?? '' }),
        ...sourceEntry(config.source, validSources),
      };
    }
    case 'embedding': {
      const operation = config.operation ?? 'learn';
      // 登録方法・分割文字数は学習だけ（サーバーは、学習以外で書くと 400 にする）。入力元は書けない
      return operation === 'learn'
        ? {
            operation,
            registerMode: config.registerMode ?? 'new',
            defaultSplitLength: config.defaultSplitLength ?? DEFAULT_SPLIT_LENGTH,
            properties: { ...(config.properties ?? {}) },
          }
        : { operation, properties: { ...(config.properties ?? {}) } };
    }
    case 'end':
      // 決まった文があれば、入力元は使わない（サーバーは、両方書くと 400 にする）
      if (config.fixedText !== null && config.fixedText !== undefined) {
        return { fixedText: config.fixedText };
      }
      return { ...sourceEntry(config.source, validSources) };
    default:
      return {};
  }
}
