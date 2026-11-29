import { act, render } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import type { Message } from "@/types/chat/message.type";
import { ChatMessageList } from "./chat-message-list";

const SCROLL_HEIGHT = 1000;
const READING_POSITION = 120;

function makeMessage(id: string, overrides: Partial<Message> = {}): Message {
  return {
    id,
    messageId: id,
    role: "assistant",
    status: "OK",
    question: `質問${id}`,
    answer: `回答${id}`,
    context: "",
    isRated: false,
    ...overrides,
  };
}

const BASE: Message[] = [makeMessage("m1"), makeMessage("m2")];

function renderList(messages: Message[], isLoading = false) {
  const queryClient = new QueryClient();
  const ui = (list: Message[], loading: boolean) => (
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>
        <ChatMessageList messages={list} isLoading={loading} />
      </MemoryRouter>
    </QueryClientProvider>
  );
  const result = render(ui(messages, isLoading));
  const container = result.container.querySelector(
    ".chat-page-messages",
  ) as HTMLDivElement;
  Object.defineProperty(container, "scrollHeight", {
    configurable: true,
    value: SCROLL_HEIGHT,
  });
  return {
    container,
    rerender: (list: Message[], loading = false) =>
      result.rerender(ui(list, loading)),
  };
}

/** 初期スクロールを流したあと、読んでいる位置へ戻す */
function settleAtReadingPosition(container: HTMLDivElement) {
  act(() => vi.runAllTimers());
  container.scrollTop = READING_POSITION;
}

beforeEach(() => {
  vi.useFakeTimers();
});

afterEach(() => {
  vi.useRealTimers();
});

describe("ChatMessageList のスクロール（NAW-1459）", () => {
  test("rating a middle answer keeps the reading position", () => {
    // 評価で配列が作り直されても、読んでいる位置が動かないこと
    const { container, rerender } = renderList(BASE);
    settleAtReadingPosition(container);
    rerender([{ ...BASE[0], isRated: true, rating: "GOOD" }, { ...BASE[1] }]);
    act(() => vi.runAllTimers());
    expect(container.scrollTop).toBe(READING_POSITION);
  });

  test("rating the last answer keeps the reading position", () => {
    // 最後の回答を評価しても、読んでいる位置が動かないこと
    const { container, rerender } = renderList(BASE);
    settleAtReadingPosition(container);
    rerender([{ ...BASE[0] }, { ...BASE[1], isRated: true, rating: "BAD" }]);
    act(() => vi.runAllTimers());
    expect(container.scrollTop).toBe(READING_POSITION);
  });

  test("adding a message scrolls to bottom", () => {
    // メッセージが増えたら最下部へスクロールすること
    const { container, rerender } = renderList(BASE);
    settleAtReadingPosition(container);
    rerender([...BASE, makeMessage("m3", { status: "PENDING", answer: "" })]);
    act(() => vi.runAllTimers());
    expect(container.scrollTop).toBe(SCROLL_HEIGHT);
  });

  test("growing answer scrolls to bottom", () => {
    // 末尾の回答が伸びたら最下部へスクロールすること
    const { container, rerender } = renderList(BASE);
    settleAtReadingPosition(container);
    rerender([BASE[0], { ...BASE[1], answer: `${BASE[1].answer}続き` }]);
    act(() => vi.runAllTimers());
    expect(container.scrollTop).toBe(SCROLL_HEIGHT);
  });

  test("growing reasoning or status change scrolls to bottom", () => {
    // 末尾の推論が伸びた・状態が変わったら最下部へスクロールすること
    const { container, rerender } = renderList(BASE);
    settleAtReadingPosition(container);
    rerender([
      BASE[0],
      {
        ...BASE[1],
        reasoning: { sections: [{ summary: "要約", detail: "詳細" }] },
      },
    ]);
    act(() => vi.runAllTimers());
    expect(container.scrollTop).toBe(SCROLL_HEIGHT);

    container.scrollTop = READING_POSITION;
    rerender([
      BASE[0],
      {
        ...BASE[1],
        status: "ERROR",
        reasoning: { sections: [{ summary: "要約", detail: "詳細" }] },
      },
    ]);
    act(() => vi.runAllTimers());
    expect(container.scrollTop).toBe(SCROLL_HEIGHT);
  });

  test("switching to another room with same length scrolls to bottom", () => {
    // 件数が同じでも末尾の ID が違う（別ルーム・版の切り替え）なら最下部へスクロールすること
    const { container, rerender } = renderList(BASE);
    settleAtReadingPosition(container);
    rerender([makeMessage("x1"), makeMessage("x2")]);
    act(() => vi.runAllTimers());
    expect(container.scrollTop).toBe(SCROLL_HEIGHT);
  });

  test("loading change scrolls to bottom", () => {
    // 読み込み中かが変わったら最下部へスクロールすること
    const { container, rerender } = renderList(BASE);
    settleAtReadingPosition(container);
    rerender(BASE, true);
    act(() => vi.runAllTimers());
    expect(container.scrollTop).toBe(SCROLL_HEIGHT);
  });
});
