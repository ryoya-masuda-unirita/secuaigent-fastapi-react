"""各ノードの SPEC からエディター用のポート情報を生成する。"""

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from waha_emulator.studio.nodes import NODES

OUTPUT = Path(__file__).resolve().parents[1] / "ui/src/editor/ports.generated.json"


def main() -> None:
    """UI 用の定義を生成または照合する。"""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    ports = {
        name: {
            "inputs": [asdict(port) for port in spec.inputs],
            "outputs": [asdict(port) for port in spec.outputs],
        }
        for name, spec in NODES.items()
    }
    content = json.dumps(ports, ensure_ascii=False, indent=2) + "\n"
    if args.check:
        if not OUTPUT.exists() or OUTPUT.read_text(encoding="utf-8") != content:
            parser.exit(1, "ポート定義を再生成してください。\n")
    else:
        OUTPUT.write_text(content, encoding="utf-8")


if __name__ == "__main__":
    main()
