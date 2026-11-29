from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

from ecdsa import BadSignatureError, SECP256k1, SigningKey, VerifyingKey

from core.crypto import sha256_hex


def pubkey_to_address(public_key_hex: str) -> str:
    """Derive a deterministic short address from a hex-encoded SECP256k1 public key."""
    return "addr_" + sha256_hex(bytes.fromhex(public_key_hex))[:32]


def verify_ecdsa_signature(public_key_hex: str, signature_hex: str, message_hex: str) -> bool:
    try:
        vk = VerifyingKey.from_string(bytes.fromhex(public_key_hex), curve=SECP256k1, hashfunc=hashlib.sha256)
        return vk.verify_digest(bytes.fromhex(signature_hex), bytes.fromhex(message_hex))
    except (BadSignatureError, ValueError, TypeError):
        return False


def sign_message_hex(private_key_hex: str, message_hex: str) -> tuple[str, str]:
    sk = SigningKey.from_string(bytes.fromhex(private_key_hex), curve=SECP256k1, hashfunc=hashlib.sha256)
    vk_hex = sk.get_verifying_key().to_string().hex()
    sig_hex = sk.sign_digest(bytes.fromhex(message_hex)).hex()
    return vk_hex, sig_hex


@dataclass(frozen=True)
class TxInput:
    tx_id: str
    vout: int
    signature: str = ""
    public_key: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "tx_id": self.tx_id,
            "vout": self.vout,
            "signature": self.signature,
            "public_key": self.public_key,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TxInput:
        return cls(
            tx_id=data["tx_id"],
            vout=int(data["vout"]),
            signature=data.get("signature", ""),
            public_key=data.get("public_key", ""),
        )


@dataclass(frozen=True)
class TxOutput:
    amount: float
    recipient: str

    def to_dict(self) -> dict[str, Any]:
        return {"amount": self.amount, "recipient": self.recipient}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TxOutput:
        return cls(amount=float(data["amount"]), recipient=data["recipient"])


@dataclass
class Transaction:
    inputs: list[TxInput]
    outputs: list[TxOutput]
    is_coinbase: bool = False
    tx_id: str = ""

    def __post_init__(self) -> None:
        if not self.tx_id:
            self.tx_id = self.compute_id()

    def unsigned_payload(self) -> dict[str, Any]:
        return {
            "inputs": [{"tx_id": i.tx_id, "vout": i.vout} for i in self.inputs],
            "outputs": [out.to_dict() for out in self.outputs],
            "is_coinbase": self.is_coinbase,
        }

    def signing_digest(self) -> str:
        return sha256_hex(json.dumps(self.unsigned_payload(), sort_keys=True))

    def payload_dict(self) -> dict[str, Any]:
        return {
            "inputs": [inp.to_dict() for inp in self.inputs],
            "outputs": [out.to_dict() for out in self.outputs],
            "is_coinbase": self.is_coinbase,
        }

    def compute_id(self) -> str:
        return sha256_hex(json.dumps(self.payload_dict(), sort_keys=True))

    def sign_inputs(self, private_key_hex: str) -> None:
        digest_hex = self.signing_digest()
        pub_hex, sig_hex = sign_message_hex(private_key_hex, digest_hex)
        self.inputs = [
            TxInput(tx_id=inp.tx_id, vout=inp.vout, signature=sig_hex, public_key=pub_hex)
            for inp in self.inputs
        ]
        self.tx_id = self.compute_id()

    def to_dict(self) -> dict[str, Any]:
        return {**self.payload_dict(), "tx_id": self.tx_id}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Transaction:
        tx = cls(
            inputs=[TxInput.from_dict(i) for i in data.get("inputs", [])],
            outputs=[TxOutput.from_dict(o) for o in data.get("outputs", [])],
            is_coinbase=bool(data.get("is_coinbase", False)),
            tx_id=data.get("tx_id", ""),
        )
        tx.tx_id = tx.compute_id()
        return tx

    @classmethod
    def create_coinbase(cls, recipient: str, reward: float, block_index: int) -> Transaction:
        return cls(
            inputs=[TxInput(tx_id=f"coinbase_{block_index}", vout=0, signature="coinbase", public_key="coinbase")],
            outputs=[TxOutput(amount=reward, recipient=recipient)],
            is_coinbase=True,
        )


@dataclass
class UTXOSet:
    utxos: dict[tuple[str, int], TxOutput] = field(default_factory=dict)

    def clone(self) -> UTXOSet:
        return UTXOSet(utxos=dict(self.utxos))

    def balance_of(self, address: str) -> float:
        return sum(out.amount for out in self.utxos.values() if out.recipient == address)

    @staticmethod
    def _owns_utxo(utxo_recipient: str, public_key_hex: str) -> bool:
        if not public_key_hex:
            return False
        return utxo_recipient == public_key_hex or utxo_recipient == pubkey_to_address(public_key_hex)

    def validate_tx(self, tx: Transaction, mempool_spent: set[tuple[str, int]] | None = None) -> tuple[bool, str, float]:
        if tx.compute_id() != tx.tx_id:
            return False, "Invalid transaction ID", 0.0
        if not tx.outputs or any(out.amount <= 0 for out in tx.outputs):
            return False, "Outputs must have positive amounts", 0.0

        if tx.is_coinbase:
            return True, "ok", 0.0

        if not tx.inputs:
            return False, "Non-coinbase transaction requires inputs", 0.0

        spent_in_tx: set[tuple[str, int]] = set()
        input_sum = 0.0
        mempool_spent = mempool_spent or set()
        digest_hex = tx.signing_digest()

        for inp in tx.inputs:
            key = (inp.tx_id, inp.vout)
            if key in spent_in_tx:
                return False, f"Duplicate input {key} within transaction", 0.0
            if key in mempool_spent:
                return False, f"Input {key} already spent in mempool", 0.0
            if key not in self.utxos:
                return False, f"Referenced UTXO {key} is missing or already spent", 0.0

            utxo_out = self.utxos[key]
            if not self._owns_utxo(utxo_out.recipient, inp.public_key):
                return False, f"Public key does not own UTXO {key}", 0.0
            if not verify_ecdsa_signature(inp.public_key, inp.signature, digest_hex):
                return False, f"Invalid ECDSA signature on input {key}", 0.0

            spent_in_tx.add(key)
            input_sum += utxo_out.amount

        output_sum = sum(out.amount for out in tx.outputs)
        if input_sum < output_sum:
            return False, f"Insufficient funds: inputs={input_sum} < outputs={output_sum}", 0.0

        fee = round(input_sum - output_sum, 8)
        return True, "ok", fee

    def apply_tx(self, tx: Transaction) -> None:
        if not tx.is_coinbase:
            for inp in tx.inputs:
                self.utxos.pop((inp.tx_id, inp.vout), None)
        for idx, out in enumerate(tx.outputs):
            self.utxos[(tx.tx_id, idx)] = out