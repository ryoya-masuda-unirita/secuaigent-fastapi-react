"""サービス ID とパラメータからワークフローを選ぶ。"""

import re
from collections.abc import Callable, Mapping
from http import HTTPStatus

from waha_emulator.errors import EmulatorError
from waha_emulator.workflow_config import SAMPLE_TEMPLATE_NAME
from waha_emulator.workflows import unsupported
from waha_emulator.workflows.base import Workflow
from waha_emulator.workflows.resolution import (
    Resolution,
    ResolutionSource,
    WorkflowInfo,
)

# server-local の WahaClient が学習（execute_learning）・同期（execute_sync）で送る
# パラメータ。削除はパラメータなしで呼ばれるため、ここでは見分けられない
LEARNING_PARAMS = frozenset({"splitLength", "filepath"})
SYNC_PARAMS = frozenset({"start", "end"})
# ひな形の接尾辞は保存先のテーブル名（SQL）になるため、安全な文字だけにする。
# 大文字は、引用符なしのテーブル名が小文字になり、`HR` と `hr` が同じ保存先になるため認めない
TEMPLATE_NAME_PATTERN = re.compile(r"^[a-z0-9_]{1,40}$")
# ひな形から作ったワークフローを覚えておく数の上限。接尾辞を変えながら呼ばれても、
# 作ったワークフローが増え続けないようにする（超えたら古いものから捨てる）
MAX_TEMPLATE_WORKFLOWS = 256
INVALID_TEMPLATE_NAME_MESSAGE = (
    "サービス ID の接尾辞が不正です（英小文字・数字・_ の 1〜40 文字）"
)
UNSUPPORTED_ORIGIN = "登録なし（学習・同期は、サービス ID の登録がないと動きません）"


