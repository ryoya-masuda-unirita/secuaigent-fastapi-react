import { useEffect, useRef, useState } from 'react';
import type { ChangeEvent, KeyboardEvent, MouseEvent } from 'react';
import { useTranslation } from 'react-i18next';
import { Button } from './button';
import { cx } from './class-names';
import { SvgIcon } from './icons/svg-icon';
import { useDocumentClick, useLatestRef, useModelState, useWindowEvent } from './select-hooks';
import type { SelectOption } from './types';
import { useIsMobile } from './use-is-mobile';
import { positionList as positionLayoutList, recalcChipOverflow as recalcLayoutOverflow, restoreChips as restoreLayoutChips, type ListStyle, type PanelSize } from './combobox-multi-layout';

type FilledState = 'active' | 'inputed';

/** 既定値を毎回新しい配列にすると useModelState が「値が変わった」と判定し続けるため、定数にする */
const EMPTY_VALUE: never[] = [];

export interface ComboboxMultiProps<T = string> {
  /** 検索欄・リストの id の元になる */
  id: string;
  /** 移植元にあるが描画には使われていない */
  name: string;
  options: SelectOption<T>[];
  placeholder?: string;
  disabled?: boolean;
  /** 移植元にあるが描画には使われていない */
  required?: boolean;
  /** エラー枠にする */
  error?: boolean;
  label?: string;
  /** ラベル横のバッジ（「任意」など） */
  badgeText?: string;
  errorMessage?: string;
  supportText?: string;
  /** テスト用の安定セレクタの接頭辞。`${prefix}-trigger` / `${prefix}-option` / `${prefix}-confirm-button` を付ける */
  testidPrefix?: string | null;
  /** 検索欄の下に出す補足 */
  searchHint?: string;
  /** 絞り込み結果が空のときの文言（移植元は日本語をハードコード） */
  emptyMessage?: string;
  /** トリガーの data-filled 属性 */
  filled?: FilledState;
  /** デスクトップのパネル幅（default=240px、big=280px、full=トリガー幅） */
  panelSize?: PanelSize;
  /** 一覧を開いている間、選んだチップの欄の高さに上限を付けて中でスクロールさせる（大量に選ぶ欄で使う） */
  scrollChipsWhenOpen?: boolean;
  value?: T[];
  /** 確定（選択を確定・閉じた状態でのチップ削除）で値が変わったとき。移植元の `(valueChange)` */
  onValueChange?: (value: T[]) => void;
  /** 確定したとき。移植元の `(commit)` */
  onCommit?: (value: T[]) => void;
  className?: string;
}

/**
 * 移植元 `<app-combobox-multi>`（shared/components/combobox-multi）。
 * 検索で絞り込みながら複数選択し、「選択を確定」で確定する。開いている間の選択は確定まで仮の値（staging）で持つ。
 * 閉じているときは 1 行に収まらないチップを隠して `+N` バッジを出す。
 */
