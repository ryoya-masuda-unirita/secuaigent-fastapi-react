"""版 3 のワークフローを動かす実行エンジン。

開始から線をたどり、ノードを 1 つずつ動かす（道は 1 本。合流・並列・ループはない）。
各ノードの処理は `nodes/<種類>.py` にあり、ここは、受け取るもの（線でつながった直前の
ノード、または `config.source` のノードの出力）を渡し、次にたどる線を決めるだけ。
試し実行のために、ノードごとに受け取ったもの・渡したものを記録する。
"""

import tempfile
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any

from waha_emulator.studio.context import (
    NodeContext,
    NodeOutput,
    RunState,
    RuntimeDeps,
    RunTrace,
    TraceStep,
    WorkflowError,
    WorkflowRequest,
)
from waha_emulator.studio.flow import NODE_END, FlowDefinition, FlowNode
from waha_emulator.studio.nodes import NODES, start
from waha_emulator.studio.service_ids import WorkflowKind

NO_END_MESSAGE = "終了ノードに着く前に、線がなくなりました"
RUN_DIR_PREFIX = "waha-flow-"


class FlowWorkflow:
    """版 3 のワークフロー（開始から終了まで、ノードを順に動かす）。"""

    def __init__(
        self,
        flow: FlowDefinition,
        plans: Mapping[str, Any],
        deps: RuntimeDeps | None = None,
    ) -> None:
        """定義を受け取る。

        Parameters
        ----------
        flow : FlowDefinition
            ワークフローの定義。
        plans : Mapping[str, Any]
            生成AI・検索・埋め込みノードの ID → アダプタを動かす定義（`compile_flow` の結果）。
        deps : RuntimeDeps | None
            アダプタを動かすときの部品（テストでプロバイダ・DB を差し替える）。
        """
        self.flow = flow
        self._plans = plans
        self._deps = deps or RuntimeDeps()

    async def run(self, request: WorkflowRequest) -> str:
        """開始から終了まで動かし、outputfile の中身を返す（server-local から呼ばれる経路）。

        Parameters
        ----------
        request : WorkflowRequest
            入力。

        Returns
        -------
        str
            outputfile の中身。

        Raises
        ------
        WorkflowError
            入力が不正・ノードが失敗したとき（ノードの失敗は、頭にノードの名前を付ける）。
        """
        trace = await self.run_traced(request)
        if trace.output is None:
            raise WorkflowError(trace.error or NO_END_MESSAGE)
        return trace.output

    async def run_traced(self, request: WorkflowRequest) -> RunTrace:
        """開始から終了まで動かし、出力と、ノードごとの入出力の記録を返す（試し実行）。

        Parameters
        ----------
        request : WorkflowRequest
            入力。

        Returns
        -------
        RunTrace
            出力（失敗したら理由）と、動いたノードの記録。
        """
        with tempfile.TemporaryDirectory(prefix=RUN_DIR_PREFIX) as directory:
            first = self.flow.start()
            try:
                question = (
                    start.read_question(request)
                    if self.flow.kind == WorkflowKind.CHAT
                    else ""
                )
            except WorkflowError as e:
                return RunTrace(None, str(e), [TraceStep(first, error=str(e))])
            state = RunState(Path(directory), question)
            current: str | None = first.id
            previous: str | None = None
            # 定義は、輪がなく、すべての道が終了に着くことを、保存の時点で確かめてある
            while current is not None:
                node = self.flow.node(current)
                step = TraceStep(node)
                state.steps.append(step)
                try:
                    result = await NODES[node.type].run(
                        NodeContext(
                            flow=self.flow,
                            node=node,
                            request=request,
                            state=state,
                            given=self._input_of(node, state, previous),
                            step=step,
                            plan=self._plans.get(node.id),
                            deps=self._deps,
                        )
                    )
                except WorkflowError as e:
                    step.error = str(e)
                    return RunTrace(None, f"ノード「{node.name}」: {e}", state.steps)
                if node.type == NODE_END:
                    return RunTrace(result.final, None, state.steps)
                state.outputs[node.id] = result.output
                previous = node.id
                current = self.flow.next_id(node.id, result.handle)
        # 終了ノードに着かずに、線が尽きた（検証済みの定義では起きない）
        return RunTrace(None, NO_END_MESSAGE, state.steps)

    @staticmethod
    def _input_of(node: FlowNode, state: RunState, previous: str | None) -> NodeOutput:
        """ノードが入力にするもの（直前のノード、または `config.source` のノードの出力）。

        資料は、`source` を選んだときも、線でつながった直前のノードから引き継ぐ。

        Parameters
        ----------
        node : FlowNode
            ノード。
        state : RunState
            1 回の実行の途中の状態。
        previous : str | None
            線でつながった直前のノードの ID（開始ノードは None）。

        Returns
        -------
        NodeOutput
            入力（開始ノードは空の文章）。
        """
        if previous is None:
            return NodeOutput("")
        line = state.outputs[previous]
        source_id = node.config.get("source")
        if source_id is None:
            return line
        chosen = state.outputs[source_id]
        return replace(
            chosen, contexts=line.contexts, contexts_count=line.contexts_count
        )
