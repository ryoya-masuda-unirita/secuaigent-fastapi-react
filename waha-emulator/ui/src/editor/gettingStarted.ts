import type { Execution } from '../api/types';
import type { FlowNode } from './model';

/** 閉じたことを覚えるキー（ブラウザごと。読めなくても、毎回出るだけ）。 */
export const GETTING_STARTED_HIDDEN_KEY = 'waha-editor-getting-started-hidden';
/** SecuAiGent から呼ばれたかを確かめる間隔。 */
export const EXECUTION_POLL_MS = 5000;
/** 試し用の VENDOR（質問をそのまま返す）。名前でも ID でも書ける。 */
const ECHO_VENDORS = new Set(['echo', '99']);

/** 生成AI ノードが 1 つ以上あり、どれも本物の LLM（Echo 以外）を選んでいるか。 */
export function hasRealLlm(nodes: FlowNode[]): boolean {
  const llms = nodes.filter((node) => node.data.nodeType === 'llm');
  return (
    llms.length > 0 &&
    llms.every((node) => {
      const vendor = node.data.config.properties?.VENDOR ?? '';
      // `${…}` の参照は、展開すると Echo かもしれないため、選んだことにしない
      return vendor !== '' && !vendor.includes('${') && !ECHO_VENDORS.has(vendor.toLowerCase());
    })
  );
}

/** 最近の呼び出しに、このワークフローがエディターの定義として呼ばれたものがあるか。 */
export function calledFromSecuAiGent(
  executions: Execution[],
  workflowId: string,
  serviceIds: string[],
): boolean {
  return executions.some(
    (run) =>
      run.source === 'editor' &&
      run.workflowId === workflowId &&
      serviceIds.includes(run.serviceId),
  );
}
