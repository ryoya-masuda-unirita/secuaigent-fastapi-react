import { describe, expect, test, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import { GroupTemplatesTable } from './group-templates-table';

describe('所属テンプレートの一覧', () => {
  // NAW-1487: 日時の列は、チームに追加した日時（addedAt）を表す
  test('日時の列は追加日時の見出しで、テンプレートの更新日時ではなくチームに追加した日時を表示すること', () => {
    render(
      <GroupTemplatesTable
        items={[
          {
            id: 't1',
            name: '議事録作成',
            description: '',
            systemPrompt: 'システムプロンプト',
            updatedAt: '2026-03-01T09:00:00',
            addedAt: '2026-01-15T18:30:00',
          },
        ]}
        selectedIds={new Set()}
        allSelected={false}
        someSelected={false}
        onSelectAllChange={vi.fn()}
        onItemSelectChange={vi.fn()}
        onDeleteItem={vi.fn()}
      />,
    );

    expect(screen.getAllByText('TEAM.TEMPLATE.ADDED_AT').length).toBeGreaterThan(0);
    expect(screen.queryByText('TEAM.TEMPLATE.UPDATED_AT')).not.toBeInTheDocument();
    expect(screen.getByText('2026/01/15 18:30')).toBeInTheDocument();
    expect(screen.queryByText('2026/03/01 09:00')).not.toBeInTheDocument();
  });
});
