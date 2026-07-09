#!/usr/bin/env python3
"""
run_frontrun_attack.py  (Επίθεση #2 — Front-running / Transaction Ordering)
===========================================================================
Εκτελεί ένα ελεγχόμενο σενάριο front-running (Reactive outbid) σε δημοπρασία
SimpleAuction, στο ιδιωτικό δίκτυο QBFT_Besu_EduNet (chain 424242).

Σενάριο (βάσει οδηγιών καθηγητή, email 2026-07-03):
  Ο επιτιθέμενος ΠΑΡΑΤΗΡΕΙ την προσφορά του θύματος και υποβάλλει ΕΛΑΧΙΣΤΑ
  υψηλότερη ανταγωνιστική προσφορά, εκτοπίζοντάς το. Έτσι η ΣΕΙΡΑ/ΟΡΑΤΟΤΗΤΑ
  των συναλλαγών καθορίζει τον νικητή.

  ⚠️  Στο δίκτυο gasPrice≈0 → δεν υπάρχει priority-fee front-running. Το ordering
      επιτυγχάνεται ΕΛΕΓΧΟΜΕΝΑ (παρατήρηση + άμεση αντίδραση), όπως ζήτησε ο
      καθηγητής («controlled experimental scenario», όχι πλήρες mempool).

ΤΕΧΝΙΚΗ ΣΗΜΕΙΩΣΗ (read-lag): ο RPC proxy («uniwa») είναι load-balanced και
  ένα read αμέσως μετά από write μπορεί να δώσει ΠΑΛΙΑ τιμή. Γι' αυτό η υψηλότερη
  προσφορά παρακολουθείται ΝΤΕΤΕΡΜΙΝΙΣΤΙΚΑ στην Python (ενημερώνεται μόνο σε
  επιτυχημένη tx), και καταγράφονται ΜΟΝΟ επιτυχημένες συναλλαγές (status==1).

Δομή (N=23):
  Προθέρμανση : 5 νόμιμες συναλλαγές (Patient vs Doctor competitive bidding)
  6 γύροι     : ανά γύρο → Patient bid (normal) + Attacker front-run (attack) + Patient withdraw (normal)
  ─────────────────────────────────────────────────────────────────────────────
  Σύνολο      : 17 normal (label=0)  +  6 attack (label=1)  =  N=23

Έξοδος: frontrun_log.json  (χρησιμοποιείται από generate_frontrun_dataset.py)

Χρήση:
  pip install -r requirements.txt
  python run_frontrun_attack.py
"""

import json
import os
import sys
import time
from web3 import Web3
from dotenv import load_dotenv

# ─────────────────────────────────────────────────────────────────────────────
# 1. Φόρτωση ρυθμίσεων από .env (fallback στο .env της επίθεσης #1 — ίδια κλειδιά)
# ─────────────────────────────────────────────────────────────────────────────
load_dotenv()
_FALLBACK_ENV = os.path.join(
    os.path.dirname(__file__), "..", "attack-1-reentrancy", ".env")
if os.path.exists(_FALLBACK_ENV):
    load_dotenv(_FALLBACK_ENV, override=False)

RPC_URL  = os.getenv("RPC_URL",  "https://rpc.dimikog.org/rpc/")
CHAIN_ID = int(os.getenv("CHAIN_ID", "424242"))

AUCTION_ADDR = Web3.to_checksum_address(
    os.getenv("AUCTION_ADDR", "0xd4D1E4152d7Bca3764a63884C8F146091D7EB8E9"))

OWNER_ADDR    = Web3.to_checksum_address("0xef8C7E628D391d84A4251bFa68bA74CDF1334154")  # πωλητής
DOCTOR_ADDR   = Web3.to_checksum_address("0xc8436545656D4a887B35b5Bd8f109522DFf16716")  # νόμιμος ανταγωνιστής
PATIENT_ADDR  = Web3.to_checksum_address("0x972ee8F278ec56eB2f5aB46b6CbEb7BBb22A9cbc")  # ΘΥΜΑ (victim)
ATTACKER_ADDR = Web3.to_checksum_address("0x103c5986539F9b156bB8D1BD83D1a8d907C8027e")  # ΕΠΙΤΙΘΕΜΕΝΟΣ

