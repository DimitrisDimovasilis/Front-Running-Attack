#!/usr/bin/env python3
"""
fund_patient.py
===============
Μεταφέρει EDU από τον Admin στον λογαριασμό-θύμα (Patient), ώστε το θύμα να
έχει επαρκές υπόλοιπο για να συμμετάσχει στη δημοπρασία front-running.

Χρήση:
  python fund_patient.py            # στέλνει 0.2 EDU (default)
  python fund_patient.py 0.15       # στέλνει άλλο ποσό
"""
import os
import sys
import time
from web3 import Web3
from dotenv import load_dotenv

load_dotenv()
_FALLBACK_ENV = os.path.join(os.path.dirname(__file__), "..", "attack-1-reentrancy", ".env")
if os.path.exists(_FALLBACK_ENV):
    load_dotenv(_FALLBACK_ENV, override=False)

RPC_URL  = os.getenv("RPC_URL",  "https://rpc.dimikog.org/rpc/")
CHAIN_ID = int(os.getenv("CHAIN_ID", "424242"))

ADMIN_ADDR   = Web3.to_checksum_address("0xef8C7E628D391d84A4251bFa68bA74CDF1334154")
PATIENT_ADDR = Web3.to_checksum_address("0x972ee8F278ec56eB2f5aB46b6CbEb7BBb22A9cbc")
ADMIN_KEY    = os.getenv("ADMIN_PRIVATE_KEY")

if not ADMIN_KEY:
    print("❌ Λείπει ADMIN_PRIVATE_KEY από το .env")
    sys.exit(1)

amount_eth = float(sys.argv[1]) if len(sys.argv) > 1 else 0.2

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

pat_before   = float(w3.from_wei(w3.eth.get_balance(PATIENT_ADDR), 'ether'))
admin_before = float(w3.from_wei(w3.eth.get_balance(ADMIN_ADDR),   'ether'))
print(f"Πριν:  Admin={admin_before:.4f} EDU | Patient={pat_before:.4f} EDU")
print(f"Μεταφορά: {amount_eth} EDU  Admin → Patient")

gas_price = w3.eth.gas_price or 0
tx = {
    'from':     ADMIN_ADDR,
    'to':       PATIENT_ADDR,
    'value':    w3.to_wei(amount_eth, 'ether'),
    'gas':      21_000,
    'gasPrice': gas_price,
    'nonce':    w3.eth.get_transaction_count(ADMIN_ADDR, 'pending'),
    'chainId':  CHAIN_ID,
}
signed  = w3.eth.account.sign_transaction(tx, ADMIN_KEY)
raw_tx  = getattr(signed, 'raw_transaction', None) or getattr(signed, 'rawTransaction', None)
tx_hash = w3.eth.send_raw_transaction(raw_tx)
print(f"⏳ tx: {tx_hash.hex()}")
receipt = w3.eth.wait_for_transaction_receipt(tx_hash, timeout=120)
time.sleep(1.0)

pat_after   = float(w3.from_wei(w3.eth.get_balance(PATIENT_ADDR), 'ether'))
admin_after = float(w3.from_wei(w3.eth.get_balance(ADMIN_ADDR),   'ether'))
icon = "✅" if receipt.status == 1 else "❌"
print(f"{icon} status={receipt.status} | block=#{receipt.blockNumber}")
print(f"Μετά:  Admin={admin_after:.4f} EDU | Patient={pat_after:.4f} EDU")
