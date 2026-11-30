import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

import { TopBar } from './TopBar';

function setup(overrides: Partial<Parameters<typeof TopBar>[0]> = {}) {
  const handlers = {
    onNameChange: vi.fn(),
    onServiceIdsChange: vi.fn(),
    onValidate: vi.fn(),
    onSave: vi.fn(),
    onToggleRun: vi.fn(),
    onToggleTheme: vi.fn(),
    onInspectServiceId: vi.fn(),
  };
  render(
    <TopBar
      picker={<span>picker</span>}
      opened
      name="社内QA"
      serviceIds={['assistant-1']}
      dirty={false}
      isNew={false}
      busy="idle"
      runOpen={false}
      theme="light"
      {...handlers}
      {...overrides}
    />,
  );
  return handlers;
}

describe('TopBar', () => {
  it('ワークフロー名をその場で編集すると通知する', async () => {
    const { onNameChange } = setup();

    await userEvent.type(screen.getByLabelText('ワークフロー名'), '!');

    expect(onNameChange).toHaveBeenLastCalledWith('社内QA!');
  });

  it('サービス ID を、Enter で追加できる。重複は足さない', async () => {
    const { onServiceIdsChange } = setup();

    await userEvent.type(screen.getByLabelText('サービス ID を追加'), 'assistant-1{Enter}');
    expect(onServiceIdsChange).not.toHaveBeenCalled();
    await userEvent.type(screen.getByLabelText('サービス ID を追加'), 'assistant-2{Enter}');

    expect(onServiceIdsChange).toHaveBeenCalledWith(['assistant-1', 'assistant-2']);
  });

  it('サービス ID を削除できる', async () => {
    const { onServiceIdsChange } = setup();

    await userEvent.click(screen.getByRole('button', { name: 'サービス ID assistant-1を削除' }));

    expect(onServiceIdsChange).toHaveBeenCalledWith([]);
  });

  it('検証・試し実行・保存・テーマのボタンで通知する', async () => {
    const handlers = setup();

    await userEvent.click(screen.getByRole('button', { name: '検証' }));
    await userEvent.click(screen.getByRole('button', { name: '試し実行' }));
    await userEvent.click(screen.getByRole('button', { name: '保存' }));
    await userEvent.click(screen.getByRole('button', { name: 'ダークにする' }));

    expect(handlers.onValidate).toHaveBeenCalled();
    expect(handlers.onToggleRun).toHaveBeenCalled();
    expect(handlers.onSave).toHaveBeenCalled();
    expect(handlers.onToggleTheme).toHaveBeenCalled();
  });

  it('処理中は、検証・保存を押せない', () => {
    setup({ busy: 'saving' });

    expect(screen.getByRole('button', { name: '検証' })).toBeDisabled();
    expect(screen.getByRole('button', { name: '保存中…' })).toBeDisabled();
  });

  it.each([
    [{ dirty: false }, '保存済み'],
    [{ dirty: true }, '未保存の変更あり'],
    [{ dirty: true, isNew: true }, '未保存（新規）'],
  ])('保存状態を出す（%o → %s）', (props, text) => {
    setup(props);

    expect(screen.getByRole('status')).toHaveTextContent(text);
  });

  it('開いていないときは、名前・保存などを出さない', () => {
    setup({ opened: false });

    expect(screen.queryByLabelText('ワークフロー名')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: '保存' })).not.toBeInTheDocument();
  });

  it('サービス ID のチップと「サービス ID を調べる」で、調べるダイアログを開く', async () => {
    const { onInspectServiceId } = setup();

    await userEvent.click(screen.getByRole('button', { name: 'assistant-1' }));
    await userEvent.click(screen.getByRole('button', { name: /サービス ID を調べる/ }));

    expect(onInspectServiceId).toHaveBeenNthCalledWith(1, 'assistant-1');
    expect(onInspectServiceId).toHaveBeenNthCalledWith(2);
  });
});
