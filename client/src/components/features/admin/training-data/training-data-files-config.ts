import type { PeriodOption } from '@/components/shared/period-filter-utils';
import type { TrainingDataFile } from '@/types/training-data.types';
import { DEFAULT_CHUNK_SIZE_PRESET } from './training-data-chunk-size';
import type { EditFileValues } from './training-data-validation';

/** 一覧のモバイルでの下の余白。固定の操作バーに隠れないよう、選択中は高くする（移植元のホストクラス） */
export const PADDING_DEFAULT = 'pb-38';
export const PADDING_SELECTED = 'pb-55';

export const PERIOD_OPTIONS: PeriodOption[] = [
  { value: '', label: 'LEARNING_DATA.ALL_PERIODS' },
  { value: 'today', label: 'COMMON.PERIOD_FILTER.TODAY' },
  { value: '7days', label: 'COMMON.PERIOD_FILTER.PAST_7_DAYS' },
  { value: '30days', label: 'COMMON.PERIOD_FILTER.PAST_30_DAYS' },
  { value: 'custom', label: 'COMMON.PERIOD_FILTER.SPECIFY_PERIOD' },
];

/** 移植元のダイアログの幅。ローカル接続とクラウド接続で指定の書き方が違う */
export const DIALOG_WIDTHS = {
  LOCAL: {
    edit: 'min(800px, 90vw)',
    deleteOne: 'min(800px, 90vw)',
    deleteMany: 'min(550px, 90vw)',
  },
  SAAS_GLOBAL: {
    edit: 'min(800px, calc(100vw - 32px))',
    deleteOne: 'min(550px, calc(100vw - 32px))',
    deleteMany: 'min(550px, calc(100vw - 32px))',
  },
} as const;
export const ADD_DIALOG_WIDTH = 'min(1200px, 90vw)';

export function defaultEditValues(file?: TrainingDataFile): EditFileValues {
  return {
    displayName: file?.displayName || '',
    reference: file?.reference || '',
    chunkSize: file?.chunkSize || DEFAULT_CHUNK_SIZE_PRESET,
  };
}

export function nameWithoutExtension(fileName: string): string {
  return fileName.replace(/\.[^/.]+$/, '');
}
