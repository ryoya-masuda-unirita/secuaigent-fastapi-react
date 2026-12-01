import { portId } from './editor/ports';
import { ReactFlowProvider, useReactFlow } from '@xyflow/react';
import { useCallback, useEffect, useState } from 'react';

import { Canvas } from './components/Canvas';
import { GettingStarted } from './components/GettingStarted';
import { Palette } from './components/Palette';
import { PropertyPanel } from './components/PropertyPanel';
import { RunPanel } from './components/RunPanel';
import { ServiceIdDialog } from './components/ServiceIdDialog';
import { Toasts } from './components/Toasts';
import { TopBar } from './components/TopBar';
import { Welcome } from './components/Welcome';
import { NewWorkflowDialog, WorkflowPicker } from './components/WorkflowPicker';
import type { NodeType } from './api/types';
import { useEditor } from './editor/useEditor';
import { type FlowNode, runInputReceivers, workflowKind } from './editor/model';
import { useTheme } from './theme';

const DISCARD_CONFIRMATION = '未保存の変更があります。破棄して移動しますか？';
/** クリックでノードを足すとき、キャンバスの中ほどから、少しずつずらす（重ならないように）。 */
const CLICK_ADD_STEP = 28;
const FOCUS_ZOOM = 1;
const FIT_PADDING = 0.25;
/** パネルの描き直しを待ってから、全体表示する。 */
const FIT_DELAY_MS = 60;

