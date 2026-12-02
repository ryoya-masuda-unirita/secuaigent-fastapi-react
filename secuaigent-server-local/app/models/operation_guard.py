from sqlalchemy import Column, PrimaryKeyConstraint, String
from sqlmodel import Field, SQLModel


class LocalOperationGuard(SQLModel, table=True):
    """移植元 local_operation_guards テーブル。同じ操作を二重に実行しないための記録。

    テナント・種類（``ADD`` / ``DELETE``）・操作 ID の組を主キーにし、INSERT できた
    リクエストだけが Waha! の処理に進む。結果が分からないまま終わった操作は行が残り、
    同じ操作の再実行を止める。
    """

    __tablename__ = "local_operation_guards"
    __table_args__ = (
        PrimaryKeyConstraint(
            "tenant_id", "kind", "operation_id", name="pk_local_operation_guards"
        ),
    )

    tenant_id: str = Field(sa_column=Column(String(32), nullable=False))
    kind: str = Field(sa_column=Column(String(16), nullable=False))
    operation_id: str = Field(sa_column=Column(String(64), nullable=False))
    retry_target: str | None = Field(
        default=None, sa_column=Column(String(64), nullable=True)
    )
