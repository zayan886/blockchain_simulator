# --- consensus/pos.py ---
from __future__ import annotations

from dataclasses import dataclass, field

from consensus.base import ConsensusEngine
from core.block import Block
from core.crypto import sha256_hex


@dataclass
class PoSEngine(ConsensusEngine):
    stakes: dict[str, float] = field(default_factory=lambda: {"validator_a": 50.0, "validator_b": 30.0, "validator_c": 20.0})
    name: str = "pos"

    def select_proposer(self, prev_hash: str, index: int) -> str:
        active = {k: v for k, v in self.stakes.items() if v > 0}
        if not active:
            raise ValueError("No active validators with stake > 0")
        total_stake = sum(active.values())
        seed = int(sha256_hex(f"{prev_hash}:{index}"), 16)
        threshold = ((seed % 1_000_000) / 1_000_000) * total_stake
        running = 0.0
        for validator, stake in sorted(active.items()):
            running += stake
            if threshold <= running:
                return validator
        return sorted(active.keys())[-1]

    def seal_block(self, block: Block) -> Block:
        block.consensus_mode = self.name
        block.nonce = 0
        block.proposer = self.select_proposer(block.previous_hash, block.index)
        block.merkle_root = block.compute_merkle_root()
        block.hash = block.compute_hash()
        return block

    def validate_block(self, block: Block, prev_block: Block) -> bool:
        expected_proposer = self.select_proposer(prev_block.hash, block.index)
        return (
            block.consensus_mode == self.name
            and block.index == prev_block.index + 1
            and block.previous_hash == prev_block.hash
            and block.proposer == expected_proposer
            and block.merkle_root == block.compute_merkle_root()
            and block.hash == block.compute_hash()
        )