class WorkflowRegistry:
    """サービス ID からワークフローを選ぶ。

    ワークフローの設定（WAHA_WORKFLOWS_FILE）の `services` をサービス ID ごとに
    登録し、それ以外は既定（`default`）を使う。
    """

    def __init__(
        self,
        default: Workflow,
        by_service_id: Mapping[str, Workflow] | None = None,
        *,
        default_info: WorkflowInfo | None = None,
        info_by_service_id: Mapping[str, WorkflowInfo] | None = None,
    ) -> None:
        """既定のワークフローと、サービス ID ごとのワークフローを受け取る。

        Parameters
        ----------
        default : Workflow
            登録のないサービス ID で使うワークフロー。
        by_service_id : Mapping[str, Workflow] | None
            サービス ID ごとのワークフロー。
        default_info : WorkflowInfo | None
            既定の定義の説明（管理用 API・画面に出す）。
        info_by_service_id : Mapping[str, WorkflowInfo] | None
            サービス ID ごとの定義の説明。
        """
        self._default = default
        self._default_info = default_info
        self._by_service_id: dict[str, Workflow] = dict(by_service_id or {})
        self._info: dict[str, WorkflowInfo] = dict(info_by_service_id or {})
        self._templates: dict[str, Callable[[str], Workflow]] = {}
        self._template_infos: dict[str, Callable[[str], WorkflowInfo]] = {}
        self._template_workflows: dict[str, Workflow] = {}
        # 管理用 API で保存したワークフロー。設定ファイルの定義より優先し、
        # 外すと設定ファイルの定義に戻る
        self._dynamic: dict[str, Workflow] = {}
        self._dynamic_info: dict[str, WorkflowInfo] = {}

    def set_dynamic(
        self, service_id: str, workflow: Workflow, info: WorkflowInfo | None = None
    ) -> None:
        """管理用 API で保存したワークフローを、サービス ID に登録する。

        Parameters
        ----------
        service_id : str
            サービス ID。
        workflow : Workflow
            ワークフロー。
        info : WorkflowInfo | None
            定義の説明。
        """
        self._dynamic[service_id] = workflow
        if info is None:
            self._dynamic_info.pop(service_id, None)
        else:
            self._dynamic_info[service_id] = info

    def remove_dynamic(self, service_id: str) -> None:
        """管理用 API で保存したワークフローの登録を外す。なければ何もしない。

        Parameters
        ----------
        service_id : str
            サービス ID。
        """
        self._dynamic.pop(service_id, None)
        self._dynamic_info.pop(service_id, None)

    def has_registered(self, service_id: str) -> bool:
        """設定ファイルで、サービス ID に定義が登録されているかを返す。

        Parameters
        ----------
        service_id : str
            サービス ID。

        Returns
        -------
        bool
            登録されていれば True。
        """
        return service_id in self._by_service_id

    def register(
        self, service_id: str, workflow: Workflow, info: WorkflowInfo | None = None
    ) -> None:
        """サービス ID にワークフローを登録する。

        Parameters
        ----------
        service_id : str
            サービス ID。
        workflow : Workflow
            ワークフロー。
        info : WorkflowInfo | None
            定義の説明。
        """
        self._by_service_id[service_id] = workflow
        if info is not None:
            self._info[service_id] = info

    def register_template(
        self,
        prefix: str,
        factory: Callable[[str], Workflow],
        info_factory: Callable[[str], WorkflowInfo] | None = None,
    ) -> None:
        """サービス ID の前の部分が決まっている「ひな形」を登録する。

        Parameters
        ----------
        prefix : str
            サービス ID の前の部分（例: `kb-learn-`）。後ろが接尾辞になる。
        factory : Callable[[str], Workflow]
            接尾辞からワークフローを作る関数。
        info_factory : Callable[[str], WorkflowInfo] | None
            接尾辞から定義の説明を作る関数。
        """
        self._templates[prefix] = factory
        if info_factory is not None:
            self._template_infos[prefix] = info_factory

    def _template_prefix(self, service_id: str) -> str | None:
        """サービス ID が当てはまるひな形の前の部分を返す（重なれば長いほう）。

        Parameters
        ----------
        service_id : str
            サービス ID。

        Returns
        -------
        str | None
            前の部分。当てはまらなければ None。
        """
        matched = [
            prefix
            for prefix in self._templates
            if service_id.startswith(prefix) and len(service_id) > len(prefix)
        ]
        return max(matched, key=len) if matched else None

    def _resolve_template(self, service_id: str) -> Workflow | None:
        """ひな形に当てはまるサービス ID なら、接尾辞を入れたワークフローを返す。

        前の部分が重なるひな形は、長いほうを使う。作ったワークフローは、
        サービス ID に結びつけて使い回す（覚えておく数には上限がある）。

        Parameters
        ----------
        service_id : str
            execute のサービス ID。

        Returns
        -------
        Workflow | None
            ひな形に当てはまれば作ったワークフロー。当てはまらなければ None。

        Raises
        ------
        EmulatorError
            接尾辞が不正なとき（400）。保存先は作らない。
        """
        cached = self._template_workflows.get(service_id)
        if cached is not None:
            return cached
        prefix = self._template_prefix(service_id)
        if prefix is None:
            return None
        name = service_id[len(prefix) :]
        if TEMPLATE_NAME_PATTERN.fullmatch(name) is None:
            raise EmulatorError(HTTPStatus.BAD_REQUEST, INVALID_TEMPLATE_NAME_MESSAGE)
        workflow = self._templates[prefix](name)
        if len(self._template_workflows) >= MAX_TEMPLATE_WORKFLOWS:
            self._template_workflows.pop(next(iter(self._template_workflows)))
        self._template_workflows[service_id] = workflow
        return workflow

    def resolve(self, service_id: str, params: Mapping[str, str]) -> Workflow:
        """ワークフローを選ぶ（保存 → 登録 → ひな形 → 学習 → 同期 → 既定の順）。

        Parameters
        ----------
        service_id : str
            execute のサービス ID。
        params : Mapping[str, str]
            execute のクエリパラメータ。

        Returns
        -------
        Workflow
            ワークフロー。
        """
        workflow, _ = self.resolve_with_resolution(service_id, params)
        return workflow

    def resolve_with_resolution(
        self, service_id: str, params: Mapping[str, str]
    ) -> tuple[Workflow, Resolution]:
        """ワークフローを選び、どの定義から選んだかも返す。

        選ぶ順は `resolve` と同じ（保存 → 登録 → ひな形 → 学習 → 同期 → 既定）。

        Parameters
        ----------
        service_id : str
            execute のサービス ID。
        params : Mapping[str, str]
            execute のクエリパラメータ。

        Returns
        -------
        tuple[Workflow, Resolution]
            ワークフローと、どの定義から選んだか。

        Raises
        ------
        EmulatorError
            ひな形の接尾辞が不正なとき（400）。
        """
        dynamic = self._dynamic.get(service_id)
        if dynamic is not None:
            return dynamic, self._editor_resolution(service_id)
        registered = self._by_service_id.get(service_id)
        if registered is not None:
            return registered, Resolution(
                service_id, ResolutionSource.CONFIG, self._info.get(service_id)
            )
        templated = self._resolve_template(service_id)
        if templated is not None:
            return templated, self._template_resolution(service_id)
        if LEARNING_PARAMS & params.keys():
            return unsupported.LEARNING, self._unsupported_resolution(service_id)
        if SYNC_PARAMS & params.keys():
            return unsupported.SYNC, self._unsupported_resolution(service_id)
        return self._default, self.default_resolution(service_id)

    def explain(self, service_id: str) -> Resolution:
        """チャット（パラメータなし）で呼ばれたら、どの定義で動くかを返す。

        ワークフローは作らない（ひな形のワークフローも覚えない）。

        Parameters
        ----------
        service_id : str
            サービス ID。

        Returns
        -------
        Resolution
            どの定義で動くか。ひな形の接尾辞が不正なら `error` に理由を入れる。
        """
        if service_id in self._dynamic:
            return self._editor_resolution(service_id)
        if service_id in self._by_service_id:
            return Resolution(
                service_id, ResolutionSource.CONFIG, self._info.get(service_id)
            )
        prefix = self._template_prefix(service_id)
        if prefix is not None:
            name = service_id[len(prefix) :]
            if TEMPLATE_NAME_PATTERN.fullmatch(name) is None:
                return Resolution(
                    service_id,
                    ResolutionSource.CONFIG_TEMPLATE,
                    template_prefix=prefix,
                    error=INVALID_TEMPLATE_NAME_MESSAGE,
                )
            return self._template_resolution(service_id)
        return self.default_resolution(service_id)

    def entries(self) -> list[Resolution]:
        """登録のあるサービス ID（保存・設定ファイル）の説明を、サービス ID の順に返す。

        Returns
        -------
        list[Resolution]
            サービス ID ごとの説明。
        """
        service_ids = sorted(set(self._dynamic) | set(self._by_service_id))
        return [self.explain(service_id) for service_id in service_ids]

    def template_entries(self) -> list[tuple[str, WorkflowInfo | None]]:
        """ひな形の前の部分と、その定義の説明（接尾辞の例を入れたもの）を返す。

        Returns
        -------
        list[tuple[str, WorkflowInfo | None]]
            前の部分の順。
        """
        return [
            # モデルは接尾辞で変わらないため、読み込みの検証と同じ例の接尾辞で作る
            (prefix, self._template_info(prefix, SAMPLE_TEMPLATE_NAME))
            for prefix in sorted(self._templates)
        ]

    def default_resolution(self, service_id: str = "") -> Resolution:
        """既定のワークフローで動くときの説明を返す。

        Parameters
        ----------
        service_id : str
            サービス ID。

        Returns
        -------
        Resolution
            既定の説明。
        """
        return Resolution(service_id, ResolutionSource.DEFAULT, self._default_info)

    def _editor_resolution(self, service_id: str) -> Resolution:
        """エディターで保存したワークフローの説明を返す。

        Parameters
        ----------
        service_id : str
            サービス ID。

        Returns
        -------
        Resolution
            説明（設定ファイルを隠しているかを含む）。
        """
        return Resolution(
            service_id,
            ResolutionSource.EDITOR,
            self._dynamic_info.get(service_id),
            shadows_config=service_id in self._by_service_id,
        )

    def _template_info(self, prefix: str, name: str) -> WorkflowInfo | None:
        """ひな形に接尾辞を入れた定義の説明を返す。

        Parameters
        ----------
        prefix : str
            ひな形の前の部分。
        name : str
            接尾辞。

        Returns
        -------
        WorkflowInfo | None
            説明。説明を作る関数がなければ None。
        """
        info_factory = self._template_infos.get(prefix)
        return info_factory(name) if info_factory is not None else None

    def _template_resolution(self, service_id: str) -> Resolution:
        """ひな形に当てはまったサービス ID の説明を返す（接尾辞は検証済み）。

        Parameters
        ----------
        service_id : str
            サービス ID。

        Returns
        -------
        Resolution
            説明。
        """
        prefix = self._template_prefix(service_id)
        if prefix is None:
            return self.default_resolution(service_id)
        return Resolution(
            service_id,
            ResolutionSource.CONFIG_TEMPLATE,
            self._template_info(prefix, service_id[len(prefix) :]),
            template_prefix=prefix,
        )

    @staticmethod
    def _unsupported_resolution(service_id: str) -> Resolution:
        """学習・同期でサービス ID の登録がないときの説明を返す。

        Parameters
        ----------
        service_id : str
            サービス ID。

        Returns
        -------
        Resolution
            説明。
        """
        return Resolution(
            service_id,
            ResolutionSource.UNSUPPORTED,
            WorkflowInfo(UNSUPPORTED_ORIGIN),
        )