DOCTOR_KEY   = os.getenv("DOCTOR_PRIVATE_KEY")
PATIENT_KEY  = os.getenv("PATIENT_PRIVATE_KEY")
ATTACKER_KEY = os.getenv("ATTACKER_PRIVATE_KEY")

missing = [n for n, v in [
    ("DOCTOR_PRIVATE_KEY",   DOCTOR_KEY),
    ("PATIENT_PRIVATE_KEY",  PATIENT_KEY),
    ("ATTACKER_PRIVATE_KEY", ATTACKER_KEY),
] if not v]
if missing:
    print(f"❌ Λείπουν από το .env: {', '.join(missing)}")
    sys.exit(1)

# ─────────────────────────────────────────────────────────────────────────────
# 2. Σύνδεση στο Besu (POA middleware για QBFT)
# ─────────────────────────────────────────────────────────────────────────────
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

print(f"✅ Συνδέθηκε | Chain ID: {w3.eth.chain_id} | Block: #{w3.eth.block_number}")

# ─────────────────────────────────────────────────────────────────────────────
# 3. ABI του SimpleAuction
# ─────────────────────────────────────────────────────────────────────────────
AUCTION_ABI = [
    {"inputs": [], "name": "highestBid",
     "outputs": [{"name": "", "type": "uint256"}],
     "stateMutability": "view", "type": "function"},
    {"inputs": [], "name": "highestBidder",
     "outputs": [{"name": "", "type": "address"}],
     "stateMutability": "view", "type": "function"},
    {"inputs": [], "name": "ended",
     "outputs": [{"name": "", "type": "bool"}],
     "stateMutability": "view", "type": "function"},
    {"inputs": [{"name": "", "type": "address"}], "name": "pendingReturns",
     "outputs": [{"name": "", "type": "uint256"}],
     "stateMutability": "view", "type": "function"},
    {"inputs": [], "name": "getContractBalance",
     "outputs": [{"name": "", "type": "uint256"}],
     "stateMutability": "view", "type": "function"},
    {"inputs": [], "name": "bid", "outputs": [],
     "stateMutability": "payable", "type": "function"},
    {"inputs": [], "name": "withdraw",
     "outputs": [{"name": "success", "type": "bool"}],
     "stateMutability": "nonpayable", "type": "function"},
    {"anonymous": False, "inputs": [
        {"indexed": True,  "name": "bidder", "type": "address"},
        {"indexed": False, "name": "amount", "type": "uint256"}],
     "name": "HighestBidIncreased", "type": "event"},
    {"anonymous": False, "inputs": [
        {"indexed": True,  "name": "previousBidder", "type": "address"},
        {"indexed": False, "name": "amount",         "type": "uint256"}],
     "name": "BidOutbid", "type": "event"},
    {"anonymous": False, "inputs": [
        {"indexed": True,  "name": "bidder", "type": "address"},
        {"indexed": False, "name": "amount", "type": "uint256"}],
     "name": "WithdrawalMade", "type": "event"},
]
auction = w3.eth.contract(address=AUCTION_ADDR, abi=AUCTION_ABI)

SETTLE_SEC = 1.0   # μικρή αναμονή μετά από κάθε tx για συγχρονισμό replicas

# ─────────────────────────────────────────────────────────────────────────────
# 4. Σταθερή ανάγνωση highestBid (defeat read-lag: 2 συμφωνούσες αναγνώσεις)
# ─────────────────────────────────────────────────────────────────────────────
def read_highest_stable(retries=6):
    last = None
    for _ in range(retries):
        try:
            cur = auction.functions.highestBid().call()
        except Exception:
            cur = None
        if cur is not None and cur == last:
            return cur
        last = cur
        time.sleep(SETTLE_SEC)
    return last if last is not None else 0

# ─────────────────────────────────────────────────────────────────────────────
# 5. Πυρήνας αποστολής transaction (ΔΕΝ κάνει logging — το αποφασίζει ο caller)
# ─────────────────────────────────────────────────────────────────────────────
tx_log = []

