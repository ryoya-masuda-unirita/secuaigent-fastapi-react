"""埋め込みモデルの作成（移植元 service.EmbeddingSelectorService）。

OpenAI・AzureOpenAI・SecuAiGent はどれも core に委譲するため、同じ
`CoreDelegatingEmbeddingModel` を使う。移植元の service.embedding の
OpenAIEmbeddingService・AzureOpenAIEmbeddingService は、ここでは選ばれず
委譲するだけの薄いクラスだったため置かない（#656）。
"""

from embedding_adapter.domain import (
    EmbeddingNetworkProperties,
    EmbeddingProviderProperties,
)
from embedding_adapter.model import AbstractEmbeddingModel
from embedding_adapter.service.core.embedding import CoreDelegatingEmbeddingModel

SUPPORTED_VENDORS = frozenset(
    {
        "OpenAI",
        "AzureOpenAI",
        "SecuAiGent",
        "Echo",
        "Bedrock",  # bedrock-ext
    }
)


class EmbeddingSelectorService:
    """ベンダー名から埋め込みモデルを作る。"""

    @staticmethod
    def create_embedding_model(
        proxy_setting: EmbeddingNetworkProperties | None,
        access_credential: EmbeddingProviderProperties,
    ) -> AbstractEmbeddingModel:
        """埋め込みモデルを作る。

        Parameters
        ----------
        proxy_setting : EmbeddingNetworkProperties | None
            プロキシ・SSL のプロパティ。
        access_credential : EmbeddingProviderProperties
            プロバイダのプロパティ。

        Returns
        -------
        AbstractEmbeddingModel
            埋め込みモデル。

        Raises
        ------
        ValueError
            ベンダーが対応外のとき。
        """
        return EmbeddingSelectorService().create_model(proxy_setting, access_credential)

    def create_model(
        self,
        proxy_setting: EmbeddingNetworkProperties | None,
        access_credential: EmbeddingProviderProperties,
    ) -> AbstractEmbeddingModel:
        """ベンダー名（OpenAI・AzureOpenAI・SecuAiGent）に応じてモデルを作る。

        Parameters
        ----------
        proxy_setting : EmbeddingNetworkProperties | None
            プロキシ・SSL のプロパティ。
        access_credential : EmbeddingProviderProperties
            プロバイダのプロパティ。

        Returns
        -------
        AbstractEmbeddingModel
            埋め込みモデル。

        Raises
        ------
        ValueError
            ベンダーが対応外のとき。
        """
        if access_credential.vendor_name not in SUPPORTED_VENDORS:
            raise ValueError(f"Unsupported vendor: {access_credential.vendor_name}")
        return CoreDelegatingEmbeddingModel(access_credential, proxy_setting)
