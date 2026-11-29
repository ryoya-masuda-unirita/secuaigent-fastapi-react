import { create } from 'zustand';
import { isCreditQuotaExceededError } from '@/lib/chat/credit-quota';

/**
 * チャットの送信がワークスペースのクレジット上限で拒否されたことを、チャット入力欄の上に知らせるための状態
 * （移植元 CreditQuotaNoticeService）。上限は請求期間が変わるまで続くため、次の送信が受け付けられるまで出し続ける
 * （ルームを切り替えても消さない）。
 */
interface CreditQuotaNoticeStore {
  exceeded: boolean;
  /** 失敗がクレジット上限での拒否ならお知らせを出し、true を返す */
  showIfExceeded: (error: unknown) => boolean;
  /** 送信が受け付けられたとき */
  clear: () => void;
}

export const useCreditQuotaNoticeStore = create<CreditQuotaNoticeStore>((set) => ({
  exceeded: false,
  showIfExceeded: (error) => {
    if (!isCreditQuotaExceededError(error)) return false;
    set({ exceeded: true });
    return true;
  },
  clear: () => set({ exceeded: false }),
}));
