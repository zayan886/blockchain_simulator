# Custom Blockchain & Consensus Simulator (Python + FastAPI)

A modular blockchain simulator built from scratch in Python using **FastAPI**, **Merkle trees**, **UTXO ledger accounting with ECDSA (`SECP256k1`) signature verification**, **pluggable Proof-of-Work (PoW) and Proof-of-Stake (PoS) consensus**, and an **interactive CLI wallet**.

---

## Features

* **Merkle Trees & Inclusion Proofs (`core/crypto.py`):** Builds SHA-256 Merkle trees with odd-leaf duplication, computes `merkle_root`, and generates/verifies $O(\log n)$ inclusion proofs (`ProofStep` with `"L"` / `"R"` directions).
* **UTXO Model & ECDSA Signatures (`core/utxo.py`):** Tracks unspent `(tx_id, vout)` outputs, enforces input/output conservation and fee calculation, blocks mempool/chain double-spends, derives `addr_...` addresses from `SECP256k1` public keys, and verifies ECDSA signatures against the canonical unsigned transaction digest.
* **Block Binding (`core/block.py`):** Binds block index, `previous_hash`, `merkle_root`, `timestamp`, `consensus_mode`, `nonce`, and `proposer` into each block hash.
* **Switchable Consensus (`consensus/`):**
* **Proof-of-Work (`PoWEngine`):** Mines a `nonce` until the block hash starts with `"0" * difficulty`.
* **Proof-of-Stake (`PoSEngine`):** Deterministically selects a stake-weighted block `proposer` seeded by `previous_hash` and block `index`.


* **Multi-Node P2P API (`network/node.py`, `network/api.py`):** Supports transaction submission, block sealing, peer block broadcasts, chain validation, and longest-chain conflict resolution with mempool cleanup.
* **Interactive CLI Wallet & Scenario Runner (`cli_wallet.py`, `sim_real_world.py`, `demo_test.py`):** Generates keypairs in `wallet_keys.json`, selects UTXOs with change calculation, signs transfers with ECDSA, and runs smoke/scenario tests.

---

## Project Structure

```text
blockchain_sim/
├── core/
│   ├── crypto.py          # SHA-256 helpers, MerkleTree, ProofStep
│   ├── utxo.py            # ECDSA sign/verify, TxInput, TxOutput, Transaction, UTXOSet
│   └── block.py           # Block header, Merkle root binding, serialization
├── consensus/
│   ├── base.py            # Abstract ConsensusEngine interface
│   ├── pow.py             # Proof-of-Work engine
│   └── pos.py             # Stake-weighted Proof-of-Stake engine
├── network/
│   ├── node.py            # Node state, mempool, UTXO validation, peer sync
│   └── api.py             # FastAPI REST endpoints
├── cli_wallet.py          # Interactive CLI wallet with keygen, signing, and node controls
├── demo_test.py           # Local smoke test script
├── sim_real_world.py      # Simulated campus credit & e-waste ledger scenario
└── main.py                # CLI entry point to launch FastAPI nodes

```

---

## Installation

```bash
pip install fastapi uvicorn pydantic requests ecdsa

```

---

## Quick Start

### 1. Run the Smoke Test

```bash
python demo_test.py

```

### 2. Start FastAPI Nodes

Run two or more nodes on separate ports:

```bash
python main.py --node-id node_1 --port 8001 --address addr_node_1 --consensus pow --difficulty 3
python main.py --node-id node_2 --port 8002 --address addr_node_2 --consensus pow --difficulty 3

```

### 3. Use the Interactive CLI Wallet

In another terminal, connect to `node_1`:

```bash
python cli_wallet.py --node-url http://127.0.0.1:8001 --fee 0.5

```

Available commands inside `cli_wallet.py`:

* `keygen` — Generate a `SECP256k1` keypair and `addr_...` address saved to `wallet_keys.json`.
* `wallets` — List locally saved wallet aliases and addresses.
* `balances` — Aggregate live unspent outputs by address.
* `send` — Select UTXOs, compute change, sign inputs with ECDSA, and submit to `/transactions`.
* `mine` — Seal pending transactions into a new block via `/blocks/produce`.
* `consensus` — Switch between `pow` and `pos`, adjust difficulty, or update validator stakes.
* `peer` — Register a peer node URL and resolve chain conflicts.
* `chain` — Display node ID, chain length, active consensus mode, and tip block hash.

---

## API Endpoints

| Method | Endpoint | Description |
| --- | --- | --- |
| `GET` | `/chain` | Return full chain, length, node ID, and active consensus mode |
| `GET` | `/utxos` | Return live unspent outputs and reward address balance |
| `POST` | `/transactions` | Validate UTXO inputs, signatures, and fees; add to mempool |
| `POST` | `/blocks/produce` | Seal a candidate block using active consensus and broadcast to peers |
| `POST` | `/blocks/receive` | Append a valid incoming block or trigger longest-chain sync |
| `POST` | `/peers/register` | Register a peer URL and sync if a longer valid chain exists |
| `POST` | `/consensus` | Switch consensus mode (`pow` / `pos`) and update parameters |

---

## Roadmap & Next Improvements

* Add automated `pytest` unit and integration tests for ECDSA forgery rejection, Merkle proofs, and fork resolution.
* Add PoS validator stake deposits and slashing rules for invalid blocks or double-signing.
* Persist chain and UTXO state to disk (SQLite or JSON snapshots) across restarts.
