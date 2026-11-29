# --- main.py ---
from __future__ import annotations

import argparse
import uvicorn

from network.api import create_app
from network.node import BlockchainNode


def main() -> None:
    parser = argparse.ArgumentParser(description="Run a Python Blockchain & Consensus Node")
    parser.add_argument("--node-id", default="node_1")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8001)
    parser.add_argument("--address", default="addr_node_1")
    parser.add_argument("--consensus", choices=["pow", "pos"], default="pow")
    parser.add_argument("--difficulty", type=int, default=3)
    args = parser.parse_args()

    node = BlockchainNode(node_id=args.node_id, reward_address=args.address, active_mode=args.consensus)
    node.pow_engine.difficulty = args.difficulty
    app = create_app(node)
    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()