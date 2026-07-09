#!/usr/bin/env python3
"""
generate_frontrun_dataset.py  (Επίθεση #2 — Front-running)
==========================================================
Φορτώνει το frontrun_log.json (από run_frontrun_attack.py) και εμπλουτίζει
κάθε transaction με on-chain δεδομένα, χρησιμοποιώντας το ΙΔΙΟ RPC pipeline
με την επίθεση #1 (reentrancy):

  • balance του contract δημοπρασίας πριν/μετά + delta
  • αριθμός εσωτερικών κλήσεων (internal calls)
  • decoded function name από το input data
  • αριθμός events

ΕΠΙΠΛΕΟΝ features ειδικά για front-running (το «αποτύπωμα» του ordering attack):
  • bid_increment_eth    : πόσο ξεπερνά την προηγούμενη υψηλότερη προσφορά
                           (front-run = ΕΛΑΧΙΣΤΟ βήμα)
  • reaction_time_sec    : δευτερόλεπτα από την προηγούμενη προσφορά
                           (front-run = ΑΜΕΣΗ αντίδραση)
  • blocks_since_prev_bid: απόσταση σε blocks από την προηγούμενη προσφορά
  • outbids_previous     : αν η προσφορά εκτόπισε προηγούμενο πλειοδότη
  • observed_highest_eth : η τιμή που «παρατήρησε» ο δράστης πριν προσφέρει

Έξοδος: frontrun_dataset.csv  (ίδιο στήλες-πυρήνα με reentrancy_dataset.csv
        + οι παραπάνω front-running στήλες)

Χρήση:
  python generate_frontrun_dataset.py
"""

import csv
import json
import os
import sys
import requests
from web3 import Web3
from dotenv import load_dotenv

# ─────────────────────────────────────────────────────────────────────────────
# 1. Ρυθμίσεις
# ─────────────────────────────────────────────────────────────────────────────
load_dotenv()
_FALLBACK_ENV = os.path.join(
    os.path.dirname(__file__), "..", "attack-1-reentrancy", ".env")
if os.path.exists(_FALLBACK_ENV):
    load_dotenv(_FALLBACK_ENV, override=False)

RPC_URL      = os.getenv("RPC_URL",  "https://rpc.dimikog.org/rpc/")
CHAIN_ID     = int(os.getenv("CHAIN_ID", "424242"))
EXPLORER     = "https://blockexplorer.dimikog.org"
AUCTION_ADDR = Web3.to_checksum_address("0xd4D1E4152d7Bca3764a63884C8F146091D7EB8E9")

w3 = Web3(Web3.HTTPProvider(RPC_URL))
try:
    from web3.middleware import ExtraDataToPOAMiddleware
    w3.middleware_onion.inject(ExtraDataToPOAMiddleware, layer=0)
except ImportError:
    from web3.middleware import geth_poa_middleware
    w3.middleware_onion.inject(geth_poa_middleware, layer=0)

if not w3.is_connected():
    print(f"❌ Αδύνατη σύνδεση στο {RPC_URL}")
    sys.exit(1)

# ─────────────────────────────────────────────────────────────────────────────
# 2. Χάρτης function selectors → ονόματα
# ─────────────────────────────────────────────────────────────────────────────
SELECTOR_MAP = {}
_signatures = [
    ("bid()",        "bid"),
    ("withdraw()",   "withdraw"),
    ("auctionEnd()", "auctionEnd"),
]
for sig, name in _signatures:
    sel = w3.keccak(text=sig)[:4].hex()
    SELECTOR_MAP[sel] = name


def decode_function(input_hex: str) -> str:
    if not input_hex or input_hex in ("0x", ""):
        return "receive/fallback"
    raw = input_hex.lstrip("0x")
    if len(raw) < 8:
        return "receive/fallback"
    sel = raw[:8]
    return SELECTOR_MAP.get(sel, f"unknown(0x{sel})")


