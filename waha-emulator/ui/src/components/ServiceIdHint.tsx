import { CHAT_SERVICE_ID_HINT } from '../editor/serviceIdGuide';
import { InfoIcon } from './icons';

/** サービス ID の欄の下に出す、SecuAiGent の入れ場所の説明。 */
export function ServiceIdHint() {
  return (
    <span className="mt-1.5 flex gap-1.5 rounded-lg bg-subtle px-2.5 py-2 text-xs leading-relaxed font-normal text-muted">
      <InfoIcon size={13} className="mt-0.5 shrink-0 text-primary" />
      <span>
        {CHAT_SERVICE_ID_HINT}（クラウドの DB では{' '}
        <code className="font-mono text-[11px] text-fg">assistants_endpoints.model</code>
        ）。同じ値がないと、エラーにならず既定のワークフローで動きます
      </span>
    </span>
  );
}
