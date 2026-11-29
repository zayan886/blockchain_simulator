# --- network/api.py ---
from __future__ import annotations

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from core.block import Block
from core.utxo import Transaction, TxInput, TxOutput

try:
    from network.node import BlockchainNode
except ImportError:
    from .node import BlockchainNode  # type: ignore


class TxInputModel(BaseModel):
    tx_id: str
    vout: int
    signature: str = ""
    public_key: str = ""


class TxOutputModel(BaseModel):
    amount: float
    recipient: str


class SubmitTxRequest(BaseModel):
    inputs: list[TxInputModel]
    outputs: list[TxOutputModel]


class PeerRegisterRequest(BaseModel):
    peer_url: str


class ConsensusConfigRequest(BaseModel):
    mode: str
    difficulty: int | None = None
    stakes: dict[str, float] | None = None


def create_app(node: BlockchainNode) -> FastAPI:
    app = FastAPI(title=f"Blockchain Node ({node.node_id})")

    @app.get("/")
    def root() -> dict:
        return {
            "message": f"Blockchain Node {node.node_id} is running",
            "active_mode": node.active_mode,
            "docs": "/docs",
            "endpoints": ["/chain", "/utxos", "/transactions", "/blocks/produce", "/peers/register", "/consensus"],
        }

    @app.get("/chain")
    def get_chain() -> dict:
        return {
            "node_id": node.node_id,
            "length": len(node.chain),
            "consensus_mode": node.active_mode,
            "chain": [b.to_dict() for b in node.chain],
        }

    @app.get("/utxos")
    def get_utxos() -> dict:
        return {
            "utxos": node.utxo_summary(),
            "reward_address_balance": node.utxo_set.balance_of(node.reward_address),
        }

    @app.post("/transactions")
    def submit_transaction(req: SubmitTxRequest) -> dict:
        tx = Transaction(
            inputs=[TxInput(**i.model_dump()) for i in req.inputs],
            outputs=[TxOutput(**o.model_dump()) for o in req.outputs],
        )
        ok, info = node.add_transaction(tx)
        if not ok:
            raise HTTPException(status_code=400, detail=info)
        return {"status": "accepted", "tx_id": info, "mempool_size": len(node.mempool)}

    @app.post("/blocks/produce")
    def produce_block() -> dict:
        try:
            block = node.produce_block()
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"status": "sealed", "block": block.to_dict()}

    @app.post("/blocks/receive")
    def receive_block(payload: dict) -> dict:
        block = Block.from_dict(payload)
        if node.append_validated_block(block):
            return {"status": "appended", "index": block.index}
        # If behind or on a fork, attempt chain sync
        if node.resolve_conflicts():
            return {"status": "synced_longer_chain", "length": len(node.chain)}
        raise HTTPException(status_code=409, detail="Block rejected")

    @app.post("/peers/register")
    def register_peer(req: PeerRegisterRequest) -> dict:
        node.peers.add(req.peer_url.rstrip("/"))
        synced = node.resolve_conflicts()
        return {"peers": sorted(node.peers), "chain_updated": synced, "length": len(node.chain)}

    @app.post("/consensus")
    def update_consensus(req: ConsensusConfigRequest) -> dict:
        try:
            node.set_consensus(req.mode, difficulty=req.difficulty, stakes=req.stakes)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {
            "active_mode": node.active_mode,
            "pow_difficulty": node.pow_engine.difficulty,
            "pos_stakes": node.pos_engine.stakes,
        }

    return app