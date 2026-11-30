"""以前のコマンド・モジュール名から新しいインポーターへ転送する。"""

import importlib
import sys

_implementation = importlib.import_module(
    ".import_legacy_workflows" if __package__ else "import_legacy_workflows",
    __package__,
)

if __name__ == "__main__":
    sys.exit(_implementation.main())

# 旧モジュール名からの import と、関数の差し替えも同じ実体に向ける。
sys.modules[__name__] = _implementation
