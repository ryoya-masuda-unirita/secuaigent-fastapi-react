import { describe, expect, test, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import ja from "../../../../../public/i18n/ja.json";
import en from "../../../../../public/i18n/en.json";
import { GroupTemplatesFilter } from "./group-templates-filter";
import { GroupTemplatesTable } from "./group-templates-table";

// NAW-1487: 所属テンプレートの並べ替えと日時の列は、チームに追加した日時（addedAt）を表す。
// テストの t() は翻訳キーをそのまま返すため、文言は i18n の JSON を直接見て確かめる

/**
 * 所属テンプレートの絞り込みを描画する。
 */
function renderFilter() {
  render(
    <MemoryRouter>
      <GroupTemplatesFilter
        pageIndex={0}
        totalPages={1}
        countDisplay=""
        onPageIndexChange={vi.fn()}
        onFilterChange={vi.fn()}
      />
    </MemoryRouter>,
  );
}

describe("所属テンプレートの追加日時の表示（NAW-1487）", () => {
  test('追加日時の文言は日本語で「追加日時順」「追加日時」、英語で "By Date Added" "Added At" であること', () => {
    expect(ja.TEAM.TEMPLATE.SORT_BY_ADDED).toBe("追加日時順");
    expect(ja.TEAM.TEMPLATE.ADDED_AT).toBe("追加日時");
    expect(en.TEAM.TEMPLATE.SORT_BY_ADDED).toBe("By Date Added");
    expect(en.TEAM.TEMPLATE.ADDED_AT).toBe("Added At");
  });

  test("並べ替えを選ぶ前は、一覧の初期の並びである追加日時順と表示されること", () => {
    renderFilter();

    expect(
      screen.getByTestId("admin-groups-template-sort-trigger"),
    ).toHaveTextContent("TEAM.TEMPLATE.SORT_BY_ADDED");
  });

  test("並べ替えの選択肢は追加日時順だけであること", async () => {
    renderFilter();

    await userEvent.click(
      screen.getByTestId("admin-groups-template-sort-trigger"),
    );

    const labels = (
      await screen.findAllByTestId("admin-groups-template-sort-field-option")
    ).map((el) => el.textContent?.trim());
    expect(labels).toEqual(["TEAM.TEMPLATE.SORT_BY_ADDED"]);
  });

  test("日時の列は追加日時の見出しで、テンプレートの更新日時ではなくチームに追加した日時を表示すること", () => {
    render(
      <GroupTemplatesTable
        items={[
          {
            id: "t1",
            name: "議事録作成",
            description: "",
            systemPrompt: "システムプロンプト",
            updatedAt: "2026-03-01T09:00:00",
            addedAt: "2026-01-15T18:30:00",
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

    expect(
      screen.getAllByText("TEAM.TEMPLATE.ADDED_AT").length,
    ).toBeGreaterThan(0);
    expect(
      screen.queryByText("TEAM.TEMPLATE.UPDATED_AT"),
    ).not.toBeInTheDocument();
    expect(screen.getByText("2026/01/15 18:30")).toBeInTheDocument();
    expect(screen.queryByText("2026/03/01 09:00")).not.toBeInTheDocument();
  });
});