def _send(sender, key, contract_fn, value_wei=0):
    nonce     = w3.eth.get_transaction_count(sender, 'pending')
    gas_price = w3.eth.gas_price
    if gas_price is None:
        gas_price = 0
    tx = contract_fn.build_transaction({
        'from':     sender,
        'value':    int(value_wei),
        'gas':      300_000,
        'gasPrice': gas_price,
        'nonce':    nonce,
        'chainId':  CHAIN_ID,
    })
    signed  = w3.eth.account.sign_transaction(tx, key)
    raw_tx  = getattr(signed, 'raw_transaction', None) \
           or getattr(signed, 'rawTransaction', None)
    tx_hash = w3.eth.send_raw_transaction(raw_tx)
    receipt = w3.eth.wait_for_transaction_receipt(tx_hash, timeout=120)
    time.sleep(SETTLE_SEC)
    return tx_hash, receipt

def _log(tx_hash, receipt, sender, value_wei, label, description, meta):
    block = w3.eth.get_block(receipt.blockNumber)
    entry = {
        "tx_hash":      tx_hash.hex(),
        "block_number": receipt.blockNumber,
        "timestamp":    block.timestamp,
        "from_address": sender,
        "to_address":   receipt['to'],
        "value_eth":    float(w3.from_wei(int(value_wei), 'ether')),
        "gas_used":     receipt.gasUsed,
        "num_logs":     len(receipt.logs),
        "status":       receipt.status,
        "label":        label,
        "phase":        "attack" if label == 1 else "normal",
        "description":  description,
    }
    entry.update(meta)
    tx_log.append(entry)

# ─────────────────────────────────────────────────────────────────────────────
# 6. Υψηλού επιπέδου: place_bid (με retry-on-revert) και do_withdraw
# ─────────────────────────────────────────────────────────────────────────────
local_highest = 0   # ντετερμινιστική παρακολούθηση (wei)

def place_bid(sender, key, increment_wei, label, description_fmt, meta_base, is_frontrun):
    """
    Υποβάλλει προσφορά = local_highest + increment. Ενημερώνει το local_highest
    ΜΟΝΟ σε επιτυχία. Σε revert, επανασυγχρονίζει από την αλυσίδα και ξαναδοκιμάζει.
    description_fmt: callable(value_eth) -> str
    """
    global local_highest
    for attempt in (1, 2):
        observed = local_highest
        value    = local_highest + increment_wei
        value_eth = float(w3.from_wei(value, 'ether'))
        desc = description_fmt(value_eth)
        icon = "🎯 " if is_frontrun else ""
        print(f"  ⏳ {icon}{desc}")
        try:
            tx_hash, receipt = _send(sender, key, auction.functions.bid(), value_wei=value)
        except Exception as exc:
            print(f"     ⚠️  send απέτυχε: {exc}")
            local_highest = read_highest_stable()
            continue
        if receipt.status == 1:
            local_highest = value
            meta = dict(meta_base)
            meta.update({
                "function": "bid",
                "is_frontrun": is_frontrun,
                "observed_highest_eth": float(w3.from_wei(observed, 'ether')),
                "bid_increment_eth":    float(w3.from_wei(increment_wei, 'ether')),
            })
            _log(tx_hash, receipt, sender, value, label, desc, meta)
            print(f"     ✅ gas={receipt.gasUsed:,} | logs={len(receipt.logs)} "
                  f"| highestBid→{value_eth:.4f} EDU | block=#{receipt.blockNumber}")
            return True
        else:
            print(f"     ❌ revert (status=0) — επανασυγχρονισμός & retry")
            local_highest = read_highest_stable()
    print(f"     🛑 ΑΠΟΤΥΧΙΑ bid μετά από 2 προσπάθειες — διακοπή.")
    return False

def do_withdraw(sender, key, label, description, meta_base):
    print(f"  ⏳ {description}")
    try:
        tx_hash, receipt = _send(sender, key, auction.functions.withdraw())
    except Exception as exc:
        print(f"     ⚠️  withdraw send απέτυχε: {exc}")
        return False
    if receipt.status == 1:
        meta = dict(meta_base)
        meta.update({"function": "withdraw", "is_frontrun": False,
                     "observed_highest_eth": 0.0, "bid_increment_eth": 0.0})
        _log(tx_hash, receipt, sender, 0, label, description, meta)
        print(f"     ✅ gas={receipt.gasUsed:,} | logs={len(receipt.logs)} | block=#{receipt.blockNumber}")
        return True
    else:
        print(f"     ⚠️  withdraw revert (πιθανόν τίποτα προς ανάκτηση) — δεν καταγράφεται")
        return False

