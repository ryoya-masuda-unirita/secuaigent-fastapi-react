"""メッセージストリームのセッションと実行状態。"""

import asyncio
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

from app.clients.waha_client import (
    ResultStatus,
)
from app.schemas.message import (
    CreateMessageContentCommand,
)
from app.services.stream.tail_reader import (
    StreamFileTailReader,
)


class StreamMode(StrEnum):
    """クライアントへ SSE を送る形式。

    `NAW_COMPATIBLE` は `content` API 用で、ストリームファイルのうち推論・
    ライブラリの途中経過だけを中継し、回答・完了は Waha! の出力ファイルから
    確定して NAW 形式のイベントで送る。`LEGACY_PASSTHROUGH` は非推奨の
    `content/stream` API 用で、ストリームファイルの `data:` をそのまま中継する。
    """

    NAW_COMPATIBLE = "NAW_COMPATIBLE"
    LEGACY_PASSTHROUGH = "LEGACY_PASSTHROUGH"


@dataclass(frozen=True)
class StreamSession:
    """SSE でのメッセージ生成の準備結果。

    リクエスト処理中に作ったメッセージ内容のレコードとストリームファイルを、
    バックグラウンドの生成処理へ引き渡すために使う。

    Attributes
    ----------
    message_content_id : str
        生成結果を保存するメッセージ内容 ID。
    message_id : str
        メッセージ ID。
    stream_file_path : Path
        Waha! が途中経過を書き込むストリームファイルのパス（このサーバーから見たもの）。
    """

    message_content_id: str
    message_id: str
    stream_file_path: Path


@dataclass
class StreamRuntime:
    """1 回の SSE でのメッセージ生成の実行状態。

    Waha! ジョブの起動・ストリームファイルの追従・結果のポーリングの 3 つの
    タスクで共有し、どのタスクが確定させたか、クライアントがまだ接続しているか
    などを持つ。クライアントへ送る SSE は `queue` に積み、`None` を番兵として
    レスポンスを閉じる。

    Attributes
    ----------
    command : CreateMessageContentCommand
        メッセージ内容の生成要求。
    session : StreamSession
        準備したメッセージ内容とストリームファイル。
    mode : StreamMode
        クライアントへ SSE を送る形式。
    queue : asyncio.Queue[str | None]
        クライアントへ送る SSE の文字列。`None` で終わりを表す。
    tail_reader : StreamFileTailReader
        ストリームファイルの読み取り位置を持つリーダー。
    tail_read_lock : asyncio.Lock
        ストリームファイルの読み取りを 1 つずつにするためのロック。
    client_connected : bool
        クライアントが接続中か。切断後は SSE を積まない。
    file_terminal_reached : bool
        ストリームファイルの終端イベントを読んだか。
    finalized : bool
        成功・失敗のどちらかで確定したか。
    finalize_started : bool
        成功時の確定処理に入ったか。
    empty_stream_file_logged : bool
        ストリームファイルが空のままである警告を出したか（重複して出さないため）。
    waha_session_id : str | None
        Waha! のセッション ID。開始前は None。
    result_status : ResultStatus
        Waha! のジョブの最新の状態。
    library_id : str | None
        ライブラリを作る場合に NAW に作成したライブラリの ID。
    library_title : list[str]
        ストリームから受け取ったライブラリのタイトルの断片。
    library_content : list[str]
        ストリームから受け取ったライブラリの本文の断片。
    poll_tasks : list[asyncio.Task[None]]
        ストリームファイルの追従と結果のポーリングのタスク。
    """

    command: CreateMessageContentCommand
    session: StreamSession
    mode: StreamMode
    queue: asyncio.Queue[str | None] = field(default_factory=asyncio.Queue)
    tail_reader: StreamFileTailReader = field(default_factory=StreamFileTailReader)
    # tail の読み取りはスレッドで行う。ストリームの監視と確定前の読み残し処理が
    # 同時に読むと読み取り位置が競合するため、1 つずつにする
    tail_read_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    client_connected: bool = True
    file_terminal_reached: bool = False
    finalized: bool = False
    # 確定処理に入ったか。ストリームの監視と結果のポーリングの両方から入れるため
    finalize_started: bool = False
    empty_stream_file_logged: bool = False
    waha_session_id: str | None = None
    result_status: ResultStatus = ResultStatus.RUNNING
    library_id: str | None = None
    library_title: list[str] = field(default_factory=list)
    library_content: list[str] = field(default_factory=list)
    poll_tasks: list[asyncio.Task[None]] = field(default_factory=list)
