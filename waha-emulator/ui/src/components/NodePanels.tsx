import { StartPanel } from './StartPanel';
import { LlmPanel } from './LlmPanel';
import { RetrievalPanel } from './RetrievalPanel';
import { BranchPanel } from './BranchPanel';
import { EmbeddingPanel } from './EmbeddingPanel';
import { EndPanel } from './EndPanel';
import type { NodePanelProps } from './panelTypes';

export function NodePanels(props: NodePanelProps) {
  switch (props.node.data.nodeType) {
    case 'start': return <StartPanel {...props} />;
    case 'llm': return <LlmPanel {...props} />;
    case 'retrieval': return <RetrievalPanel {...props} />;
    case 'branch': return <BranchPanel {...props} />;
    case 'embedding': return <EmbeddingPanel {...props} />;
    case 'end': return <EndPanel {...props} />;
  }
}
