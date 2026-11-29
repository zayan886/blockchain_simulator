from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

import requests
from ecdsa import SECP256k1, SigningKey

from core.crypto import sha256_hex
from core.utxo import pubkey_to_address

WALLET_FILE = Path("wallet_keys.json")


def load_wallets(path: Path = WALLET_FILE) -> dict[str, dict[str, str]]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def save_wallets(wallets: dict[str, dict[str, str]], path: Path = WALLET_FILE) -> None:
    path.write_text(json.dumps(wallets, indent=2), encoding="utf-8")


def create_wallet(alias: str, wallets: dict[str, dict[str, str]]) -> dict[str, str]:
    sk = SigningKey.generate(curve=SECP256k1, hashfunc=hashlib.sha256)
    priv_hex = sk.to_string().hex()
    pub_hex = sk.get_verifying_key().to_string().hex()
    addr = pubkey_to_address(pub_hex)
    record = {"alias": alias, "address": addr, "public_key": pub_hex, "private_key": priv_hex}
    wallets[alias] = record
    wallets[addr] = record
    return record


def sign_transaction_inputs(
    inputs: list[dict[str, Any]],
    outputs: list[dict[str, Any]],
    private_key_hex: str,
) -> list[dict[str, Any]]:
    unsigned_payload = {
        "inputs": [{"tx_id": i["tx_id"], "vout": int(i["vout"])} for i in inputs],
        "outputs": outputs,
        "is_coinbase": False,
    }
    digest_bytes = bytes.fromhex(sha256_hex(json.dumps(unsigned_payload, sort_keys=True)))
    sk = SigningKey.from_string(bytes.fromhex(private_key_hex), curve=SECP256k1, hashfunc=hashlib.sha256)
    pub_hex = sk.get_verifying_key().to_string().hex()
    sig_hex = sk.sign_digest(digest_bytes).hex()

    return [
        {
            "tx_id": inp["tx_id"],
            "vout": int(inp["vout"]),
            "signature": sig_hex,
            "public_key": pub_hex,
        }
        for inp in inputs
    ]


class NodeClient:
    def __init__(self, base_url: str) -> None:
        self.base_url = base_url.rstrip("/")

    def get_utxos(self) -> dict[str, Any]:
        resp = requests.get(f"{self.base_url}/utxos", timeout=5.0)
        resp.raise_for_status()
        return resp.json()

    def get_chain(self) -> dict[str, Any]:
        resp = requests.get(f"{self.base_url}/chain", timeout=5.0)
        resp.raise_for_status()
        return resp.json()

    def submit_tx(self, inputs: list[dict[str, Any]], outputs: list[dict[str, Any]]) -> tuple[bool, dict[str, Any]]:
        resp = requests.post(
            f"{self.base_url}/transactions",
            json={"inputs": inputs, "outputs": outputs},
            timeout=5.0,
        )
        try:
            data = resp.json()
        except ValueError:
            data = {"detail": resp.text}
        return resp.status_code == 200, data

    def produce_block(self) -> tuple[bool, dict[str, Any]]:
        resp = requests.post(f"{self.base_url}/blocks/produce", timeout=30.0)
        try:
            data = resp.json()
        except ValueError:
            data = {"detail": resp.text}
        return resp.status_code == 200, data

    def set_consensus(
        self,
        mode: str,
        difficulty: int | None = None,
        stakes: dict[str, float] | None = None,
    ) -> tuple[bool, dict[str, Any]]:
        payload: dict[str, Any] = {"mode": mode}
        if difficulty is not None:
            payload["difficulty"] = difficulty
        if stakes is not None:
            payload["stakes"] = stakes
        resp = requests.post(f"{self.base_url}/consensus", json=payload, timeout=5.0)
        try:
            data = resp.json()
        except ValueError:
            data = {"detail": resp.text}
        return resp.status_code == 200, data

    def register_peer(self, peer_url: str) -> tuple[bool, dict[str, Any]]:
        resp = requests.post(
            f"{self.base_url}/peers/register",
            json={"peer_url": peer_url},
            timeout=5.0,
        )
        try:
            data = resp.json()
        except ValueError:
            data = {"detail": resp.text}
        return resp.status_code == 200, data


