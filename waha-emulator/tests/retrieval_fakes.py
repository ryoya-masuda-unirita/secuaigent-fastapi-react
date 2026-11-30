"""検索ノードのテストで使う、偽のベクトル検索（DB・埋め込みの代わり）。"""

from collections.abc import Sequence
from typing import Any

from generative_ai_core.retrieval.models import (
    CoreRetrievalRequest,
    CoreVectorSearchResult,
)
from generative_ai_core.retrieval.postgresql_provider import (
    CorePostgreSqlRetrievalProvider,
)
from generative_ai_core.retrieval.runtime import (
    CoreRetrievalRuntime,
    default_provider_runtime,
)
from generative_ai_core.vector.target import CoreVectorDbTarget

SOURCE_PATH = "/docs/keihi.md"


class FakeSearchClient:
    """DB の代わりに、決めたチャンクを返し、受け取った問い合わせを記録する。"""

    def __init__(self) -> None:
        """記録用のリストを用意する。"""
        self.calls: list[tuple[CoreVectorDbTarget, tuple[float, ...], int]] = []

    def search(
        self,
        target: CoreVectorDbTarget,
        query_vector: Sequence[float],
        max_results: int,
        current_only: bool = False,
        tenant_id: str = "",
    ) -> list[CoreVectorSearchResult]:
        """記録して 2 件のチャンクを返す。

        Parameters
        ----------
        target : CoreVectorDbTarget
            接続先。
        query_vector : Sequence[float]
            クエリのベクトル。
        max_results : int
            最大件数。
        current_only : bool
            使わない。
        tenant_id : str
            使わない。

        Returns
        -------
        list[CoreVectorSearchResult]
            チャンク。
        """
        self.calls.append((target, tuple(query_vector), max_results))
        return [
            CoreVectorSearchResult(
                "chunk-1",
                "出張旅費の精算は、出張終了後5営業日以内に申請する。",
                1,
                {
                    "sourceRef.chunk-1": "keihi.md",
                    "sourceFilePath.chunk-1": SOURCE_PATH,
                },
            ),
            CoreVectorSearchResult("chunk-2", "就業規則の抜粋。", 2),
        ]


class FixedEmbedding:
    """決まったベクトルを返す偽の埋め込み。"""

    def embed(self, request: CoreRetrievalRequest) -> list[float]:
        """固定のベクトルを返す。

        Parameters
        ----------
        request : CoreRetrievalRequest
            使わない。

        Returns
        -------
        list[float]
            ベクトル。
        """
        return [0.5, 0.25]


def runtime_factory(client: FakeSearchClient) -> Any:
    """偽の DB・埋め込みで動く core の検索を作る関数を返す。

    Parameters
    ----------
    client : FakeSearchClient
        偽の問い合わせ。

    Returns
    -------
    Any
        引数なしで `CoreRetrievalRuntime` を返す関数。
    """

    def factory() -> CoreRetrievalRuntime:
        """偽の provider を載せた検索ランタイムを作る。

        Returns
        -------
        CoreRetrievalRuntime
            偽の DB・埋め込みで動く検索ランタイム。
        """
        provider = CorePostgreSqlRetrievalProvider(client, FixedEmbedding())
        return CoreRetrievalRuntime(default_provider_runtime(provider))

    return factory
