"""
visualize_frontrun.py
======================
Παράγει γραφήματα από το frontrun_dataset.csv για την ενότητα 4.3.2.6
«Ανάλυση Αποτελεσμάτων» (Front-running).

Σε αντίθεση με τη reentrancy (όπου διακρίνουν τα gas/internal_calls/events),
στο front-running τα διακριτικά χαρακτηριστικά είναι ΣΥΜΠΕΡΙΦΟΡΙΚΑ:
  • bid_increment_eth  — οι επιθετικές προσφορές έχουν ΕΛΑΧΙΣΤΟ βήμα
  • reaction_time_sec  — άμεση αντίδραση του επιτιθέμενου

Αποθηκεύει:
  ff_fig1_bid_increment.png    — Βήμα προσφοράς ανά συναλλαγή
  ff_fig2_reaction_time.png    — Χρόνος αντίδρασης ανά προσφορά
  ff_fig3_bid_values.png       — Ύψος προσφορών (κλιμάκωση, θύμα vs επιτιθέμενος)
  ff_fig4_balance_evolution.png— Εξέλιξη υπολοίπου δημοπρασίας
"""

import csv
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import numpy as np

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
CSV_PATH   = os.path.join(SCRIPT_DIR, "frontrun_dataset.csv")
OUT_DIR    = SCRIPT_DIR

def _f(x, default=None):
    try:
        return float(x)
    except (ValueError, TypeError):
        return default

rows = []
with open(CSV_PATH, newline="", encoding="utf-8-sig") as f:
    for r in csv.DictReader(f):
        rows.append({
            "tx_index":       int(r["tx_index"]),
            "gas_used":       int(r["gas_used"]),
            "num_events":     int(r["num_events"]),
            "value_eth":      _f(r["value_eth"], 0.0),
            "function_name":  r["function_name"],
            "bid_increment":  _f(r["bid_increment_eth"], 0.0),
            "reaction_time":  _f(r["reaction_time_sec"], None),
            "bal_after":      _f(r["auction_balance_after"], None),
            "balance_delta":  _f(r["balance_delta_eth"], 0.0),
            "label":          int(r["label"]),
        })

COLOR_NORMAL = "#4C9BE8"   # γαλάζιο
COLOR_ATTACK = "#E84C4C"   # κόκκινο
COLOR_WITHDRAW = "#B0B7C0"  # γκρι (νόμιμα withdraw — για διάκριση)

def bar_color(row):
    if row["label"] == 1:
        return COLOR_ATTACK
    if row["function_name"] == "withdraw":
        return COLOR_WITHDRAW
    return COLOR_NORMAL

x_labels = [f"Tx{r['tx_index']}" for r in rows]
colors   = [bar_color(r) for r in rows]

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "axes.spines.top":   False,
    "axes.spines.right": False,
    "axes.titlesize":    13,
    "axes.labelsize":    11,
    "xtick.labelsize":   8,
    "ytick.labelsize":   9,
    "figure.dpi":        150,
})

legend_patches = [
    mpatches.Patch(color=COLOR_NORMAL,   label="Νόμιμη προσφορά (bid)"),
    mpatches.Patch(color=COLOR_ATTACK,   label="Front-running (attack)"),
    mpatches.Patch(color=COLOR_WITHDRAW, label="Ανάκτηση (withdraw)"),
]

# ── Σχήμα 4.7: Bid Increment ─────────────────────────────────────────────────
fig, ax = plt.subplots(figsize=(13, 5))
inc_vals = [r["bid_increment"] for r in rows]
bars = ax.bar(x_labels, inc_vals, color=colors, edgecolor="white", linewidth=0.6)
for bar, row in zip(bars, rows):
    if row["label"] == 1:
        ax.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 0.00008,
                f'{row["bid_increment"]:.3f}', ha="center", va="bottom",
                fontsize=8, color=COLOR_ATTACK, fontweight="bold")
ax.set_xlabel("Συναλλαγή")
ax.set_ylabel("Βήμα Προσφοράς (bid increment, μονάδες)")
ax.set_title("Σχήμα 4.7 — Βήμα Προσφοράς ανά Συναλλαγή\n"
             "(οι επιθετικές προσφορές χρησιμοποιούν το ΕΛΑΧΙΣΤΟ δυνατό βήμα)")
ax.legend(handles=legend_patches, loc="upper right", frameon=False)
norm_bids = [r["bid_increment"] for r in rows if r["label"]==0 and r["function_name"]=="bid"]
if norm_bids:
    m = np.mean(norm_bids)
    ax.axhline(m, color="#999999", linestyle="--", linewidth=1)
    ax.text(len(rows)-0.4, m+0.00006, f"μ.ο. νόμιμων bids: {m:.4f}",
            ha="right", va="bottom", fontsize=8, color="#666666")
