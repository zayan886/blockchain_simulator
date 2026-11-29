from __future__ import annotations

import hashlib
from ecdsa import SECP256k1, SigningKey

from cli_wallet import sign_transaction_inputs
from consensus.pos import PoSEngine
from consensus.pow import PoWEngine
from core.crypto import MerkleTree
from core.utxo import Transaction, TxInput, TxOutput, pubkey_to_address
from network.node import BlockchainNode

# 1. Merkle proof check
leaves = [f"tx_hash_{i}" for i in range(5)]
tree = MerkleTree(leaves)
proof = tree.get_proof(2)
assert MerkleTree.verify_proof(leaves[2], proof, tree.root)
assert not MerkleTree.verify_proof("tampered_tx", proof, tree.root)

# 2. Node setup & UTXO transfer with ECDSA keypairs
alice_sk = SigningKey.generate(curve=SECP256k1, hashfunc=hashlib.sha256)
alice_priv = alice_sk.to_string().hex()
alice_pub = alice_sk.get_verifying_key().to_string().hex()
alice_addr = pubkey_to_address(alice_pub)

bob_sk = SigningKey.generate(curve=SECP256k1, hashfunc=hashlib.sha256)
bob_pub = bob_sk.get_verifying_key().to_string().hex()
bob_addr = pubkey_to_address(bob_pub)

node_a = BlockchainNode(node_id="n1", reward_address=alice_addr, active_mode="pow", pow_engine=PoWEngine(difficulty=2))
node_b = BlockchainNode(node_id="n2", reward_address=bob_addr, active_mode="pow", pow_engine=PoWEngine(difficulty=2))
node_a.peers.add("http://local_b")

genesis_tx = node_a.chain[0].transactions[0]
raw_inputs = [{"tx_id": genesis_tx.tx_id, "vout": 0}]
outputs = [{"amount": 40.0, "recipient": bob_addr}, {"amount": 59.5, "recipient": alice_addr}]
signed_inputs_dicts = sign_transaction_inputs(raw_inputs, outputs, alice_priv)

tx1 = Transaction(
    inputs=[TxInput(**i) for i in signed_inputs_dicts],
    outputs=[TxOutput(**o) for o in outputs],
)
ok, _ = node_a.add_transaction(tx1)
assert ok

# Reject double-spend of the same UTXO in mempool
dup_outputs = [{"amount": 10.0, "recipient": bob_addr}]
dup_signed_inputs = sign_transaction_inputs(raw_inputs, dup_outputs, alice_priv)
dup_tx = Transaction(
    inputs=[TxInput(**i) for i in dup_signed_inputs],
    outputs=[TxOutput(**o) for o in dup_outputs],
)
ok_dup, reason = node_a.add_transaction(dup_tx)
assert not ok_dup and "mempool" in reason

# 3. Seal block under PoW, then switch to PoS
b1 = node_a.produce_block()
assert b1.consensus_mode == "pow" and b1.hash.startswith("00")

node_a.set_consensus("pos", stakes={"validator_a": 80.0, "validator_b": 20.0})
b2 = node_a.produce_block()
assert b2.consensus_mode == "pos" and b2.proposer is not None

# Sync node_b via chain validation
node_b.set_consensus("pos", stakes={"validator_a": 80.0, "validator_b": 20.0})
valid, new_utxo = node_b.validate_chain(node_a.chain)
assert valid and new_utxo is not None
node_b.chain = list(node_a.chain)
node_b.utxo_set = new_utxo
assert round(node_b.utxo_set.balance_of(bob_addr), 2) == 40.0
print("All smoke tests passed.")
