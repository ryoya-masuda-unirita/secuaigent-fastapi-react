"""MessageService の RAG のテストで使う部品。

`test_message_service.py`・`test_embedding_selection_bedrock.py`・`test_vector_store_selection.py`
で共通に使う。テストファイル同士で import しないよう、ここにまとめる。
"""

from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from decimal import Decimal
from typing import Any
from unittest.mock import AsyncMock, patch

from app.core.llm_client import EmbeddingResult
from app.core.vector_store import VectorSearchResult
from app.models.ai_model import AIModel, AIModelEndpointType
from app.models.assistant import Assistant, AssistantType
from app.models.file import File, FileStatus
from app.models.index import Index, IndexType
from app.models.tenant_endpoint import EndpointType, TenantEndpoint

# patch の対象を短く書くための、MessageService のモジュールのパス
MS = "app.services.message_service"


def build_rag_assistant(index_id: str | None = "index-1") -> Assistant:
    """テスト用のRAGアシスタントを作る。

    Parameters
    ----------
    index_id : str | None
        学習先フォルダ（インデックス）のID。

    Returns
    -------
    Assistant
        種別が SAAS_RAG のアシスタント。
    """
    return Assistant(
        id="assistant-1",
        tenant_id="tenant-1",
        type=AssistantType.SAAS_RAG,
        name="RAG Assistant",
        include_history=False,
        index_id=index_id,
    )


def build_index(index_id: str = "index-1") -> Index:
    """テスト用のインデックスを作る。

    Parameters
    ----------
    index_id : str
        インデックスのID。

    Returns
    -------
    Index
        種別が LOCAL のインデックス。
    """
    return Index(id=index_id, tenant_id="tenant-1", type=IndexType.LOCAL, name="Index")


def build_embedding_endpoint(endpoint_id: str = "embed-endpoint-1") -> TenantEndpoint:
    """テスト用の埋め込み用エンドポイントを作る。

    Parameters
    ----------
    endpoint_id : str
        エンドポイントのID。

    Returns
    -------
    TenantEndpoint
        種別が AZURE_OPENAI_EMBEDDING の接続先。
    """
    return TenantEndpoint(
        id=endpoint_id,
        tenant_id="tenant-1",
        type=EndpointType.AZURE_OPENAI_EMBEDDING,
        endpoint_name="azure-embedding",
        endpoint="https://example-embedding.openai.azure.com",
        api_key="embedding-api-key",
    )


def build_vdb_endpoint(tenant_id: str = "tenant-1") -> TenantEndpoint:
    """テスト用のベクトルDBエンドポイントを作る。

    Parameters
    ----------
    tenant_id : str
        テナントID。

    Returns
    -------
    TenantEndpoint
        種別が VDB の接続先。
    """
    return TenantEndpoint(
        id="vdb-endpoint-1",
        tenant_id=tenant_id,
        type=EndpointType.VDB,
        endpoint_name="azure-search",
        endpoint="https://example-search.search.windows.net",
        api_key="vdb-api-key",
    )


def build_file(file_id: str, reference: str | None) -> File:
    """テスト用のファイルを作る。

    Parameters
    ----------
    file_id : str
        ファイルID。ファイル名は "{file_id}.txt" になる。
    reference : str | None
        参照元として返すファイルの名前。

    Returns
    -------
    File
        有効なファイル。
    """
    return File(
        id=file_id,
        tenant_id="tenant-1",
        name=f"{file_id}.txt",
        reference=reference,
        status=FileStatus.ENABLE,
        user_id="11111111-1111-1111-1111-111111111111",
        index_id="index-1",
    )


def build_embedding_ai_model(
    endpoint_type: AIModelEndpointType, name: str, weight: str
) -> AIModel:
    """テスト用の埋め込みの AI モデルを作る。

    Parameters
    ----------
    endpoint_type : AIModelEndpointType
        モデルの接続先の種別。
    name : str
        モデル名。
    weight : str
        トークンの重み。

    Returns
    -------
    AIModel
        テスト用のモデル。
    """
    return AIModel(
        id=1,
        endpoint_type=endpoint_type,
        name=name,
        max_tokens=8191,
        token_weight=Decimal(weight),
    )


