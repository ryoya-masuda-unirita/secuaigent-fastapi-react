import type { Connection, Edge, OnEdgesChange, OnNodesChange } from '@xyflow/react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import * as api from '../api/client';
import { ApiError } from '../api/client';
import {
  type GraphData,
  type NodeConfig,
  type NodeType,
  type Position,
  type PropertyCatalog,
  type RunInput,
  type RunResult,
  type WorkflowSummary,
} from '../api/types';
import type { NodeStatus } from './context';
import { planPortConnection } from './portGraph';
import { portId } from './ports';
import {
  START_UNDELETABLE_REASON,
  addConnected,
  addNode,
  canAddNode,
  fromFlow,
  insertOnEdge,
  isDirty,
  newGraph,
  nodeIdsInMessage,
  normalize,
  planConnection,
  removeNodes,
  toFlow,
  type FlowNode,
  type TemplateId,
} from './model';

export type ToastKind = 'success' | 'error' | 'info';
export interface ToastAction {
  label: string;
  onClick: () => void;
}
export interface Toast {
  id: number;
  kind: ToastKind;
  text: string;
  /** エラーで問題のあるノード（「場所を表示」で、そのノードに移る）。 */
  nodeIds?: string[];
  actions?: ToastAction[];
  persistent?: boolean;
}
export type Busy = 'idle' | 'validating' | 'saving';
export type Rejection = { ok: false; reason: string };

const SAVED_TEXT = '保存しました';
const VALID_TEXT = '検証しました。問題ありません';
const REPLACED_TEXT = '前の線を、新しい線に置き換えました';
const RUN_FAILED_TEXT = '試し実行に失敗しました';
const REVISION_CONFLICT_CODE = 'revision_conflict';

/** 競合した編集を、秘密の伏せ字を維持したJSONとして端末へ退避する。 */
function downloadBackup(graph: GraphData): void {
  const blob = new Blob([JSON.stringify(graph, null, 2)], { type: 'application/json' });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = `${graph.id}-conflict-backup.json`;
  anchor.click();
  URL.revokeObjectURL(url);
}

function errorText(error: unknown): string {
  return error instanceof ApiError ? error.message : '予期しないエラーが起きました';
}

/** 新しく作る Echo ノードの接続値を、エミュレーターのカタログから入れる。 */
function initializeEcho(
  type: NodeType,
  config: NodeConfig,
  catalog: PropertyCatalog | null,
): NodeConfig {
  if (config.properties?.VENDOR !== 'Echo') return config;
  const vendors = type === 'llm' ? catalog?.vendors?.generativeAi : catalog?.vendors?.embedding;
  const echo = vendors?.find((vendor) => vendor.name === 'Echo');
  if (!echo) return config;
  return { ...config, properties: { ...config.properties, ...echo.fixed } };
}

/** 試し実行の記録から、ノードごとの状態を作る（失敗した記録があれば、そのノードを失敗にする）。 */
function statusesOf(result: RunResult): Record<string, NodeStatus> {
  const statuses: Record<string, NodeStatus> = {};
  for (const step of result.steps) {
    statuses[step.nodeId] = step.error ? 'error' : 'success';
  }
  return statuses;
}

