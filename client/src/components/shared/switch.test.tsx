import { describe, test, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Switch } from './switch';

const TAILWIND_SPACING_UNIT_PX = 4;
/** sm・md で、つまみが寄った側に空ける余白 */
const EDGE_SPACE_PX = 2;

type SwitchSize = 'sm' | 'md' | 'lg';

/** `w-14`・`top-0.5` のような Tailwind のクラスから px の値を読む */
function pxOf(classList: string[], prefix: string): number {
  const matched = classList.find((name) => new RegExp(`^${prefix}-\\d+(\\.\\d+)?$`).test(name));
  if (!matched) {
    throw new Error(`クラスが見つからない: ${prefix}-*（${classList.join(' ')}）`);
  }
  return Number(matched.slice(prefix.length + 1)) * TAILWIND_SPACING_UNIT_PX;
}

/** トラックとつまみのクラスを取り出す */
function renderSwitch(size: SwitchSize, checked: boolean): { track: string[]; thumb: string[] } {
  const { container, unmount } = render(<Switch size={size} checked={checked} />);
  const track = container.querySelector('div.relative') as HTMLElement;
  const thumb = track.firstElementChild as HTMLElement;
  const result = { track: Array.from(track.classList), thumb: Array.from(thumb.classList) };
  unmount();
  return result;
}

describe('Switch', () => {
  test('オンのときはトラックが primary 色でチェックアイコンが出ること', () => {
    const { container } = render(<Switch checked label="有効" />);
    expect(screen.getByRole('switch', { name: '有効' })).toHaveAttribute('aria-checked', 'true');
    expect(container.querySelector('.bg-primary.rounded-full.w-14')).toBeInTheDocument();
    expect(container.querySelector('svg')).toBeInTheDocument();
  });

  test('クリックで反転した値が通知され、親のクリックには伝わらないこと', async () => {
    const onCheckedChange = vi.fn();
    const onParentClick = vi.fn();
    render(
      <div onClick={onParentClick}>
        <Switch checked={false} onCheckedChange={onCheckedChange} />
      </div>,
    );
    await userEvent.click(screen.getByRole('switch'));
    expect(onCheckedChange).toHaveBeenCalledWith(true);
    expect(onParentClick).not.toHaveBeenCalled();
  });

  test('無効のときは切り替わらないこと', async () => {
    const onCheckedChange = vi.fn();
    render(<Switch disabled onCheckedChange={onCheckedChange} />);
    await userEvent.click(screen.getByRole('switch'));
    expect(onCheckedChange).not.toHaveBeenCalled();
  });

  test('size で大きさが変わること', () => {
    const { container } = render(<Switch size="sm" />);
    expect(container.querySelector('.w-10.h-5')).toBeInTheDocument();
  });

  describe('つまみの位置', () => {
    test.each([
      ['小さいスイッチをオフにした', 'sm', false],
      ['小さいスイッチをオンにした', 'sm', true],
      ['標準のスイッチをオフにした', 'md', false],
      ['標準のスイッチをオンにした', 'md', true],
      ['大きいスイッチをオフにした', 'lg', false],
      ['大きいスイッチをオンにした', 'lg', true],
    ] as [string, SwitchSize, boolean][])('%sとき、つまみはトラックの中に収まること', (_situation, size, checked) => {
      const { track, thumb } = renderSwitch(size, checked);
      const shift = checked ? pxOf(thumb, 'translate-x') : 0;
      expect(pxOf(thumb, 'top') + pxOf(thumb, 'h')).toBeLessThanOrEqual(pxOf(track, 'h'));
      expect(pxOf(thumb, 'left') + shift + pxOf(thumb, 'w')).toBeLessThanOrEqual(pxOf(track, 'w'));
    });

    test.each([
      ['小さいスイッチ', 'sm'],
      ['標準のスイッチ', 'md'],
      ['大きいスイッチ', 'lg'],
    ] as [string, SwitchSize][])('%sは、つまみがトラックの上下中央に置かれること', (_situation, size) => {
      const { track, thumb } = renderSwitch(size, false);
      const spaceAbove = pxOf(thumb, 'top');
      const spaceBelow = pxOf(track, 'h') - spaceAbove - pxOf(thumb, 'h');
      expect(spaceBelow).toBe(spaceAbove);
    });

    test.each([
      ['小さいスイッチ', 'sm'],
      ['標準のスイッチ', 'md'],
    ] as [string, SwitchSize][])(
      '%sは、オフで左端・オンで右端に寄り、寄った側の余白が 2px になること',
      (_situation, size) => {
        const off = renderSwitch(size, false);
        expect(off.thumb).toContain('translate-x-0');
        expect(pxOf(off.thumb, 'left')).toBe(EDGE_SPACE_PX);

        const on = renderSwitch(size, true);
        const spaceRightWhenOn =
          pxOf(on.track, 'w') - pxOf(on.thumb, 'left') - pxOf(on.thumb, 'translate-x') - pxOf(on.thumb, 'w');
        expect(spaceRightWhenOn).toBe(EDGE_SPACE_PX);
      },
    );
  });
});
