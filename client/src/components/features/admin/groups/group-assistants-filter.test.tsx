import { describe, expect, test, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { http, HttpResponse } from "msw";
import { MemoryRouter } from "react-router-dom";
import { API_PATHS } from "@/lib/constants/api-paths";
import { mockPath } from "@/mocks/utils";
import { server } from "@/test/setup";
import { FILTER_COMMON_PROPS, openSortFieldLabels } from "@/test/sort-menu";
import { GroupAssistantsFilter } from "./group-assistants-filter";

/**
 * 絞り込みを描画する。
 *
 * Returns
 * -------
 * { onFilterChange, user }
 *     絞り込みの変更を受けるモックと、操作用の userEvent
 */
function renderFilter() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  const onFilterChange = vi.fn();
  render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>
        <GroupAssistantsFilter
          pageIndex={0}
          totalPages={1}
          countDisplay=""
          onPageIndexChange={vi.fn()}
          onFilterChange={onFilterChange}
        />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return { onFilterChange, user: userEvent.setup() };
}

describe("グループのアシスタント一覧の絞り込み", () => {
  test("接続サーバーの絞り込みを「×」で外すと、絞り込みなしを通知すること（#584）", async () => {
    const { onFilterChange, user } = renderFilter();

    await user.click(screen.getByText("TEAM.ASSISTANT.ALL_SERVERS"));
    await user.click(
      await screen.findByRole("option", {
        name: "TEAM.ASSISTANT.SERVER_LOCAL",
      }),
    );
    expect(onFilterChange).toHaveBeenLastCalledWith(
      expect.objectContaining({ typeFilter: "SECURE" }),
    );

    await user.click(
      screen.getAllByRole("button", { name: "COMMON.CLEAR" })[0],
    );

    expect(onFilterChange).toHaveBeenLastCalledWith(
      expect.objectContaining({ typeFilter: "" }),
    );
  });

  test("カテゴリの絞り込みを「×」で外すと、絞り込みなしを通知すること（#584）", async () => {
    server.use(
      http.get(mockPath(API_PATHS.ADMIN.ASSISTANT_CATEGORIES.LIST), () =>
        HttpResponse.json([{ id: "cat-1", name: "法務" }]),
      ),
    );
    const { onFilterChange, user } = renderFilter();

    await user.click(screen.getByText("TEAM.ASSISTANT.ALL_CATEGORIES"));
    await user.click(await screen.findByRole("option", { name: "法務" }));
    expect(onFilterChange).toHaveBeenLastCalledWith(
      expect.objectContaining({ categoryFilter: "cat-1" }),
    );

    await user.click(
      screen.getAllByRole("button", { name: "COMMON.CLEAR" })[1],
    );

    expect(onFilterChange).toHaveBeenLastCalledWith(
      expect.objectContaining({ categoryFilter: "" }),
    );
  });

  // NAW-1484: 名前は照合順序で読みの順に並ばないため、並べ替えの選択肢から名前系を外した
  test("チーム詳細のアシスタントの並べ替えにアシスタント表示名順・カテゴリ順がなく、追加日時・接続サーバーを選べること", async () => {
    expect(
      await openSortFieldLabels(<GroupAssistantsFilter {...FILTER_COMMON_PROPS} />),
    ).toEqual(["TEAM.ASSISTANT.SORT_BY_ADDED", "TEAM.ASSISTANT.SORT_BY_SERVER"]);
  });
});
