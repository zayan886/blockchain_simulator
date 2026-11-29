from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any

from core.crypto import MerkleTree, sha256_hex
from core.utxo import Transaction


@dataclass
class Block:
    index: int
    previous_hash: str
    transactions: list[Transaction]
    consensus_mode: str
    merkle_root: str = ""
    timestamp: float = field(default_factory=time.time)
    nonce: int = 0
    proposer: str | None = None
    hash: str = ""

    def __post_init__(self) -> None:
        if not self.merkle_root:
            self.merkle_root = self.compute_merkle_root()
        if not self.hash:
            self.hash = self.compute_hash()

    def compute_merkle_root(self) -> str:
        tx_hashes = [tx.tx_id for tx in self.transactions]
        return MerkleTree(tx_hashes).root

    def header_payload(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "previous_hash": self.previous_hash,
            "merkle_root": self.merkle_root,
            "timestamp": self.timestamp,
            "consensus_mode": self.consensus_mode,
            "nonce": self.nonce,
            "proposer": self.proposer,
        }

    def compute_hash(self) -> str:
        return sha256_hex(json.dumps(self.header_payload(), sort_keys=True))

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "previous_hash": self.previous_hash,
            "merkle_root": self.merkle_root,
            "timestamp": self.timestamp,
            "consensus_mode": self.consensus_mode,
            "nonce": self.nonce,
            "proposer": self.proposer,
            "hash": self.hash,
            "transactions": [tx.to_dict() for tx in self.transactions],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Block:
        txs = [Transaction.from_dict(t) for t in data.get("transactions", [])]
        return cls(
            index=int(data["index"]),
            previous_hash=data["previous_hash"],
            transactions=txs,
            consensus_mode=data.get("consensus_mode", "pow"),
            merkle_root=data.get("merkle_root", ""),
            timestamp=float(data.get("timestamp", time.time())),
            nonce=int(data.get("nonce", 0)),
            proposer=data.get("proposer"),
            hash=data.get("hash", ""),
        )