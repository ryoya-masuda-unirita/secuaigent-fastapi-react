"""メッセージ生成に渡す RAG コンテキストを構築する。"""

import logging

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.pgvector_store import (  # pgvector-ext
    PgVectorStoreClient,
    is_pgvector_endpoint,
)
from app.core.bedrock_embedding import (  # bedrock-ext
    BEDROCK_EMBEDDING_MODEL_ID,
    BedrockLlmEmbeddingClient,
)
from app.core.file_vectorization import AZURE_EMBEDDING_MODEL_NAME
from app.core.llm_client import (
    AzureLlmEmbeddingClient,
)
from app.core.token_usage_credit import (
    positive_token_weight,
)
from app.core.vector_store import AzureAiSearchVectorStoreClient, DEFAULT_TOP_K
from app.models.ai_model import AIModelEndpointType
from app.models.assistant import Assistant
from app.models.tenant_endpoint import EndpointType
from app.repositories.ai_model_repository import AIModelRepository
from app.repositories.file_repository import FileRepository
from app.repositories.index_repository import IndexRepository
from app.repositories.tenant_endpoint_repository import TenantEndpointRepository


logger = logging.getLogger(__name__)

_EMBEDDING_ENDPOINT_TYPES = (
    EndpointType.AZURE_OPENAI_EMBEDDING,
    EndpointType.BEDROCK_EMBEDDING,  # bedrock-ext
)


async def _build_rag_context(
    tenant_id: str,
    assistant: Assistant,
    user_input: str,
    session: AsyncSession,
) -> tuple[str, list[str], int, float]:
    """SAAS_RAGアシスタントのRAGコンテキストを構築する（移植元`buildRagContext`相当）。

    インデックス・埋め込みエンドポイント・ベクトルDB接続情報を解決したうえで、
    ユーザー入力を埋め込みベクトル化しAzure AI Searchへ類似検索を行い、検索結果の
    `fileUniqueId`メタデータから解決できたファイルのみをコンテキストへ採用する。

    Parameters
    ----------
    tenant_id : str
        テナントID。
    assistant : Assistant
        SAAS_RAGアシスタント。
    user_input : str
        ユーザーの発話（検索クエリとして使う）。
    session : AsyncSession
        非同期DBセッション。

    Returns
    -------
    tuple[str, list[str], int, float]
        (RAGコンテキスト文字列, 参照ファイルパス一覧, 消費した埋め込みトークン数,
        埋め込みクレジット換算用のtoken_weight) のタプル。

    Raises
    ------
    HTTPException
        インデックスが未紐付け・未検出、埋め込みエンドポイントが
        見つからない、ベクトルDB接続情報が見つからない、埋め込みAPI呼び出し・
        ベクトルDBへの接続・検索に失敗した場合は400。
    """
    if assistant.index_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No index found for this assistant",
        )
    index = await IndexRepository.find_by_id_and_tenant_id(
        assistant.index_id, tenant_id, session
    )
    if index is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No index found for this assistant",
        )

    index_endpoints_map = (
        await IndexRepository.find_tenant_endpoints_grouped_by_index_ids(
            [index.id], tenant_id, session
        )
    )
    embedding_endpoint = next(
        (
            endpoint
            for endpoint in sorted(
                index_endpoints_map.get(index.id, []), key=lambda e: e.id
            )
            if endpoint.type in _EMBEDDING_ENDPOINT_TYPES
        ),
        None,
    )
    if embedding_endpoint is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No embedding endpoint found for this index",
        )

    vdb_endpoints = await TenantEndpointRepository.find_by_tenant_id_and_type(
        tenant_id, EndpointType.VDB, session
    )
    if not vdb_endpoints:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No vector database connection found for this tenant",
        )
    # 複数存在する場合の選び方を決定的にする（埋め込みエンドポイント選択と同様）。
    vdb = min(vdb_endpoints, key=lambda e: e.id)

    use_bedrock = embedding_endpoint.type == EndpointType.BEDROCK_EMBEDDING
    try:
        if use_bedrock:  # bedrock-ext
            embedding_result = await BedrockLlmEmbeddingClient.create_embedding(
                embedding_endpoint.endpoint,
                embedding_endpoint.api_key,
                BEDROCK_EMBEDDING_MODEL_ID,
                user_input,
            )
        else:
            embedding_result = await AzureLlmEmbeddingClient.create_embedding(
                embedding_endpoint.endpoint,
                embedding_endpoint.api_key,
                AZURE_EMBEDDING_MODEL_NAME,
                user_input,
                None,
            )
    except Exception:
        # AzureAiSearchVectorStoreClient.similarity_searchと同様、ストリーミング
        # 開始前のエラーはHTTPステータスで返す必要があるため、Azure OpenAI
        # Embeddings API呼び出しの失敗（認証・ネットワーク等）もここで400へ変換する。
        logger.exception("埋め込みAPIの呼び出しに失敗しました")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Failed to create embedding for RAG search",
        ) from None

    # 移植元同様、Azure Searchのインデックス名にはベクトルDB接続情報が属する
    # テナントIDを使う（`assistant.index_id`ではない）。
    if is_pgvector_endpoint(vdb.endpoint):  # pgvector-ext
        search_results = await PgVectorStoreClient.similarity_search(
            vdb.endpoint,
            vdb.api_key,
            vdb.tenant_id,
            embedding_result.embedding,
            DEFAULT_TOP_K,
        )
    else:
        search_results = await AzureAiSearchVectorStoreClient.similarity_search(
            vdb.endpoint,
            vdb.api_key,
            vdb.tenant_id,
            embedding_result.embedding,
            DEFAULT_TOP_K,
        )

    seen_file_ids: set[str] = set()
    file_ids: list[str] = []
    for result in search_results:
        if result.file_unique_id and result.file_unique_id not in seen_file_ids:
            seen_file_ids.add(result.file_unique_id)
            file_ids.append(result.file_unique_id)
    files = await FileRepository.find_not_deleted_by_ids_and_tenant_id(
        file_ids, tenant_id, session
    )
    files_by_id = {file.id: file for file in files}

    context_parts: list[str] = []
    reference_paths: list[str] = []
    for result in search_results:
        file = files_by_id.get(result.file_unique_id) if result.file_unique_id else None
        if file is None:
            continue
        context_parts.append(result.content)
        if file.reference:
            reference_paths.append(file.reference)
    # 移植元`contentBuilder.append(doc.getText())`同様、区切り文字なしで連結する。
    rag_context = "".join(context_parts)

    if use_bedrock:  # bedrock-ext
        embedding_model = await AIModelRepository.find_by_endpoint_type_and_name(
            AIModelEndpointType.BEDROCK_EMBEDDING,
            BEDROCK_EMBEDDING_MODEL_ID,
            session,
        )
    else:
        embedding_model = await AIModelRepository.find_by_endpoint_type_and_name(
            AIModelEndpointType.AZURE_OPENAI_EMBEDDING,
            AZURE_EMBEDDING_MODEL_NAME,
            session,
        )
    embedding_token_weight = (
        positive_token_weight(float(embedding_model.token_weight))
        if embedding_model is not None
        else 1.0
    )

    return (
        rag_context,
        reference_paths,
        embedding_result.tokens,
        embedding_token_weight,
    )
