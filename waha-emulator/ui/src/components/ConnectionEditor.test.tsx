import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';
import { describe, expect, it, vi } from 'vitest';

import { MASK } from '../api/types';
import { CATALOG, GENERATIVE_VENDORS } from '../test/catalog';
import { ConnectionEditor } from './ConnectionEditor';

const ENV_VARS = CATALOG.envVars ?? [];

/** 親が値を持つときと同じように、変更を反映して描き直す。 */
function Harness({
  initial,
  onChange,
}: {
  initial: Record<string, string>;
  onChange: (properties: Record<string, string>) => void;
}) {
  const [properties, setProperties] = useState(initial);
  return (
    <ConnectionEditor
      title="VENDOR"
      vendorKey="VENDOR"
      vendors={GENERATIVE_VENDORS}
      envVars={ENV_VARS}
      properties={properties}
      onChange={(next) => {
        setProperties(next);
        onChange(next);
      }}
    />
  );
}

function setup(initial: Record<string, string>) {
  const onChange = vi.fn();
  render(<Harness initial={initial} onChange={onChange} />);
  return onChange;
}

const BEDROCK = {
  VENDOR: 'Bedrock',
  URL: 'https://bedrock.example/anthropic',
  API_KEY: '${BEDROCK_API_KEY}',
  MODEL_NAME: 'anthropic.claude-haiku-4-5',
};

describe('ConnectionEditor', () => {
  it('Echo では、URL・API キー・モデル名の欄を出さない', () => {
    setup({ VENDOR: 'Echo', URL: 'http://echo.invalid', API_KEY: 'echo', MODEL_NAME: 'echo' });

    expect(screen.queryByLabelText('URL')).not.toBeInTheDocument();
    expect(screen.queryByLabelText('MODEL_NAME')).not.toBeInTheDocument();
    expect(screen.getByText(/URL・キーは要りません/)).toBeInTheDocument();
  });

  it('Bedrock を選ぶと、URL・API キー・モデル名の欄が既定値で出る', async () => {
    const onChange = setup({ VENDOR: 'Echo' });

    await userEvent.selectOptions(screen.getByLabelText('VENDOR'), 'Bedrock');

    expect(onChange).toHaveBeenLastCalledWith(BEDROCK);
    expect(screen.getByLabelText('URL')).toHaveValue('https://bedrock.example/anthropic');
    expect(screen.getByLabelText('MODEL_NAME')).toHaveValue('anthropic.claude-haiku-4-5');
    expect(screen.getByLabelText('API_KEYの環境変数')).toHaveValue('BEDROCK_API_KEY');
    expect(screen.getByText('保存する値: ${BEDROCK_API_KEY}')).toBeInTheDocument();
  });

  it('API キーは、環境変数を選ぶと ${名前} を入れ、値が空の環境変数には注意を出す', async () => {
    const onChange = setup({ ...BEDROCK, API_KEY: '' });

    await userEvent.selectOptions(screen.getByLabelText('API_KEYの環境変数'), 'EMPTY_API_KEY');

    expect(onChange).toHaveBeenLastCalledWith({ ...BEDROCK, API_KEY: '${EMPTY_API_KEY}' });
    expect(screen.getByText(/この環境変数の値がありません/)).toBeInTheDocument();
  });

  it('一覧にない環境変数の名前も打てる', async () => {
    const onChange = setup({ ...BEDROCK, API_KEY: '' });

    await userEvent.selectOptions(screen.getByLabelText('API_KEYの環境変数'), '__other__');
    await userEvent.type(screen.getByLabelText('API_KEYの環境変数の名前'), 'MY_KEY');

    expect(onChange).toHaveBeenLastCalledWith({ ...BEDROCK, API_KEY: '${MY_KEY}' });
    expect(screen.getByLabelText('API_KEYの環境変数の名前')).toHaveValue('MY_KEY');
  });

  it('直接入力に切り替えると、伏せた入力欄になる', async () => {
    const onChange = setup(BEDROCK);

    await userEvent.click(screen.getByRole('button', { name: '直接入力' }));
    await userEvent.type(screen.getByLabelText('API_KEYの値'), 'sk-1');

    expect(screen.getByLabelText('API_KEYの値')).toHaveAttribute('type', 'password');
    expect(onChange).toHaveBeenLastCalledWith({ ...BEDROCK, API_KEY: 'sk-1' });
    expect(screen.getByRole('alert')).toHaveTextContent('API_KEY は DB に平文で保存できません');
    expect(screen.getByRole('alert')).toHaveTextContent('「環境変数」に切り替えて');
  });

  it('保存済みで伏せた API キーは「設定済み」と出し、変更で入れ直せる', async () => {
    const onChange = setup({ ...BEDROCK, API_KEY: MASK });

    expect(screen.getByText('設定済み（保存済みの値を使います）')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: '変更' }));

    expect(onChange).toHaveBeenLastCalledWith({ ...BEDROCK, API_KEY: '' });
    expect(screen.getByLabelText('API_KEYの環境変数')).toBeInTheDocument();
  });

  it('候補にない VENDOR は、その値のまま出す', () => {
    setup({ VENDOR: 'Mystery' });

    expect(screen.getByLabelText('VENDOR')).toHaveValue('Mystery');
    expect(screen.getByRole('option', { name: 'Mystery（候補にない値）' })).toBeInTheDocument();
  });
});