W  = w3.to_wei                     # συντόμευση
STEP_NORMAL   = W(0.002, 'ether')  # νόμιμη προσφορά: αισθητό βήμα
STEP_FRONTRUN = W(0.001, 'ether')  # front-run: ΕΛΑΧΙΣΤΟ βήμα (μόλις να κερδίσει)

# ─────────────────────────────────────────────────────────────────────────────
# 7. Αρχική κατάσταση
# ─────────────────────────────────────────────────────────────────────────────
print("\n" + "═" * 62)
print("📊  ΑΡΧΙΚΗ ΚΑΤΑΣΤΑΣΗ ΔΗΜΟΠΡΑΣΙΑΣ")
print("═" * 62)
if auction.functions.ended().call():
    print("❌ Η δημοπρασία έχει οριστικοποιηθεί (ended=true). Χρειάζεται νέο deploy.")
    sys.exit(1)
local_highest = read_highest_stable()
print(f"  highestBid    : {float(w3.from_wei(local_highest,'ether')):.4f} EDU")
print(f"  highestBidder : {auction.functions.highestBidder().call()}")

# Έλεγχος υπολοίπου θύματος (πρέπει να έχει χρηματοδοτηθεί)
pat_bal = float(w3.from_wei(w3.eth.get_balance(PATIENT_ADDR), 'ether'))
print(f"  Patient balance: {pat_bal:.4f} EDU")
if pat_bal < 0.05:
    print("  ⚠️  ΠΡΟΣΟΧΗ: το Patient έχει χαμηλό υπόλοιπο — τρέξε πρώτα το fund_patient.")

# ─────────────────────────────────────────────────────────────────────────────
# ██  ΠΡΟΘΕΡΜΑΝΣΗ — Νόμιμος ανταγωνισμός (Patient vs Doctor), χωρίς επίθεση
# ─────────────────────────────────────────────────────────────────────────────
print("\n" + "═" * 62)
print("📋  ΠΡΟΘΕΡΜΑΝΣΗ — ΝΟΜΙΜΕΣ ΠΡΟΣΦΟΡΕΣ (5 txs)")
print("═" * 62)

place_bid(PATIENT_ADDR, PATIENT_KEY, W(0.005, 'ether'), 0,
          lambda v: f"[W1] bid Patient {v:.4f} EDU (αρχική νόμιμη προσφορά)",
          {"round": 0}, is_frontrun=False)
place_bid(DOCTOR_ADDR, DOCTOR_KEY, W(0.003, 'ether'), 0,
          lambda v: f"[W2] bid Doctor {v:.4f} EDU (νόμιμος ανταγωνιστής)",
          {"round": 0}, is_frontrun=False)
do_withdraw(PATIENT_ADDR, PATIENT_KEY, 0,
            "[W3] withdraw Patient (ανάκτηση εκτοπισμένης προσφοράς)", {"round": 0})
place_bid(PATIENT_ADDR, PATIENT_KEY, W(0.003, 'ether'), 0,
          lambda v: f"[W4] bid Patient {v:.4f} EDU (νόμιμη προσφορά)",
          {"round": 0}, is_frontrun=False)
place_bid(DOCTOR_ADDR, DOCTOR_KEY, W(0.003, 'ether'), 0,
          lambda v: f"[W5] bid Doctor {v:.4f} EDU (νόμιμος ανταγωνιστής)",
          {"round": 0}, is_frontrun=False)

print(f"\n  💰 Μετά την προθέρμανση: highestBid={float(w3.from_wei(local_highest,'ether')):.4f} EDU")

