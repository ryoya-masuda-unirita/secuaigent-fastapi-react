/**
 * 翻訳関数の型（useTranslation の t）。
 *
 * 移植元 core/utils/validation.service.ts は TranslateService を inject するが、React では t を引数で受け取る。
 * 移植元の ValidationService（validate・validateEmail・validateRequired）は移植元でも使われていないため移植しない（#662）。
 * 入力チェックは lib/utils/auth-validation.ts・form-errors.ts を使う。
 */
export type TranslateFn = (key: string, options?: Record<string, unknown>) => string;
