from __future__ import annotations

import hashlib
from dataclasses import dataclass


def sha256_hex(data: str | bytes) -> str:
    raw = data.encode("utf-8") if isinstance(data, str) else data
    return hashlib.sha256(raw).hexdigest()


@dataclass(frozen=True)
class ProofStep:
    sibling_hash: str
    side: str  # "L" if sibling is on the left, "R" if sibling is on the right


class MerkleTree:
    def __init__(self, leaf_hashes: list[str]) -> None:
        self.leaves: list[str] = list(leaf_hashes) if leaf_hashes else [sha256_hex("EMPTY_BLOCK")]
        self.levels: list[list[str]] = self._build_levels(self.leaves)

    @staticmethod
    def _build_levels(leaves: list[str]) -> list[list[str]]:
        levels = [list(leaves)]
        current = list(leaves)
        while len(current) > 1:
            if len(current) % 2 == 1:
                current.append(current[-1])
            next_level = [
                sha256_hex(current[i] + current[i + 1])
                for i in range(0, len(current), 2)
            ]
            levels.append(next_level)
            current = next_level
        return levels

    @property
    def root(self) -> str:
        return self.levels[-1][0]

    def get_proof(self, index: int) -> list[ProofStep]:
        if index < 0 or index >= len(self.leaves):
            raise IndexError("Leaf index out of range")
        proof: list[ProofStep] = []
        idx = index
        for level in self.levels[:-1]:
            padded = list(level)
            if len(padded) % 2 == 1:
                padded.append(padded[-1])
            if idx % 2 == 0:
                sibling_idx = idx + 1
                side = "R"
            else:
                sibling_idx = idx - 1
                side = "L"
            proof.append(ProofStep(sibling_hash=padded[sibling_idx], side=side))
            idx //= 2
        return proof

    @staticmethod
    def verify_proof(leaf_hash: str, proof: list[ProofStep], merkle_root: str) -> bool:
        acc = leaf_hash
        for step in proof:
            if step.side == "L":
                acc = sha256_hex(step.sibling_hash + acc)
            elif step.side == "R":
                acc = sha256_hex(acc + step.sibling_hash)
            else:
                return False
        return acc == merkle_root