def build_utxo_transfer(
    utxos: list[dict[str, Any]],
    sender_address: str,
    recipient_address: str,
    amount: float,
    private_key_hex: str,
    fee: float = 0.5,
) -> tuple[bool, str, list[dict[str, Any]], list[dict[str, Any]]]:
    if amount <= 0:
        return False, "Amount must be greater than 0.", [], []
    if fee < 0:
        return False, "Fee cannot be negative.", [], []
    if sender_address == recipient_address:
        return False, "Sender and recipient must be different.", [], []

    sender_utxos = [u for u in utxos if u["recipient"] == sender_address]
    needed = round(amount + fee, 8)
    selected: list[dict[str, Any]] = []
    gathered = 0.0

    for u in sender_utxos:
        selected.append(u)
        gathered = round(gathered + float(u["amount"]), 8)
        if gathered >= needed:
            break

    if gathered < needed:
        return (
            False,
            f"Insufficient UTXO balance for '{sender_address}': available={gathered:.4f}, required={needed:.4f}.",
            [],
            [],
        )

    raw_inputs = [{"tx_id": u["tx_id"], "vout": int(u["vout"])} for u in selected]
    outputs: list[dict[str, Any]] = [{"amount": round(amount, 8), "recipient": recipient_address}]
    change = round(gathered - needed, 8)
    if change > 0:
        outputs.append({"amount": change, "recipient": sender_address})

    signed_inputs = sign_transaction_inputs(raw_inputs, outputs, private_key_hex)
    return True, "ok", signed_inputs, outputs


def show_balances(utxos: list[dict[str, Any]], wallets: dict[str, dict[str, str]]) -> None:
    addr_to_alias = {
        rec["address"]: rec["alias"]
        for rec in wallets.values()
        if "address" in rec and "alias" in rec
    }
    balances: dict[str, float] = {}
    for u in utxos:
        addr = u["recipient"]
        balances[addr] = round(balances.get(addr, 0.0) + float(u["amount"]), 8)

    if not balances:
        print("No unspent outputs available.")
        return

    print("\n--- Live UTXO Balances ---")
    for addr in sorted(balances.keys()):
        label = f"{addr} ({addr_to_alias[addr]})" if addr in addr_to_alias else addr
        print(f"  {label:48s}: {balances[addr]:10.4f}")


