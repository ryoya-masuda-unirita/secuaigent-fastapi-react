import type { Execution } from '../api/types';
import type { FlowNode } from './model';

/** 閉じたことを覚えるキー（ブラウザごと。読めなくても、毎回出るだけ）。 */
export const GETTING_STARTED_HIDDEN_KEY = 'waha-editor-getting-started-hidden';
/** SecuAiGent から呼ばれたかを確かめる間隔。 */
export const EXECUTION_POLL_MS = 5000;
/** 試し用の VENDOR（質問をそのまま返す）。名前でも ID でも書ける。 */
const ECHO_VENDORS = new Set(['echo', '99']);

/**
 * 接続先を選ぶノード（チャットは生成AI、学習・削除・同期は埋め込み）が 1 つ以上あり、
 * どれも本物の接続先（Echo 以外）を選んでいるか。
 */
export function hasRealLlm(nodes: FlowNode[]): boolean {
  const target = nodes.some((node) => node.data.nodeType === 'embedding') ? 'embedding' : 'llm';
  const llms = nodes.filter((node) => node.data.nodeType === target);
  return (
    llms.length > 0 &&
    llms.every((node) => {
      const vendor = node.data.config.properties?.VENDOR ?? '';
      // `${…}` の参照は、展開すると Echo かもしれないため、選んだことにしない
      return vendor !== '' && !vendor.includes('${') && !ECHO_VENDORS.has(vendor.toLowerCase());
    })
  );
}

/**
 * 最近の呼び出しに、このワークフローが動いたもの（失敗の理由がない）があるか。
 * 末尾 * のサービス ID は、呼ばれたサービス ID が登録と違う（接尾辞が付く）ため、ワークフローの ID で見る。
 * 受け皿（*）で動いたものは、サービス ID を入れたことにならないため数えない。
 */
export function calledFromSecuAiGent(
  executions: Execution[],
  workflowId: string,
  serviceIds: string[],
): boolean {
  return executions.some(
    (run) =>
      run.workflowId === workflowId &&
      run.error === null &&
      (run.source === 'prefix' || (run.source === 'exact' && serviceIds.includes(run.serviceId))),
  );
}