export function ComboboxMulti<T = string>({
  id,
  options,
  placeholder = '選択してください',
  disabled = false,
  error = false,
  label,
  badgeText,
  errorMessage,
  supportText,
  testidPrefix = null,
  searchHint = '',
  emptyMessage = '表示するデータがありません',
  filled,
  panelSize = 'default',
  scrollChipsWhenOpen = false,
  value: valueProp = EMPTY_VALUE,
  onValueChange,
  onCommit,
  className,
}: ComboboxMultiProps<T>) {
  const { t } = useTranslation();
  const isMobile = useIsMobile();
  const hostRef = useRef<HTMLFieldSetElement>(null);
  const chipsRowRef = useRef<HTMLDivElement>(null);
  const pcInputRef = useRef<HTMLInputElement>(null);
  const spInputRef = useRef<HTMLInputElement>(null);
  const listRef = useRef<HTMLDivElement>(null);
  const [value, setValue] = useModelState<T[]>(valueProp, onValueChange);
  const [isOpen, setIsOpen] = useState(false);
  const [isVisible, setIsVisible] = useState(false);
  const [query, setQuery] = useState('');
  const [staging, setStaging] = useState<T[] | null>(null);
  const [listStyle, setListStyle] = useState<ListStyle>({});

  const effectiveValue = staging ?? value;
  const chipsScrollable = isOpen && scrollChipsWhenOpen;
  const hasValue = effectiveValue.length > 0;
  const selectedOptions = options.filter((opt) => effectiveValue.includes(opt.value));
  const q = query.trim().toLowerCase();
  const filteredOptions = q
    ? options.filter((opt) => {
        const optLabel = String(opt.label ?? '').toLowerCase();
        const desc = String(opt.description ?? '').toLowerCase();
        const cat = String(opt.category ?? '').toLowerCase();
        return optLabel.includes(q) || desc.includes(q) || cat.includes(q);
      })
    : options;
  const enabledVisibleValues = filteredOptions.filter((o) => !o.disabled).map((o) => o.value);
  const selectedVisibleCount = enabledVisibleValues.filter((v) => effectiveValue.includes(v)).length;
  const allSelected = enabledVisibleValues.length > 0 && selectedVisibleCount === enabledVisibleValues.length;
  const someSelected = selectedVisibleCount > 0 && selectedVisibleCount < enabledVisibleValues.length;

  const restoreChips = () => restoreLayoutChips(chipsRowRef.current, pcInputRef.current);
  const recalcChipOverflow = () => recalcLayoutOverflow(chipsRowRef.current, pcInputRef.current, latest.current.isOpen);
  const positionList = () => {
    const style = positionLayoutList(isMobile, panelSize, hostRef.current, listRef.current);
    if (style) setListStyle(style);
  };

  const latest = useLatestRef({ isOpen, isMobile, positionList, recalcChipOverflow });

  const schedulePositionList = () => {
    // 1 回目の rAF で描画、2 回目でダイアログ内のレイアウトが落ち着いてから測る
    requestAnimationFrame(() => requestAnimationFrame(() => latest.current.positionList()));
  };

  // 閉じたら（または確定値が変わったら）チップのはみ出しを測り直す
  useEffect(() => {
    if (isOpen) return;
    queueMicrotask(() => latest.current.recalcChipOverflow());
  }, [isOpen, effectiveValue, latest]);

  // 開いたら描画を待ってから位置を決める
  useEffect(() => {
    if (!isOpen || isMobile) return;
    requestAnimationFrame(() => requestAnimationFrame(() => latest.current.positionList()));
  }, [isOpen, isMobile, latest]);

  // 欄の高さに上限を付けている間は、選ぶたびに末尾までスクロールし、一覧を欄の下端に付け直す
  useEffect(() => {
    const row = chipsRowRef.current;
    if (!chipsScrollable || !row) return;
    // チップは入力欄の前に並ぶため、末尾までスクロールして入力欄が見えるようにする
    row.scrollTop = row.scrollHeight;
    // 選んで欄が高くなると一覧が欄に重なるため、欄の下端に付け直す
    if (!latest.current.isMobile) latest.current.positionList();
  }, [chipsScrollable, effectiveValue, latest]);

  const open = () => {
    if (disabled) return;
    // 再描画の前なので recalcChipOverflow は使えない（isOpen がまだ false で、また隠してしまう）。
    // 入力欄を戻してからフォーカスする
    restoreChips();
    setStaging([...value]);
    setQuery('');
    setListStyle({ opacity: '0' });
    setIsVisible(true);
    setIsOpen(true);
    queueMicrotask(() => {
      schedulePositionList();
      if (latest.current.isMobile) {
        spInputRef.current?.focus();
      } else {
        pcInputRef.current?.focus();
      }
    });
  };

  const cancel = () => {
    if (!isOpen) return;
    setIsOpen(false);
    setIsVisible(false);
    setQuery('');
    setStaging(null);
  };

  const confirm = () => {
    if (!isOpen) return;
    const next = effectiveValue;
    setIsOpen(false);
    setIsVisible(false);
    setQuery('');
    setStaging(null);
    setValue(next);
    onCommit?.(next);
  };

  const toggle = () => {
    if (disabled) return;
    if (isOpen) cancel();
    else open();
  };

  const focusPcInput = () => {
    if (!isMobile) pcInputRef.current?.focus();
  };

  const isSelected = (option: SelectOption<T>) => effectiveValue.includes(option.value);

  const toggleOption = (option: SelectOption<T>) => {
    if (option.disabled) return;
    const next = isSelected(option)
      ? effectiveValue.filter((v) => v !== option.value)
      : [...effectiveValue, option.value];
    setStaging(next);
    focusPcInput();
  };

  const toggleAll = () => {
    const next = allSelected
      ? effectiveValue.filter((v) => !enabledVisibleValues.includes(v))
      : Array.from(new Set([...effectiveValue, ...enabledVisibleValues]));
    setStaging(next);
    focusPcInput();
  };

  const removeChip = (event: MouseEvent, optionValue: T) => {
    event.preventDefault();
    event.stopPropagation();
    if (isOpen) {
      setStaging(effectiveValue.filter((v) => v !== optionValue));
      focusPcInput();
      return;
    }
    const next = value.filter((v) => v !== optionValue);
    setValue(next);
    onCommit?.(next);
  };

  const handlePcInputFocus = () => {
    if (disabled) return;
    if (!latest.current.isOpen) open();
  };

  // 入力欄からフォーカスが外れたら、ほかの要素へ移ったときだけチップを測り直す
  const recalcAfterBlur = (input: HTMLInputElement | null) => {
    queueMicrotask(() => {
      if (!input) return;
      if (document.activeElement === input) return;
      latest.current.recalcChipOverflow();
    });
  };

  const handleQueryInput = (event: ChangeEvent<HTMLInputElement>) => {
    setQuery(event.target.value ?? '');
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLFieldSetElement>) => {
    if (disabled) return;
    if (event.key === 'Escape') {
      cancel();
    }
  };

  const cancelRef = useLatestRef(cancel);
  useDocumentClick((event) => {
    const target = event.target as Node | null;
    if (!target) return;
    if (!hostRef.current?.contains(target)) {
      cancelRef.current();
    }
  });
  useWindowEvent('resize', () => {
    if (latest.current.isOpen && !latest.current.isMobile) latest.current.positionList();
    if (!latest.current.isOpen) latest.current.recalcChipOverflow();
  });
  useWindowEvent('scroll', () => {
    if (!latest.current.isOpen || latest.current.isMobile) return;
    latest.current.positionList();
  });

  const checkIcons = (
    <>
      <span className="input-checkbox-icon-false">
        <SvgIcon name="selectedFlase" className="input-checkbox-icon-svg" />
      </span>
      <span className="input-checkbox-icon-true">
        <SvgIcon name="selectedTrue" className="input-checkbox-icon-svg" />
      </span>
    </>
  );

  const optionCheck = (
    <span className="combobox-option__check combobox-option__check--multi relative" aria-hidden="true">
      {checkIcons}
    </span>
  );

  return (
    <fieldset ref={hostRef} className={cx('app-combobox-multi block group', className)} onKeyDown={handleKeyDown}>
      {(label || supportText || errorMessage) && (
        <div className="fieldset-head mb-3">
          {label && (
            <label htmlFor={`${id}-search`} className="fieldset-title">
              {label}
              {badgeText && <span className="fieldset-any">{badgeText}</span>}
            </label>
          )}
          {supportText && <p className="fieldset-support-text">{supportText}</p>}
          {errorMessage && (
            <p className="fieldset-error-message" role="alert">
              {/* 移植元の name="attention" は SVG 辞書になく、空のアイコン枠だけが出る。見た目を揃えるため枠だけ置く */}
              <span className="flex w-5 h-5 items-center justify-center" />
              {errorMessage}
            </p>
          )}
        </div>
      )}

      <div className="combobox-wrap" data-open={isOpen ? 'true' : 'false'} data-cmulti-wrap="">
        <div
          className={cx(
            'combobox-trigger',
            error && 'combobox-trigger--error',
            disabled && 'combobox-trigger--disabled',
          )}
          data-testid={testidPrefix ? `${testidPrefix}-trigger` : undefined}
          data-filled={filled || undefined}
          data-cmulti-trigger=""
          onClick={toggle}
        >
          <div
            className={cx('combobox-chips-row', chipsScrollable && 'max-h-24 overflow-y-auto')}
            ref={chipsRowRef}
            data-cmulti-chips=""
          >
            {selectedOptions.map((opt, index) => (
              <span
                key={`${String(opt.value)}-${index}`}
                className="combobox-chip"
                data-chip-el=""
                onClick={(event) => event.stopPropagation()}
              >
                <span className="truncate" style={{ maxWidth: '96px' }}>
                  {opt.label}
                </span>
                <button
                  type="button"
                  className="combobox-chip-remove"
                  aria-label="削除"
                  onClick={(event) => removeChip(event, opt.value)}
                >
                  <SvgIcon name="closePath" className="w-3! h-3!" />
                </button>
              </span>
            ))}
            <input
              ref={pcInputRef}
              type="text"
              className="combobox-chips-search"
              id={`${id}-search`}
              placeholder={!hasValue ? placeholder : ''}
              data-placeholder={placeholder}
              autoComplete="off"
              role="combobox"
              aria-haspopup="listbox"
              aria-expanded={isOpen}
              aria-controls={`${id}-listbox`}
              aria-autocomplete="list"
              disabled={disabled}
              value={query}
              onFocus={handlePcInputFocus}
              onBlur={() => {
                if (latest.current.isOpen) recalcAfterBlur(pcInputRef.current);
              }}
              onChange={handleQueryInput}
              onClick={(event) => event.stopPropagation()}
            />
          </div>
          <span className="combobox-separator right-11" aria-hidden="true" />
          <button
            type="button"
            className="combobox-chevron-btn"
            tabIndex={-1}
            aria-hidden="true"
            disabled={disabled}
            onClick={(event) => {
              event.preventDefault();
              event.stopPropagation();
              toggle();
            }}
          >
            <SvgIcon name="dropDown" className="w-5 h-5" />
          </button>
        </div>

        <div className="combobox-backdrop" onClick={cancel} aria-hidden="true" />

        {isVisible && (
          <div
            ref={listRef}
            className={cx(
              'combobox-list',
              panelSize === 'big' && 'combobox-list--big',
              panelSize === 'full' && 'combobox-list--full',
            )}
            hidden={!isOpen}
            role="listbox"
            id={`${id}-listbox`}
            aria-multiselectable="true"
            style={{
              top: listStyle.top,
              bottom: listStyle.bottom,
              left: listStyle.left,
              right: listStyle.right,
              width: listStyle.width,
              maxHeight: listStyle.maxHeight,
              opacity: listStyle.opacity,
            }}
            onClick={(event) => event.stopPropagation()}
            data-cmulti-list=""
          >
            <div className="combobox-list__search">
              <div className="combobox-list__sp-trigger">
                {selectedOptions.map((opt, index) => (
                  <span
                    key={`${String(opt.value)}-${index}`}
                    className="combobox-chip"
                    onClick={(event) => event.stopPropagation()}
                  >
                    <span className="truncate" style={{ maxWidth: '96px' }}>
                      {opt.label}
                    </span>
                    <button
                      type="button"
                      className="combobox-chip-remove"
                      aria-label="削除"
                      onClick={(event) => removeChip(event, opt.value)}
                    >
                      <SvgIcon name="closePath" className="w-3 h-3" />
                    </button>
                  </span>
                ))}
                <input
                  ref={spInputRef}
                  type="text"
                  className="combobox-list__sp-input"
                  placeholder={!hasValue ? placeholder : ''}
                  data-placeholder={placeholder}
                  autoComplete="off"
                  value={query}
                  onBlur={() => recalcAfterBlur(spInputRef.current)}
                  onChange={handleQueryInput}
                />
                <span className="combobox-separator right-10" aria-hidden="true" />
                <span className="combobox-list__sp-chevron" aria-hidden="true">
                  <SvgIcon name="dropDown" className="w-5 h-5" />
                </span>
              </div>
              {searchHint && <p className="combobox-list__hint">{searchHint}</p>}
            </div>

            <div className="combobox-list__body">
              <button
                type="button"
                className="combobox-select-all"
                onClick={toggleAll}
                data-state={allSelected ? 'true' : someSelected ? 'indeterminate' : 'false'}
              >
                <span className="relative flex h-5 w-5 shrink-0 items-center justify-center" aria-hidden="true">
                  {checkIcons}
                  <span className="input-checkbox-icon-indeterminate">
                    <SvgIcon name="checkboxAll" className="input-checkbox-icon-svg" />
                  </span>
                </span>
                <span>{!allSelected ? t('COMMON.SELECT_ALL') : t('COMMON.RELEASE_ALL')}</span>
              </button>
              {filteredOptions.map((opt, index) => (
                <button
                  key={`${String(opt.value)}-${index}`}
                  type="button"
                  data-testid={testidPrefix ? `${testidPrefix}-option` : undefined}
                  className={cx(
                    'combobox-option combobox-option__multi',
                    !!(opt.description || opt.category) && 'combobox-option--rich',
                  )}
                  role="option"
                  aria-selected={isSelected(opt) ? 'true' : 'false'}
                  data-selected={isSelected(opt) ? 'true' : 'false'}
                  disabled={opt.disabled}
                  onClick={() => toggleOption(opt)}
                >
                  {opt.description || opt.category ? (
                    <div className="combobox-option__body">
                      <div className="combobox-option__head">
                        {optionCheck}
                        <span className="combobox-option-title">{opt.label}</span>
                      </div>
                      <div className="combobox-option__detail">
                        {opt.description && <p className="combobox-option__desc">{opt.description}</p>}
                        {opt.category && <span className="combobox-option__category">{opt.category}</span>}
                      </div>
                    </div>
                  ) : (
                    <>
                      {optionCheck}
                      <span className="combobox-option-title">{opt.label}</span>
                    </>
                  )}
                </button>
              ))}
              {filteredOptions.length === 0 && <p className="combobox-empty">{emptyMessage}</p>}
            </div>

            <div className="combobox-multi-footer">
              <Button
                variant="outline"
                type="button"
                size="largePcDefault"
                intent="cancel"
                classProps="text-base md:text-sm"
                onClick={cancel}
              >
                {t('COMMON.CANCEL')}
              </Button>
              <Button
                variant="solid"
                type="button"
                size="largePcDefault"
                onClick={confirm}
                classProps="text-base md:text-sm"
                dataTestid={testidPrefix ? `${testidPrefix}-confirm-button` : undefined}
              >
                {t('COMMON.CONFIRM_SELECTION')}
              </Button>
            </div>
          </div>
        )}
      </div>
    </fieldset>
  );
}
