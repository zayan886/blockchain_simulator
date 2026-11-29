# --- consensus/base.py ---
from __future__ import annotations

from abc import ABC, abstractmethod

from core.block import Block


class ConsensusEngine(ABC):
    name: str

    @abstractmethod
    def seal_block(self, block: Block) -> Block:
        ...

    @abstractmethod
    def validate_block(self, block: Block, prev_block: Block) -> bool:
        ...