@contextmanager
def rag_patches(
    endpoints: list[TenantEndpoint],
    azure: AsyncMock,
    bedrock: AsyncMock,
    find_model: AsyncMock,
) -> Iterator[None]:
    """RAG のコンテキストを作る処理の、DB・外部通信をすべて差し替える。

    Parameters
    ----------
    endpoints : list[TenantEndpoint]
        学習先フォルダに結びついた埋め込みの接続先。
    azure : AsyncMock
        Azure の埋め込みクライアントの代わり。
    bedrock : AsyncMock
        Bedrock の埋め込みクライアントの代わり。
    find_model : AsyncMock
        AI モデルの取得の代わり。

    Yields
    ------
    Iterator[None]
        差し替えが有効な間の制御を呼び出し元へ渡す。
    """
    with ExitStack() as stack:
        stack.enter_context(
            patch(
                f"{MS}.IndexRepository.find_by_id_and_tenant_id",
                new_callable=AsyncMock,
                return_value=build_index(),
            )
        )
        stack.enter_context(
            patch(
                f"{MS}.IndexRepository.find_tenant_endpoints_grouped_by_index_ids",
                new_callable=AsyncMock,
                return_value={"index-1": endpoints},
            )
        )
        stack.enter_context(
            patch(
                f"{MS}.TenantEndpointRepository.find_by_tenant_id_and_type",
                new_callable=AsyncMock,
                return_value=[build_vdb_endpoint()],
            )
        )
        stack.enter_context(
            patch(
                f"{MS}.AzureAiSearchVectorStoreClient.similarity_search",
                new_callable=AsyncMock,
                return_value=[VectorSearchResult(content="資料1", file_unique_id="f1")],
            )
        )
        stack.enter_context(
            patch(
                f"{MS}.FileRepository.find_not_deleted_by_ids_and_tenant_id",
                new_callable=AsyncMock,
                return_value=[build_file("f1", reference="ref1.pdf")],
            )
        )
        stack.enter_context(
            patch(f"{MS}.AIModelRepository.find_by_endpoint_type_and_name", find_model)
        )
        stack.enter_context(
            patch(f"{MS}.AzureLlmEmbeddingClient.create_embedding", azure)
        )
        stack.enter_context(
            patch(f"{MS}.BedrockLlmEmbeddingClient.create_embedding", bedrock)
        )
        yield


def embedding_clients() -> tuple[AsyncMock, AsyncMock, AsyncMock]:
    """Azure・Bedrock のクライアントと、AI モデルの取得の代わりを作る。

    Returns
    -------
    tuple[AsyncMock, AsyncMock, AsyncMock]
        Azure のクライアント、Bedrock のクライアント、AI モデルの取得。
    """
    azure = AsyncMock(return_value=EmbeddingResult(embedding=[0.1], tokens=5))
    bedrock = AsyncMock(return_value=EmbeddingResult(embedding=[0.2], tokens=9))

    async def find_model(
        endpoint_type: AIModelEndpointType, name: str, session: Any
    ) -> AIModel | None:
        """種別ごとに、重みの違うモデルを返す。

        Parameters
        ----------
        endpoint_type : AIModelEndpointType
            モデルの接続先の種別。
        name : str
            モデル名。
        session : Any
            DB セッション（使わない）。

        Returns
        -------
        AIModel | None
            種別に応じた重みのモデル。
        """
        if endpoint_type == AIModelEndpointType.BEDROCK_EMBEDDING:
            return build_embedding_ai_model(endpoint_type, name, "3.0")
        return build_embedding_ai_model(endpoint_type, name, "2.0")

    return azure, bedrock, AsyncMock(side_effect=find_model)
