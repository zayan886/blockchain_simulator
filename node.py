from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import requests

from consensus.base import ConsensusEngine
from consensus.pos import PoSEngine
from consensus.pow import PoWEngine
from core.block import Block
from core.utxo import Transaction, TxOutput, UTXOSet


@dataclass
class BlockchainNode:
    node_id: str
    reward_address: str
    block_reward: float = 25.0
    pow_engine: PoWEngine = field(default_factory=lambda: PoWEngine(difficulty=3))
    pos_engine: PoSEngine = field(default_factory=PoSEngine)
    active_mode: str = "pow"
    chain: list[Block] = field(default_factory=list)
    utxo_set: UTXOSet = field(default_factory=UTXOSet)
    mempool: list[Transaction] = field(default_factory=list)
    peers: set[str] = field(default_factory=set)

    def __post_init__(self) -> None:
        if not self.chain:
            self._init_genesis()

    def _init_genesis(self) -> None:
        genesis_tx = Transaction.create_coinbase(
            recipient=self.reward_address,
            reward=100.0,
            block_index=0,
        )
        genesis = Block(
            index=0,
            previous_hash="0" * 64,
            transactions=[genesis_tx],
            consensus_mode="genesis",
        )
        self.chain = [genesis]
        self.utxo_set = UTXOSet()
        self.utxo_set.apply_tx(genesis_tx)

    def get_engine(self, mode: str | None = None) -> ConsensusEngine:
        chosen = mode or self.active_mode
        if chosen == "pos":
            return self.pos_engine
        return self.pow_engine

    def set_consensus(self, mode: str, difficulty: int | None = None, stakes: dict[str, float] | None = None) -> None:
        if mode not in ("pow", "pos"):
            raise ValueError("Unsupported consensus mode; use 'pow' or 'pos'")
        self.active_mode = mode
        if difficulty is not None:
            self.pow_engine.difficulty = difficulty
        if stakes is not None:
            self.pos_engine.stakes.update(stakes)

    def _mempool_spent_set(self) -> set[tuple[str, int]]:
        spent: set[tuple[str, int]] = set()
        for tx in self.mempool:
            for inp in tx.inputs:
                spent.add((inp.tx_id, inp.vout))
        return spent

    def add_transaction(self, tx: Transaction) -> tuple[bool, str]:
        if any(existing.tx_id == tx.tx_id for existing in self.mempool):
            return False, "Transaction already in mempool"
        ok, reason, _ = self.utxo_set.validate_tx(tx, mempool_spent=self._mempool_spent_set())
        if not ok:
            return False, reason
        self.mempool.append(tx)
        return True, tx.tx_id

    def produce_block(self) -> Block:
        next_index = len(self.chain)
        prev_block = self.chain[-1]
        temp_utxo = self.utxo_set.clone()
        valid_txs: list[Transaction] = []
        total_fees = 0.0

        for tx in self.mempool:
            ok, _, fee = temp_utxo.validate_tx(tx)
            if ok:
                temp_utxo.apply_tx(tx)
                valid_txs.append(tx)
                total_fees = round(total_fees + fee, 8)

        coinbase = Transaction.create_coinbase(
            recipient=self.reward_address,
            reward=round(self.block_reward + total_fees, 8),
            block_index=next_index,
        )
        block_txs = [coinbase, *valid_txs]
        block = Block(
            index=next_index,
            previous_hash=prev_block.hash,
            transactions=block_txs,
            consensus_mode=self.active_mode,
        )
        sealed = self.get_engine(self.active_mode).seal_block(block)

        if not self.append_validated_block(sealed):
            raise RuntimeError("Produced block failed self-validation")

        included_ids = {t.tx_id for t in valid_txs}
        self.mempool = [t for t in self.mempool if t.tx_id not in included_ids]
        self._broadcast_block(sealed)
        return sealed

    def append_validated_block(self, block: Block) -> bool:
        prev_block = self.chain[-1]
        engine = self.get_engine(block.consensus_mode)
        if not engine.validate_block(block, prev_block):
            return False
        if not block.transactions or not block.transactions[0].is_coinbase:
            return False

        temp_utxo = self.utxo_set.clone()
        for tx in block.transactions[1:]:
            ok, _, _ = temp_utxo.validate_tx(tx)
            if not ok:
                return False
            temp_utxo.apply_tx(tx)

        # Credit coinbase output after validating non-coinbase txs
        temp_utxo.apply_tx(block.transactions[0])
        self.chain.append(block)
        self.utxo_set = temp_utxo
        return True

    def validate_chain(self, candidate_chain: list[Block]) -> tuple[bool, UTXOSet | None]:
        if not candidate_chain or candidate_chain[0].index != 0:
            return False, None
        if candidate_chain[0].hash != candidate_chain[0].compute_hash():
            return False, None
        if not candidate_chain[0].transactions or not candidate_chain[0].transactions[0].is_coinbase:
            return False, None

        running_utxo = UTXOSet()
        running_utxo.apply_tx(candidate_chain[0].transactions[0])

        for i in range(1, len(candidate_chain)):
            prev_b = candidate_chain[i - 1]
            curr_b = candidate_chain[i]
            engine = self.get_engine(curr_b.consensus_mode)
            if not engine.validate_block(curr_b, prev_b):
                return False, None
            if not curr_b.transactions or not curr_b.transactions[0].is_coinbase:
                return False, None
            for tx in curr_b.transactions[1:]:
                ok, _, _ = running_utxo.validate_tx(tx)
                if not ok:
                    return False, None
                running_utxo.apply_tx(tx)
            running_utxo.apply_tx(curr_b.transactions[0])

        return True, running_utxo

    def _broadcast_block(self, block: Block) -> None:
        payload = block.to_dict()
        for peer in list(self.peers):
            try:
                requests.post(f"{peer.rstrip('/')}/blocks/receive", json=payload, timeout=2.0)
            except requests.RequestException:
                continue

    def resolve_conflicts(self) -> bool:
        replaced = False
        best_len = len(self.chain)
        best_chain: list[Block] | None = None
        best_utxo: UTXOSet | None = None

        for peer in list(self.peers):
            try:
                resp = requests.get(f"{peer.rstrip('/')}/chain", timeout=2.0)
                if resp.status_code != 200:
                    continue
                raw_chain = resp.json().get("chain", [])
                parsed = [Block.from_dict(b) for b in raw_chain]
                if len(parsed) > best_len:
                    valid, resulting_utxo = self.validate_chain(parsed)
                    if valid and resulting_utxo is not None:
                        best_len = len(parsed)
                        best_chain = parsed
                        best_utxo = resulting_utxo
            except requests.RequestException:
                continue

        if best_chain is not None and best_utxo is not None:
            self.chain = best_chain
            self.utxo_set = best_utxo
            spent_keys = {
                (inp.tx_id, inp.vout)
                for b in self.chain[1:]
                for tx in b.transactions[1:]
                for inp in tx.inputs
            }
            self.mempool = [
                tx for tx in self.mempool
                if not any((inp.tx_id, inp.vout) in spent_keys for inp in tx.inputs)
            ]
            replaced = True
        return replaced

    def utxo_summary(self) -> list[dict[str, Any]]:
        return [
            {"tx_id": k[0], "vout": k[1], "amount": v.amount, "recipient": v.recipient}
            for k, v in self.utxo_set.utxos.items()
        ]