fig.tight_layout()
out1 = os.path.join(OUT_DIR, "ff_fig1_bid_increment.png")
fig.savefig(out1); plt.close(fig); print(f"[OK] {out1}")

# ── Σχήμα 4.8: Reaction Time (μόνο bids) ─────────────────────────────────────
fig, ax = plt.subplots(figsize=(13, 5))
bid_rows = [r for r in rows if r["function_name"] == "bid" and r["reaction_time"] is not None]
b_labels = [f"Tx{r['tx_index']}" for r in bid_rows]
b_colors = [bar_color(r) for r in bid_rows]
rt_vals  = [r["reaction_time"] for r in bid_rows]
bars = ax.bar(b_labels, rt_vals, color=b_colors, edgecolor="white", linewidth=0.6)
ax.set_xlabel("Προσφορά (bid transaction)")
ax.set_ylabel("Χρόνος Αντίδρασης (δευτ.)")
ax.set_title("Σχήμα 4.8 — Χρόνος Αντίδρασης ανά Προσφορά\n"
             "(ο επιτιθέμενος αντιδρά άμεσα στην προσφορά του θύματος)")
ax.legend(handles=[legend_patches[0], legend_patches[1]], loc="upper right", frameon=False)
atk_rt = [r["reaction_time"] for r in bid_rows if r["label"]==1]
if atk_rt:
    m = np.mean(atk_rt)
    ax.axhline(m, color=COLOR_ATTACK, linestyle="--", linewidth=1)
    ax.text(len(bid_rows)-0.4, m+0.05, f"μ.ο. attack: {m:.1f}s",
            ha="right", va="bottom", fontsize=8, color=COLOR_ATTACK)
fig.tight_layout()
out2 = os.path.join(OUT_DIR, "ff_fig2_reaction_time.png")
fig.savefig(out2); plt.close(fig); print(f"[OK] {out2}")

# ── Σχήμα 4.9: Bid Values (κλιμάκωση) ────────────────────────────────────────
fig, ax = plt.subplots(figsize=(13, 5))
val_vals = [r["value_eth"] for r in rows]
bars = ax.bar(x_labels, val_vals, color=colors, edgecolor="white", linewidth=0.6)
ax.set_xlabel("Συναλλαγή")
ax.set_ylabel("Ύψος Προσφοράς (μονάδες)")
ax.set_title("Σχήμα 4.9 — Ύψος Προσφορών κατά τη Δημοπρασία\n"
             "(κάθε επιθετική προσφορά ξεπερνά οριακά την προηγούμενη του θύματος)")
ax.legend(handles=legend_patches, loc="upper left", frameon=False)
fig.tight_layout()
out3 = os.path.join(OUT_DIR, "ff_fig3_bid_values.png")
fig.savefig(out3); plt.close(fig); print(f"[OK] {out3}")

# ── Σχήμα 4.10: Εξέλιξη Υπολοίπου Δημοπρασίας ────────────────────────────────
fig, ax = plt.subplots(figsize=(13, 5))
idx = [r["tx_index"] for r in rows]
bal = [r["bal_after"] for r in rows]
ax.plot(idx, bal, color="#333333", linewidth=1.5, marker="o", markersize=5,
        zorder=3, label="Υπόλοιπο δημοπρασίας μετά την tx")
atk = [r for r in rows if r["label"] == 1]
ax.scatter([r["tx_index"] for r in atk], [r["bal_after"] for r in atk],
           color=COLOR_ATTACK, s=110, zorder=5, label="Front-running (attack)")
ax.set_xlabel("Σειρά Συναλλαγής")
ax.set_ylabel("Υπόλοιπο Συμβολαίου (μονάδες)")
ax.set_title("Σχήμα 4.10 — Εξέλιξη Υπολοίπου Δημοπρασίας κατά τη Διάρκεια του Πειράματος")
ax.set_xticks(idx)
ax.set_xticklabels(x_labels, rotation=30, ha="right")
ax.legend(frameon=False)
fig.tight_layout()
out4 = os.path.join(OUT_DIR, "ff_fig4_balance_evolution.png")
fig.savefig(out4); plt.close(fig); print(f"[OK] {out4}")

print("\n[DONE] Ola ta grafimata front-running dimiourghthikan.")
print(f"   Saved to: {OUT_DIR}")