function Editor() {
  const editor = useEditor();
  const { theme, toggle } = useTheme();
  const flow = useReactFlow<FlowNode>();
  const [runOpen, setRunOpen] = useState(false);
  const [creating, setCreating] = useState(false);
  /** サービス ID を調べるダイアログ（null は閉じている。空文字は、何も調べずに開く）。 */
  const [inspecting, setInspecting] = useState<string | null>(null);
  const [clickCount, setClickCount] = useState(0);
  const { dirty, openId } = editor;

  // 未保存の変更を、移動の前に確かめる
  const confirmDiscard = useCallback(() => !dirty || window.confirm(DISCARD_CONFIRMATION), [dirty]);

  useEffect(() => {
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [dirty]);

  useEffect(() => {
    // Ctrl/Cmd + S で保存する
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key === 's') {
        event.preventDefault();
        void editor.save();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [editor]);

  // 試し実行のパネルを開け閉めすると、キャンバスの高さが変わるため、全体が見えるように合わせ直す
  useEffect(() => {
    if (!openId) return;
    const timer = window.setTimeout(
      () => void flow.fitView({ padding: FIT_PADDING, maxZoom: FOCUS_ZOOM, duration: 200 }),
      FIT_DELAY_MS,
    );
    return () => window.clearTimeout(timer);
  }, [runOpen, openId, flow]);

  /** パレットのクリックで、見えているキャンバスの中ほどに足す。 */
  const addFromPalette = (type: NodeType) => {
    const pane = document.querySelector('[data-testid="canvas"]')?.getBoundingClientRect();
    const offset = (clickCount % 6) * CLICK_ADD_STEP;
    const center = pane
      ? flow.screenToFlowPosition({
          x: pane.left + pane.width / 2 + offset,
          y: pane.top + pane.height / 2 + offset,
        })
      : { x: offset, y: offset };
    setClickCount((value) => value + 1);
    editor.addNodeAt(type, center);
  };

  /** ノードを選び、キャンバスで見えるところに移す（通知の「場所を表示」・試し実行の記録から）。 */
  const showNode = (id: string) => {
    editor.selectNode(id);
    void flow.fitView({ nodes: [{ id }], maxZoom: FOCUS_ZOOM, duration: 300 });
  };

  const picker = (
    <WorkflowPicker
      workflows={editor.workflows}
      openId={openId}
      onSelect={(id) => confirmDiscard() && void editor.open(id)}
      onDelete={(id) => void editor.remove(id)}
      onCreate={() => confirmDiscard() && setCreating(true)}
    />
  );

  return (
    <div className="flex h-full flex-col bg-app text-fg">
      <TopBar
        picker={picker}
        opened={openId !== null}
        name={editor.name}
        serviceIds={editor.serviceIds}
        dirty={dirty}
        isNew={editor.isNew}
        busy={editor.busy}
        runOpen={runOpen}
        theme={theme}
        onNameChange={editor.setName}
        onServiceIdsChange={editor.setServiceIds}
        onValidate={() => void editor.validate()}
        onSave={() => void editor.save()}
        onToggleRun={() => setRunOpen((value) => !value)}
        onToggleTheme={toggle}
        onInspectServiceId={(serviceId) => setInspecting(serviceId ?? '')}
      />
      {openId ? (
        <div className="flex min-h-0 flex-1">
          <Palette onAdd={addFromPalette} />
          <div className="flex min-w-0 flex-1 flex-col">
            <main className="relative min-h-0 flex-1">
              {/* 全体表示でノードは縦の中ほどに来るため、重ならないよう左下に置く */}
              <div className="pointer-events-none absolute bottom-3 left-3 z-10">
                <GettingStarted
                  key={openId}
                  workflowId={openId}
                  nodes={editor.nodes}
                  serviceIds={editor.serviceIds}
                  dirty={dirty}
                  isNew={editor.isNew}
                  ranOk={editor.runResult !== null && editor.runResult.error === null}
                  onShowServiceId={(serviceId) => setInspecting(serviceId)}
                  compact={runOpen}
                />
              </div>
              <Canvas
                graphId={openId}
                nodes={editor.nodes}
                edges={editor.edges.filter((edge) => portId(edge.targetHandle) === null)}
                colorMode={theme}
                showMinimap={!runOpen}
                statuses={editor.statuses}
                errorNodeIds={editor.errorNodeIds}
                onNodesChange={editor.onNodesChange}
                onEdgesChange={editor.onEdgesChange}
                onConnect={editor.connect}
                onDeleteNode={editor.deleteNode}
                onDeleteEdge={editor.deleteEdge}
                onAddNode={editor.addNodeAt}
                onAddAfter={editor.addAfter}
                onInsertNode={editor.insertNode}
              />
            </main>
            {runOpen && (
              <RunPanel
                key={openId}
                kind={workflowKind(editor.nodes)}
                serviceIds={editor.serviceIds}
                dirty={dirty}
                running={editor.running}
                result={editor.runResult}
                error={editor.runError}
                receivers={runInputReceivers(editor.nodes, editor.edges)}
                onRun={(input) => void editor.run(input)}
                onClose={() => setRunOpen(false)}
                onSelectNode={showNode}
              />
            )}
          </div>
          {editor.selectedNode && (
            <PropertyPanel
              // ノードを替えたら作り直す（API キーの入れ方など、欄の中の状態を前のノードから引き継がない）
              key={editor.selectedNode.id}
              node={editor.selectedNode}
              nodes={editor.nodes}
              edges={editor.edges}
              catalog={editor.catalog}
              onLabelChange={editor.updateNodeLabel}
              onConfigChange={editor.updateNodeConfig}
              onConnectInput={editor.connect}
              onClearInput={editor.clearInput}
              onDelete={editor.deleteNode}
              onClose={() => editor.selectNode(null)}
            />
          )}
        </div>
      ) : (
        <main className="min-h-0 flex-1">
          <Welcome
            workflows={editor.workflows}
            onSelect={(id) => void editor.open(id)}
            onDelete={(id) => void editor.remove(id)}
            onCreate={() => setCreating(true)}
            onInspectServiceId={() => setInspecting('')}
          />
        </main>
      )}
      {creating && (
        <NewWorkflowDialog
          onCreate={(id, name, ids, template) => editor.createNew(id, name, ids, template)}
          onClose={() => setCreating(false)}
        />
      )}
      {inspecting !== null && (
        <ServiceIdDialog initialServiceId={inspecting} onClose={() => setInspecting(null)} />
      )}
      <Toasts toasts={editor.toasts} onDismiss={editor.dismissToast} onShowNode={showNode} />
    </div>
  );
}

export function App() {
  return (
    <ReactFlowProvider>
      <Editor />
    </ReactFlowProvider>
  );
}
