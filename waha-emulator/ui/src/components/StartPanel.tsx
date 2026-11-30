import { NODE_OUTPUTS, OPERATION_NAMES, START_EMBEDDING_OUTPUTS, workflowKind } from '../editor/model';
import { IoList, Section } from './PropertyPanelParts';
import type { NodePanelProps } from './panelTypes';

export function StartPanel(props: NodePanelProps) {
  const { node, nodes } = props;
  const kind = workflowKind(nodes);
  const outputs = NODE_OUTPUTS[node.data.nodeType];
  return (
    <>
      <Section title="入力">
        <p className="text-xs text-muted">
          {kind === 'chat'
            ? 'SecuAiGent（server-local）からのチャットの呼び出しで、下の 4 つが渡されます。設定はありません。'
            : `SecuAiGent（server-local）からの${OPERATION_NAMES[kind]}の呼び出しで、下のものが渡されます。設定はありません。`}
        </p>
      </Section>
      <Section title="出力">
        <IoList
          items={kind === 'chat' ? outputs : START_EMBEDDING_OUTPUTS}
          label="出力の一覧"
        />
      </Section>
    </>
  );
}