# ─────────────────────────────────────────────────────────────────────────────
# 3. Εσωτερικές κλήσεις (Blockscout API → trace_transaction RPC → fallback -1)
# ─────────────────────────────────────────────────────────────────────────────
def get_internal_call_count(tx_hash: str) -> int:
    try:
        url  = f"{EXPLORER}/api/v2/transactions/{tx_hash}/internal-transactions"
        resp = requests.get(url, timeout=10)
        if resp.status_code == 200:
            return len(resp.json().get("items", []))
    except Exception:
        pass
    try:
        result = w3.provider.make_request("trace_transaction", [tx_hash])
        if "result" in result and isinstance(result["result"], list):
            return len(result["result"])
    except Exception:
        pass
    return -1


# ─────────────────────────────────────────────────────────────────────────────
# 4. Balance του contract δημοπρασίας σε συγκεκριμένο block
# ─────────────────────────────────────────────────────────────────────────────
def auction_balance_at(block_number: int):
    try:
        wei = w3.eth.get_balance(AUCTION_ADDR, block_identifier=block_number)
        return round(float(w3.from_wei(wei, 'ether')), 6)
    except Exception:
        return None


# ─────────────────────────────────────────────────────────────────────────────
# 5. Φόρτωση frontrun_log.json
# ─────────────────────────────────────────────────────────────────────────────
LOG_PATH = "frontrun_log.json"
if not os.path.exists(LOG_PATH):
    print(f"❌ Δεν βρέθηκε {LOG_PATH}. Τρέξε πρώτα: python run_frontrun_attack.py")
    sys.exit(1)

with open(LOG_PATH, "r", encoding="utf-8") as f:
    log_data = json.load(f)

transactions = log_data["transactions"]
print(f"📂 Φορτώθηκε {LOG_PATH}: {len(transactions)} transactions")
print(f"⏳ Εμπλουτισμός με on-chain δεδομένα...\n")

# ─────────────────────────────────────────────────────────────────────────────
# 6. Εμπλουτισμός κάθε transaction
#    Τα relational features υπολογίζονται σε σχέση με την προηγούμενη ΠΡΟΣΦΟΡΑ (bid)
# ─────────────────────────────────────────────────────────────────────────────
rows = []
prev_bid_ts    = None   # timestamp προηγούμενου bid
prev_bid_block = None   # block προηγούμενου bid

