import type { ImageExplanation } from '../api/types';

/** 出力が回答の JSON なら、本文（answer）を取り出す。そうでなければ、そのまま返す。 */
export function answerOf(output: string): string {
  try {
    const parsed: unknown = JSON.parse(output);
    if (
      typeof parsed === 'object' &&
      parsed !== null &&
      'answer' in parsed &&
      typeof parsed.answer === 'string'
    ) {
      return parsed.answer;
    }
  } catch {
    // JSON でない出力（学習・同期の TSV など）は、そのまま見せる
  }
  return output;
}

function isImageExplanation(value: unknown): value is ImageExplanation {
  return (
    typeof value === 'object' &&
    value !== null &&
    'caption' in value &&
    typeof value.caption === 'string' &&
    'sourceHint' in value &&
    typeof value.sourceHint === 'string'
  );
}

/** 回答の JSON の画像説明（imageExplanations）。なければ空。 */
export function imageExplanationsOf(output: string): ImageExplanation[] {
  try {
    const parsed: unknown = JSON.parse(output);
    if (
      typeof parsed === 'object' &&
      parsed !== null &&
      'imageExplanations' in parsed &&
      Array.isArray(parsed.imageExplanations)
    ) {
      return parsed.imageExplanations.filter(isImageExplanation);
    }
  } catch {
    // JSON でない出力（出力モード 2 など）には、画像説明がない
  }
  return [];
}