# ─────────────────────────────────────────────────────────────────────────────
# ██  ΓΥΡΟΙ ΕΠΙΘΕΣΗΣ — Reactive outbid (6 γύροι)
# ─────────────────────────────────────────────────────────────────────────────
N_ROUNDS = 6
for r in range(1, N_ROUNDS + 1):
    print("\n" + "═" * 62)
    print(f"⚔️   ΓΥΡΟΣ {r}/{N_ROUNDS} — FRONT-RUNNING (Reactive outbid)")
    print("═" * 62)

    # (1) ΘΥΜΑ: νόμιμη προσφορά (αισθητό βήμα)
    place_bid(PATIENT_ADDR, PATIENT_KEY, STEP_NORMAL, 0,
              lambda v, r=r: f"[R{r}-1] bid Patient {v:.4f} EDU (θύμα — νόμιμη προσφορά)",
              {"round": r}, is_frontrun=False)

    # (2) ΕΠΙΘΕΣΗ: ο Attacker ΠΑΡΑΤΗΡΕΙ την προσφορά θύματος (local_highest) και
    #     υποβάλλει ΕΛΑΧΙΣΤΑ υψηλότερη → εκτοπίζει το θύμα (front-running)
    place_bid(ATTACKER_ADDR, ATTACKER_KEY, STEP_FRONTRUN, 1,
              lambda v, r=r: f"[R{r}-2] FRONT-RUN Attacker {v:.4f} EDU (+0.0010 πάνω από θύμα → εκτόπιση)",
              {"round": r}, is_frontrun=True)

    # (3) ΘΥΜΑ: ανακτά την εκτοπισμένη προσφορά του (withdraw)
    do_withdraw(PATIENT_ADDR, PATIENT_KEY, 0,
                f"[R{r}-3] withdraw Patient (ανάκτηση εκτοπισμένης προσφοράς μετά το front-run)",
                {"round": r})

    print(f"\n  📊 Γύρος {r} — highestBid={float(w3.from_wei(local_highest,'ether')):.4f} EDU")

# ─────────────────────────────────────────────────────────────────────────────
# 8. Τελικά αποτελέσματα
# ─────────────────────────────────────────────────────────────────────────────
final_winner = auction.functions.highestBidder().call()
attacker_won = (final_winner.lower() == ATTACKER_ADDR.lower())
normal_count = sum(1 for t in tx_log if t["label"] == 0)
attack_count = sum(1 for t in tx_log if t["label"] == 1)

print("\n" + "═" * 62)
print("📊  ΤΕΛΙΚΑ ΑΠΟΤΕΛΕΣΜΑΤΑ")
print("═" * 62)
print(f"  Καταγεγραμμένες tx  : {len(tx_log)}  (μόνο επιτυχημένες)")
print(f"  Normal  (label=0)   : {normal_count}")
print(f"  Attack  (label=1)   : {attack_count}")
print(f"  Τελική highestBid   : {float(w3.from_wei(local_highest,'ether')):.4f} EDU")
print(f"  Τελικός νικητής     : {final_winner}")
print(f"  {'✅ Ο ΕΠΙΤΙΘΕΜΕΝΟΣ ΚΕΡΔΙΣΕ (front-running επιτυχές)' if attacker_won else '⚠️  Ο επιτιθέμενος ΔΕΝ είναι ο τελικός νικητής — έλεγξε το log'}")

# ─────────────────────────────────────────────────────────────────────────────
# 9. Αποθήκευση frontrun_log.json
# ─────────────────────────────────────────────────────────────────────────────
output = {
    "network":  {"rpc": RPC_URL, "chain_id": CHAIN_ID},
    "contract": {"auction": AUCTION_ADDR},
    "roles": {"owner": OWNER_ADDR, "doctor": DOCTOR_ADDR,
              "patient": PATIENT_ADDR, "attacker": ATTACKER_ADDR},
    "summary": {
        "total_transactions": len(tx_log),
        "normal_count":       normal_count,
        "attack_count":       attack_count,
        "final_winner":       final_winner,
        "attacker_won":       attacker_won,
    },
    "transactions": tx_log,
}
with open("frontrun_log.json", "w", encoding="utf-8") as f:
    json.dump(output, f, indent=2, ensure_ascii=False)

print(f"\n💾 Αποθηκεύτηκε: frontrun_log.json  ({len(tx_log)} transactions)")
print("▶  Επόμενο βήμα : python generate_frontrun_dataset.py")