for i, tx in enumerate(transactions, start=1):
    tx_hash = tx["tx_hash"]
    print(f"  [{i:>2}/{len(transactions)}] {tx['description']}")

    # --- Full transaction (για input data) ---
    try:
        full_tx   = w3.eth.get_transaction(tx_hash)
        input_raw = full_tx.input
        input_hex = "0x" + input_raw.hex() if isinstance(input_raw, (bytes, bytearray)) \
                    else str(input_raw)
    except Exception:
        input_hex = "0x"
    func_name = decode_function(input_hex)

    # --- Balances contract πριν/μετά ---
    block_num  = tx["block_number"]
    bal_before = auction_balance_at(block_num - 1)
    bal_after  = auction_balance_at(block_num)
    bal_delta  = round(bal_after - bal_before, 6) \
                 if (bal_before is not None and bal_after is not None) else None

    internal_calls = get_internal_call_count(tx_hash)

    # --- Relational front-running features (μόνο για bids) ---
    is_bid = (tx.get("function") == "bid")
    if is_bid and prev_bid_ts is not None:
        reaction_time_sec = tx["timestamp"] - prev_bid_ts
        blocks_since_prev = block_num - prev_bid_block
    else:
        reaction_time_sec = None
        blocks_since_prev = None

    # outbids_previous: μια προσφορά εκτοπίζει προηγούμενο πλειοδότη όταν το
    # balance του contract αυξάνεται κατά value ΑΛΛΑ υπήρχε ήδη προηγούμενη προσφορά.
    # Πρακτικά: όλα τα bids μετά το πρώτο εκτοπίζουν κάποιον.
    outbids_previous = bool(is_bid and prev_bid_ts is not None)

    rows.append({
        # ── Ταυτότητα transaction ──
        "tx_index":            i,
        "tx_hash":             tx_hash,
        "block_number":        block_num,
        "timestamp":           tx["timestamp"],
        "round":               tx.get("round"),

        # ── Αποστολέας / παραλήπτης ──
        "from_address":        tx["from_address"],
        "to_address":          tx["to_address"],

        # ── Ποσά ──
        "value_eth":           tx["value_eth"],
        "gas_used":            tx["gas_used"],

        # ── Ανάλυση συμπεριφοράς (κοινά με reentrancy) ──
        "function_name":       func_name,
        "num_events":          tx["num_logs"],
        "internal_call_count": internal_calls,

        # ── Κατάσταση contract δημοπρασίας ──
        "auction_balance_before": bal_before,
        "auction_balance_after":  bal_after,
        "balance_delta_eth":      bal_delta,

        # ── FRONT-RUNNING features (το «αποτύπωμα» του ordering attack) ──
        "observed_highest_eth": tx.get("observed_highest_eth"),
        "bid_increment_eth":    tx.get("bid_increment_eth"),   # front-run = ΕΛΑΧΙΣΤΟ
        "reaction_time_sec":    reaction_time_sec,             # front-run = ΑΜΕΣΟ
        "blocks_since_prev_bid": blocks_since_prev,
        "outbids_previous":     outbids_previous,

        # ── Αποτέλεσμα ──
        "status":              tx["status"],

        # ── Ετικέτα (για ML) ──
        "phase":               tx["phase"],       # "normal" | "attack"
        "label":               tx["label"],       # 0=normal | 1=attack (front-run)

        # ── Περιγραφή ──
        "description":         tx["description"],
    })

    # Ενημέρωση δεικτών προηγούμενης προσφοράς
    if is_bid:
        prev_bid_ts    = tx["timestamp"]
        prev_bid_block = block_num

# ─────────────────────────────────────────────────────────────────────────────
# 7. Αποθήκευση CSV
# ─────────────────────────────────────────────────────────────────────────────
CSV_PATH = "frontrun_dataset.csv"
fieldnames = list(rows[0].keys())

with open(CSV_PATH, "w", newline="", encoding="utf-8-sig") as f:
    writer = csv.DictWriter(f, fieldnames=fieldnames)
    writer.writeheader()
    writer.writerows(rows)

# ─────────────────────────────────────────────────────────────────────────────
# 8. Σύνοψη
# ─────────────────────────────────────────────────────────────────────────────
normal_rows = [r for r in rows if r["label"] == 0]
attack_rows = [r for r in rows if r["label"] == 1]

print(f"\n{'═'*62}")
print(f"✅  Dataset αποθηκεύτηκε: {CSV_PATH}")
print(f"{'═'*62}")
print(f"  Σύνολο γραμμών  : {len(rows)}")
print(f"  Normal (label=0): {len(normal_rows)}")
print(f"  Attack (label=1): {len(attack_rows)}")

def _avg(items):
    items = [x for x in items if x is not None]
    return sum(items) / len(items) if items else None

if attack_rows:
    print(f"\n  📌 Front-run (attack) transactions — μέσοι όροι:")
    print(f"     bid_increment_eth : {_avg([r['bid_increment_eth'] for r in attack_rows])}")
    print(f"     reaction_time_sec : {_avg([r['reaction_time_sec'] for r in attack_rows])}")
    print(f"     gas_used          : {_avg([r['gas_used'] for r in attack_rows]):,.0f}")

normal_bids = [r for r in normal_rows if r["function_name"] == "bid"]
if normal_bids:
    print(f"\n  📌 Normal bids — μέσοι όροι:")
    print(f"     bid_increment_eth : {_avg([r['bid_increment_eth'] for r in normal_bids])}")
    print(f"     reaction_time_sec : {_avg([r['reaction_time_sec'] for r in normal_bids])}")

print(f"\n  Columns: {', '.join(fieldnames)}")
print(f"\n  💡 Το CSV ανοίγει κατευθείαν στο Excel (UTF-8 BOM).")
