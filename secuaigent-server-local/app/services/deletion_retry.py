"""Waha! の削除ジョブを安全に再試行できる対象か照合する。"""

import hashlib
import struct
from dataclasses import dataclass


@dataclass(frozen=True)
class DeletionRetryPolicy:
    """再試行できるサービスと接続先から、削除対象の照合値を作る。"""

    waha_url: str
    retryable_services: frozenset[str]

    def target_for(
        self,
        service_name: str | None,
        index_id: str,
        physical_delete: bool,
        part_ids: list[str],
    ) -> str | None:
        """同じ削除だけを再試行するための SHA-256 を返す。

        Parameters
        ----------
        service_name : str | None
            削除に使うサービスID。
        index_id : str
            削除対象のインデックスID。
        physical_delete : bool
            物理削除ならTrue。
        part_ids : list[str]
            削除するパートID。

        Returns
        -------
        str | None
            対象サービスなら照合値、対象外ならNone。
        """
        if service_name is None or service_name not in self.retryable_services:
            return None
        digest = hashlib.sha256()
        for value in (self.waha_url, service_name, index_id):
            encoded = value.encode("utf-8")
            digest.update(struct.pack(">I", len(encoded)))
            digest.update(encoded)
        digest.update(b"\x01" if physical_delete else b"\x00")
        for part_id in sorted(part_ids):
            encoded = part_id.encode("utf-8")
            digest.update(struct.pack(">I", len(encoded)))
            digest.update(encoded)
        return digest.hexdigest()
