import type { Connection, Edge } from '@xyflow/react';
import type { FlowNode } from '../editor/model';
import { workflowKind } from '../editor/model';
import { planPortConnection } from '../editor/portGraph';
import { dataHandle, inputPorts, outputPorts, portId } from '../editor/ports';

interface Props {
  node: FlowNode;
  nodes: FlowNode[];
  edges: Edge[];
  onConnect: (connection: Connection) => unknown;
  onClear: (nodeId: string, input: string) => void;
}

function keyOf(edge: Pick<Edge, 'source' | 'sourceHandle'>) {
  return JSON.stringify([edge.source, edge.sourceHandle]);
}

export function NodeInputs({ node, nodes, edges, onConnect, onClear }: Props) {
  const kind = workflowKind(nodes);
  const incoming = edges.filter((edge) => edge.target === node.id && portId(edge.targetHandle) !== null);
  const ports = inputPorts(node.data.nodeType, kind);
  const inputs = [
    ...ports,
    ...incoming.flatMap((edge) => {
      const id = portId(edge.targetHandle)!;
      return ports.some((port) => port.id === id) ? [] : [{ id, label: id }];
    }),
  ];
  if (!inputs.length) return null;
  return (
    <fieldset className="space-y-3 border-b border-line px-5 pb-4">
      <legend className="mb-2 text-sm font-semibold">入力元</legend>
      {inputs.map((input) => {
        const selected = incoming.find((edge) => portId(edge.targetHandle) === input.id);
        const check = selected ? planPortConnection(nodes, edges, selected) : null;
        const choices = nodes.flatMap((source) => outputPorts(source.data.nodeType, kind).flatMap((port) => {
          const connection: Connection = {
            source: source.id, target: node.id,
            sourceHandle: dataHandle(port.id), targetHandle: dataHandle(input.id),
          };
          return planPortConnection(nodes, edges, connection).ok
            ? [{ connection, label: `${source.data.label} → ${port.label}` }] : [];
        }));
        const value = selected ? keyOf(selected) : '';
        return (
          <label key={input.id} className="block text-sm">
            {input.label}
            <select
              className="mt-1 block w-full rounded-md border border-line bg-surface p-2 text-fg"
              value={value}
              onChange={(event) => {
                if (event.target.value === '') onClear(node.id, input.id);
                else {
                  const choice = choices.find(({ connection }) => keyOf(connection) === event.target.value);
                  if (choice) onConnect(choice.connection);
                }
              }}
            >
              <option value="">使わない</option>
              {selected && check && !check.ok && (
                <option value={value} disabled>無効な入力元: {nodes.find((source) => source.id === selected.source)?.data.label ?? selected.source} → {portId(selected.sourceHandle)}</option>
              )}
              {choices.map(({ connection, label }) => (
                <option key={keyOf(connection)} value={keyOf(connection)}>{label}</option>
              ))}
            </select>
            {check && !check.ok && <span role="alert" className="mt-1 block text-xs">{check.reason}</span>}
          </label>
        );
      })}
    </fieldset>
  );
}
