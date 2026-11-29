# --- consensus/pow.py ---
from __future__ import annotations

from dataclasses import dataclass

from consensus.base import ConsensusEngine
from core.block import Block


@dataclass
class PoWEngine(ConsensusEngine):
    difficulty: int = 3
    name: str = "pow"

    def seal_block(self, block: Block) -> Block:
        prefix = "0" * self.difficulty
        block.consensus_mode = self.name
        block.proposer = None
        block.merkle_root = block.compute_merkle_root()
        nonce = 0
        while True:
            block.nonce = nonce
            digest = block.compute_hash()
            if digest.startswith(prefix):
                block.hash = digest
                return block
            nonce += 1

    def validate_block(self, block: Block, prev_block: Block) -> bool:
        prefix = "0" * self.difficulty
        return (
            block.consensus_mode == self.name
            and block.index == prev_block.index + 1
            and block.previous_hash == prev_block.hash
            and block.merkle_root == block.compute_merkle_root()
            and block.hash == block.compute_hash()
            and block.hash.startswith(prefix)
        )