def interactive_loop(client: NodeClient, default_fee: float) -> None:
    wallets = load_wallets()
    print(f"Connected to {client.base_url}")
    print("Commands: keygen | wallets | send | balances | mine | consensus | peer | chain | help | quit")

    while True:
        try:
            cmd = input("\ncli> ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            print("\nExiting CLI.")
            break

        if not cmd:
            continue
        if cmd in ("quit", "exit", "q"):
            print("Exiting CLI.")
            break
        if cmd == "help":
            print("  keygen    - Generate a new SECP256k1 keypair & address for an alias")
            print("  wallets   - List saved local wallets (alias -> address)")
            print("  send      - Build, sign with ECDSA, and submit a UTXO transfer")
            print("  balances  - Show live UTXO balances by address")
            print("  mine      - Seal a new block on this node")
            print("  consensus - Switch consensus between 'pow' and 'pos'")
            print("  peer      - Register a peer URL and sync chain")
            print("  chain     - Show chain summary")
            continue

        try:
            if cmd == "keygen":
                alias = input("Wallet alias (e.g. campus_grid, ewaste_hub): ").strip()
                if not alias:
                    print("[Error] Alias cannot be empty.")
                    continue
                rec = create_wallet(alias, wallets)
                save_wallets(wallets)
                print(f"[Created] alias={rec['alias']} | address={rec['address']}")

            elif cmd == "wallets":
                seen: set[str] = set()
                for rec in wallets.values():
                    addr = rec["address"]
                    if addr not in seen:
                        seen.add(addr)
                        print(f"  {rec['alias']:16s} -> {addr}")
                if not seen:
                    print("No local wallets yet. Run 'keygen' first.")

            elif cmd == "balances":
                data = client.get_utxos()
                show_balances(data.get("utxos", []), wallets)

            elif cmd == "send":
                sender_input = input("Sender alias or address: ").strip()
                recipient_input = input("Recipient alias or address: ").strip()
                raw_amount = input("Amount to send: ").strip()
                raw_fee = input(f"Fee [{default_fee}]: ").strip()

                sender_rec = wallets.get(sender_input)
                if not sender_rec or "private_key" not in sender_rec:
                    print(f"[Error] No local private key found for '{sender_input}'. Generate it via 'keygen'.")
                    continue

                sender_addr = sender_rec["address"]
                recipient_addr = wallets[recipient_input]["address"] if recipient_input in wallets else recipient_input
                amount = float(raw_amount)
                fee = float(raw_fee) if raw_fee else default_fee

                utxo_resp = client.get_utxos()
                ok, msg, inputs, outputs = build_utxo_transfer(
                    utxos=utxo_resp.get("utxos", []),
                    sender_address=sender_addr,
                    recipient_address=recipient_addr,
                    amount=amount,
                    private_key_hex=sender_rec["private_key"],
                    fee=fee,
                )
                if not ok:
                    print(f"[Error] {msg}")
                    continue

                print("\nSigned Transaction Ready:")
                print(f"  From: {sender_addr}")
                print(f"  To:   {recipient_addr} ({amount})")
                print(f"  Sig:  {inputs[0]['signature'][:24]}...")
                confirm = input("Submit transaction? [Y/n]: ").strip().lower()
                if confirm in ("", "y", "yes"):
                    submitted, res = client.submit_tx(inputs, outputs)
                    if submitted:
                        print(f"[Accepted] tx_id={res.get('tx_id')} | mempool_size={res.get('mempool_size')}")
                    else:
                        print(f"[Rejected] {res.get('detail', res)}")
                else:
                    print("Cancelled.")

            elif cmd == "mine":
                ok, res = client.produce_block()
                if ok:
                    blk = res.get("block", {})
                    print(f"[Sealed] index={blk.get('index')} mode={blk.get('consensus_mode')} hash={str(blk.get('hash', ''))[:16]}...")
                else:
                    print(f"[Failed] {res.get('detail', res)}")

            elif cmd == "consensus":
                mode = input("Mode ('pow' or 'pos'): ").strip().lower()
                diff_str = input("PoW difficulty (blank to keep): ").strip()
                stakes_str = input("PoS stakes JSON (blank to keep): ").strip()
                difficulty = int(diff_str) if diff_str else None
                stakes = json.loads(stakes_str) if stakes_str else None
                ok, res = client.set_consensus(mode, difficulty=difficulty, stakes=stakes)
                print("[Updated]" if ok else "[Error]", res)

            elif cmd == "peer":
                peer_url = input("Peer URL: ").strip()
                ok, res = client.register_peer(peer_url)
                print("[Peer Sync]" if ok else "[Error]", res)

            elif cmd == "chain":
                data = client.get_chain()
                chain = data.get("chain", [])
                latest = chain[-1] if chain else {}
                print(f"node={data.get('node_id')} | length={data.get('length')} | tip_hash={str(latest.get('hash', ''))[:16]}...")

            else:
                print(f"Unknown command '{cmd}'. Type 'help' for options.")

        except ValueError as exc:
            print(f"[Input Error] {exc}")
        except requests.RequestException as exc:
            print(f"[Network Error] {exc}")


def main() -> None:
    parser = argparse.ArgumentParser(description="ECDSA-Signed UTXO Wallet & Node CLI")
    parser.add_argument("--node-url", default="http://127.0.0.1:8001")
    parser.add_argument("--fee", type=float, default=0.5)
    args = parser.parse_args()
    interactive_loop(NodeClient(args.node_url), default_fee=args.fee)


if __name__ == "__main__":
    main()