/** ワークフローの一覧と、開いている定義の編集状態。サーバーとのやり取りもここに集める。 */
export function useEditor() {
  const [workflows, setWorkflows] = useState<WorkflowSummary[]>([]);
  const [catalog, setCatalog] = useState<PropertyCatalog | null>(null);
  const [saved, setSaved] = useState<GraphData | null>(null);
  const [isNew, setIsNew] = useState(false);
  const [needsMigration, setNeedsMigration] = useState(false);
  const [name, setName] = useState('');
  const [serviceIds, setServiceIds] = useState<string[]>([]);
  const [nodes, setNodes] = useState<FlowNode[]>([]);
  const [edges, setEdges] = useState<Edge[]>([]);
  const [toasts, setToasts] = useState<Toast[]>([]);
  const [errorNodeIds, setErrorNodeIds] = useState<ReadonlySet<string>>(new Set());
  const [busy, setBusy] = useState<Busy>('idle');
  const [running, setRunning] = useState(false);
  const [runResult, setRunResult] = useState<RunResult | null>(null);
  const [runError, setRunError] = useState<string | null>(null);
  // 再描画の前に続けて呼ばれても、二重に送らないよう、state とは別に持つ
  const busyRef = useRef<Busy>('idle');
  const toastSeq = useRef(0);
  // ワークフローを開く・作る操作の応答順が逆転しても、最後の操作だけを反映する
  const navigationGeneration = useRef(0);
  // 非同期の処理の終わりで、最新のノードを読むため（メッセージのノード名を引く）
  const nodesRef = useRef<FlowNode[]>([]);
  useEffect(() => {
    nodesRef.current = nodes;
  }, [nodes]);

  const notify = useCallback((
    kind: ToastKind,
    text: string,
    nodeIds?: string[],
    actions?: ToastAction[],
    persistent = false,
  ) => {
    toastSeq.current += 1;
    const toast: Toast = { id: toastSeq.current, kind, text, nodeIds, actions, persistent };
    setToasts((previous) => [...previous, toast]);
  }, []);
  const dismissToast = useCallback((id: number) => {
    setToasts((previous) => previous.filter((toast) => toast.id !== id));
  }, []);

  const beginNavigation = useCallback(() => {
    navigationGeneration.current += 1;
    return navigationGeneration.current;
  }, []);
  const isCurrentNavigation = useCallback(
    (generation: number) => navigationGeneration.current === generation,
    [],
  );
  useEffect(
    () => () => {
      // アンマウント後に完了した通信も、画面の状態を変えない
      navigationGeneration.current += 1;
    },
    [],
  );

  /** エラーを知らせ、メッセージにノードの名前があれば、そのノードを赤く光らせる。 */
  const fail = useCallback(
    (error: unknown) => {
      const text = errorText(error);
      const ids = nodeIdsInMessage(nodesRef.current, text);
      setErrorNodeIds(new Set(ids));
      if (ids.length > 0 && text.includes('は平文です')) {
        setNodes((previous) =>
          previous.map((node) => ({ ...node, selected: node.id === ids[0] })),
        );
      }
      notify('error', text, ids.length > 0 ? ids : undefined);
    },
    [notify],
  );

  const begin = useCallback((kind: Exclude<Busy, 'idle'>) => {
    if (busyRef.current !== 'idle') return false;
    busyRef.current = kind;
    setBusy(kind);
    return true;
  }, []);
  const end = useCallback(() => {
    busyRef.current = 'idle';
    setBusy('idle');
  }, []);

  const current = useMemo<GraphData | null>(
    () => (saved ? fromFlow({
      id: saved.id,
      version: saved.version,
      revision: saved.revision,
      name,
      serviceIds,
    }, nodes, edges) : null),
    [saved, name, serviceIds, nodes, edges],
  );
  const dirty =
    saved !== null && current !== null && (isNew || needsMigration || isDirty(saved, current));
  const selectedNode = nodes.find((node) => node.selected) ?? null;

  const refreshList = useCallback(async () => {
    try {
      setWorkflows(await api.listWorkflows());
    } catch (error) {
      fail(error);
    }
  }, [fail]);

  // 起動時の取得。結果は、非同期の戻りで反映する（effect の中で同期的に状態を変えない）
  useEffect(() => {
    api.listWorkflows().then(setWorkflows).catch(fail);
    api.getPropertyCatalog().then(setCatalog).catch(fail);
  }, [fail]);

  const resetRun = useCallback(() => {
    setRunResult(null);
    setRunError(null);
  }, []);

  const apply = useCallback(
    (graph: GraphData, fresh: boolean, keepSelectedId?: string) => {
      const flow = toFlow(graph);
      setSaved(normalize(graph));
      setIsNew(fresh);
      setNeedsMigration(false);
      setName(graph.name);
      setServiceIds(graph.serviceIds);
      setNodes(flow.nodes.map((n) => ({ ...n, selected: n.id === keepSelectedId })));
      setEdges(flow.edges);
      setErrorNodeIds(new Set());
    },
    [],
  );

  const close = useCallback(() => {
    beginNavigation();
    setSaved(null);
    setIsNew(false);
    setNodes([]);
    setEdges([]);
    setErrorNodeIds(new Set());
    resetRun();
  }, [beginNavigation, resetRun]);

  const open = useCallback(
    async (id: string) => {
      const generation = beginNavigation();
      try {
        const loaded = await api.getWorkflow(id);
        if (!isCurrentNavigation(generation)) return;
        const migrated = loaded.version < 5 ? await api.migrateWorkflow(loaded) : loaded;
        if (!isCurrentNavigation(generation)) return;
        resetRun();
        apply(migrated, false);
        setNeedsMigration(loaded.version < 5);
      } catch (error) {
        if (isCurrentNavigation(generation)) fail(error);
      }
    },
    [apply, beginNavigation, fail, isCurrentNavigation, resetRun],
  );

  const createNew = useCallback(
    async (id: string, workflowName: string, ids: string[], template: TemplateId = 'chat') => {
      const generation = beginNavigation();
      const graph = newGraph(id, workflowName, ids, template);
      try {
        const migrated = await api.migrateWorkflow(normalize({
          ...graph,
          nodes: graph.nodes.map((node) => ({
            ...node,
            config: initializeEcho(node.type, node.config ?? {}, catalog),
          })),
        }));
        if (!isCurrentNavigation(generation)) return;
        resetRun();
        apply(migrated, true);
      } catch (error) {
        if (isCurrentNavigation(generation)) fail(error);
      }
    },
    [apply, beginNavigation, catalog, resetRun, fail, isCurrentNavigation],
  );

  const remove = useCallback(
    async (id: string) => {
      const generation = beginNavigation();
      try {
        await api.deleteWorkflow(id);
        if (saved?.id === id && isCurrentNavigation(generation)) {
          close();
        }
        await refreshList();
        notify('success', 'ワークフローを削除しました');
      } catch (error) {
        fail(error);
      }
    },
    [saved, beginNavigation, close, refreshList, notify, fail, isCurrentNavigation],
  );

  const validate = useCallback(async () => {
    if (!current || !begin('validating')) return;
    try {
      await api.validateWorkflow(current);
      setErrorNodeIds(new Set());
      notify('success', VALID_TEXT);
    } catch (error) {
      fail(error);
    } finally {
      end();
    }
  }, [current, begin, end, notify, fail]);

  /** 保存する。成功したら true。 */
  const save = useCallback(async (): Promise<boolean> => {
    if (!current || !saved || !begin('saving')) return false;
    try {
      await api.validateWorkflow(current);
      const result = isNew
        ? await api.createWorkflow(current)
        : await api.updateWorkflow(saved.id, current);
      apply(result, false, selectedNode?.id);
      await refreshList();
      notify('success', SAVED_TEXT);
      return true;
    } catch (error) {
      if (
        error instanceof ApiError &&
        error.status === 409 &&
        error.code === REVISION_CONFLICT_CODE
      ) {
        const backup = current;
        notify(
          'error',
          error.message,
          undefined,
          [
            { label: '編集内容をJSONに退避', onClick: () => downloadBackup(backup) },
            { label: '最新を読み込む', onClick: () => void open(saved.id) },
          ],
          true,
        );
      } else {
        fail(error);
      }
      return false;
    } finally {
      end();
    }
  }, [current, saved, isNew, selectedNode, apply, refreshList, begin, end, notify, fail, open]);

  /** 試し実行する。未保存の変更があれば、先に保存する（動くのは、保存したもの）。 */
  const run = useCallback(
    async (input: RunInput) => {
      if (!saved || running) return;
      if (dirty && !(await save())) return;
      setRunning(true);
      setRunError(null);
      setRunResult(null);
      try {
        const result = await api.runWorkflow(saved.id, input);
        setRunResult(result);
        if (result.error) {
          const ids = result.steps.filter((s) => s.error).map((s) => s.nodeId);
          setErrorNodeIds(new Set(ids));
          notify('error', result.error, ids.length > 0 ? ids : undefined);
        } else {
          setErrorNodeIds(new Set());
        }
      } catch (error) {
        const text = error instanceof ApiError ? error.message : RUN_FAILED_TEXT;
        setRunError(text);
        notify('error', text);
      } finally {
        setRunning(false);
      }
    },
    [saved, running, dirty, save, notify],
  );

  const statuses = useMemo<Record<string, NodeStatus>>(() => {
    if (running) return Object.fromEntries(nodes.map((n) => [n.id, 'running' as const]));
    return runResult ? statusesOf(runResult) : {};
  }, [running, runResult, nodes]);

  const onNodesChange = useCallback<OnNodesChange<FlowNode>>(
    (changes) => setNodes((previous) => changes.applyTo(previous)),
    [],
  );
  const onEdgesChange = useCallback<OnEdgesChange>(
    (changes) => setEdges((previous) => changes.applyTo(previous)),
    [],
  );

  /** 線を引く。置き換えたら知らせる。引けなければ、理由を返す（引こうとした場所に出す）。 */
  const connect = useCallback(
    (connection: Connection): Rejection | null => {
      const dataConnection = portId(connection.sourceHandle) !== null || portId(connection.targetHandle) !== null;
      const plan = dataConnection
        ? planPortConnection(nodes, edges, connection)
        : planConnection(nodes, edges, connection);
      if (!plan.ok) return plan;
      setEdges(plan.edges);
      if (!dataConnection && plan.replaced.length > 0) notify('info', REPLACED_TEXT);
      return null;
    },
    [nodes, edges, notify],
  );

  const deleteNode = useCallback(
    (id: string) => {
      const result = removeNodes(nodes, edges, [id]);
      if (result.blocked) {
        notify('info', START_UNDELETABLE_REASON);
        return;
      }
      setNodes(result.nodes);
      setEdges(result.edges);
    },
    [nodes, edges, notify],
  );

  const deleteEdge = useCallback((id: string) => {
    setEdges((previous) => previous.filter((edge) => edge.id !== id));
  }, []);

  const clearInput = useCallback((id: string, input: string) => {
    setEdges((previous) => previous.filter((edge) => edge.target !== id || portId(edge.targetHandle) !== input));
  }, []);

  /** 足したノードを選び、右のパネルで、すぐ設定できるようにする。 */
  const placeSelected = useCallback(
    (next: FlowNode[], added: FlowNode) => {
      const config = initializeEcho(added.data.nodeType, added.data.config, catalog);
      setNodes([
        ...next.filter((n) => n.id !== added.id).map((n) => ({ ...n, selected: false })),
        { ...added, data: { ...added.data, config }, selected: true },
      ]);
    },
    [catalog],
  );

  const addNodeAt = useCallback(
    (type: NodeType, position: Position) => {
      const check = canAddNode(type);
      if (!check.ok) {
        notify('error', check.reason);
        return;
      }
      const node = addNode(nodes, type, position);
      placeSelected([...nodes, node], node);
    },
    [nodes, notify, placeSelected],
  );

  const addAfter = useCallback(
    (from: { source: string; sourceHandle: string | null }, type: NodeType, position: Position) => {
      const result = addConnected(nodes, edges, from, type, position);
      placeSelected(result.nodes, result.node);
      setEdges(result.edges);
    },
    [nodes, edges, placeSelected],
  );

  const insertNode = useCallback(
    (edgeId: string, type: NodeType, position: Position) => {
      const result = insertOnEdge(nodes, edges, edgeId, type, position);
      placeSelected(result.nodes, result.node);
      setEdges(result.edges);
    },
    [nodes, edges, placeSelected],
  );

  const selectNode = useCallback((id: string | null) => {
    setNodes((previous) => previous.map((node) => ({ ...node, selected: node.id === id })));
  }, []);

  const updateNodeLabel = useCallback((id: string, label: string) => {
    setNodes((previous) =>
      previous.map((node) => (node.id === id ? { ...node, data: { ...node.data, label } } : node)),
    );
  }, []);

  const updateNodeConfig = useCallback((id: string, patch: Partial<NodeConfig>) => {
    setNodes((previous) =>
      previous.map((node) =>
        node.id === id
          ? { ...node, data: { ...node.data, config: { ...node.data.config, ...patch } } }
          : node,
      ),
    );
  }, []);

  return {
    workflows,
    catalog,
    openId: saved?.id ?? null,
    isNew,
    name,
    serviceIds,
    nodes,
    edges,
    selectedNode,
    toasts,
    errorNodeIds,
    busy,
    dirty,
    running,
    runResult,
    runError,
    statuses,
    notify,
    dismissToast,
    setName,
    setServiceIds,
    open,
    createNew,
    remove,
    validate,
    save,
    run,
    onNodesChange,
    onEdgesChange,
    connect,
    deleteNode,
    deleteEdge,
    clearInput,
    addNodeAt,
    addAfter,
    insertNode,
    selectNode,
    updateNodeLabel,
    updateNodeConfig,
  };
}

export type Editor = ReturnType<typeof useEditor>;
