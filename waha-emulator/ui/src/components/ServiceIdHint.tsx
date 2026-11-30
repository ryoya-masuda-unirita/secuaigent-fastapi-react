import type { WorkflowKind } from '../api/types';
import { SERVICE_ID_FORMS, SERVICE_ID_PLACES, serviceIdHintFor } from '../editor/serviceIdGuide';
import { InfoIcon } from './icons';

/** サービス ID の欄の下に出す、SecuAiGent の入れ場所と、サービス ID の書き方の説明。 */
export function ServiceIdHint({ kind = 'chat' }: { kind?: WorkflowKind }) {
  const column = SERVICE_ID_PLACES.find((place) => place.kind === kind)?.column;
  return (
    <span className="mt-1.5 flex gap-1.5 rounded-lg bg-subtle px-2.5 py-2 text-xs leading-relaxed font-normal text-muted">
      <InfoIcon size={13} className="mt-0.5 shrink-0 text-primary" />
      <span>
        {serviceIdHintFor(kind)}（クラウドの DB では{' '}
        <code className="font-mono text-[11px] text-fg">{column}</code>
        ）。同じ値がないと、呼ばれたときに失敗します（受け皿 * があるチャットは、受け皿で動きます）
        <span aria-label="サービス ID の書き方" className="mt-1 block">
          {SERVICE_ID_FORMS.map((item) => (
            <span key={item.form} className="block">
              <code className="font-mono text-[11px] text-fg">{item.form}</code>: {item.text}
            </span>
          ))}
        </span>
      </span>
    </span>
  );
}
