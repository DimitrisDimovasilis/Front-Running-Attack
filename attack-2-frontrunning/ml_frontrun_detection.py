"""
ml_frontrun_detection.py
========================
Εφαρμόζει Isolation Forest (ανεπίβλεπτη εκμάθηση) στο frontrun_dataset.csv
για ανίχνευση front-running anomaly. Παράλληλο με το ml_anomaly_detection.py
της reentrancy, ώστε τα δύο πειράματα να είναι συγκρίσιμα.

Παράγει:
  ff_fig5_anomaly_scores.png     — Anomaly score ανά συναλλαγή
  ff_fig6_feature_scatter.png    — 2D scatter: bid_increment vs reaction_time
  ff_fig7_feature_importance.png — Permutation feature importance
  ml_results_frontrun.txt        — Αριθμητικά αποτελέσματα

ΣΗΜΕΙΩΣΗ (proof-of-concept): το dataset είναι μικρό (N=23, 6 attack) και τα
αποτελέσματα παρουσιάζονται ως ΠΡΟΚΑΤΑΡΚΤΙΚΑ, όχι ως οριστική αξιολόγηση.
"""

import csv, os, sys
import numpy as np

try:
    from sklearn.ensemble import IsolationForest
    from sklearn.preprocessing import StandardScaler
    from sklearn.metrics import (confusion_matrix, precision_score,
                                 recall_score, f1_score, classification_report)
except ImportError:
    sys.exit("[x] scikit-learn δεν βρέθηκε. Εκτέλεσε: pip install scikit-learn")

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
CSV_PATH   = os.path.join(SCRIPT_DIR, "frontrun_dataset.csv")
OUT_DIR    = SCRIPT_DIR

def _f(x, default=None):
    try:
        return float(x)
    except (ValueError, TypeError):
        return default

raw = []
with open(CSV_PATH, newline="", encoding="utf-8-sig") as f:
    for r in csv.DictReader(f):
        raw.append({
            "tx_index":      int(r["tx_index"]),
            "gas_used":      int(r["gas_used"]),
            "num_events":    int(r["num_events"]),
            "value_eth":     _f(r["value_eth"], 0.0),
            "bid_increment": _f(r["bid_increment_eth"], 0.0),
            "reaction_time": _f(r["reaction_time_sec"], None),
            "abs_balance_delta": abs(_f(r["balance_delta_eth"], 0.0)),
            "function_name": r["function_name"],
            "label":         int(r["label"]),
        })

# Imputation του reaction_time (withdraws + πρώτο bid) με τη διάμεσο των γνωστών τιμών
known_rt = [r["reaction_time"] for r in raw if r["reaction_time"] is not None]
median_rt = float(np.median(known_rt)) if known_rt else 0.0
for r in raw:
    if r["reaction_time"] is None:
        r["reaction_time"] = median_rt

# Χαρακτηριστικά: συμπεριφορικά (bid_increment, reaction_time) + πλαισίου
FEATURE_NAMES = ["bid_increment", "reaction_time", "value_eth", "gas_used", "num_events"]
FEATURE_LABELS = {
    "bid_increment": "Bid Increment",
    "reaction_time": "Reaction Time (s)",
    "value_eth":     "Bid Value",
    "gas_used":      "Gas Used",
    "num_events":    "Events (Logs)",
}

X      = np.array([[r[f] for f in FEATURE_NAMES] for r in raw])
y_true = np.array([r["label"] for r in raw])

N_ATTACK = int(sum(y_true == 1))
CONTAMINATION = N_ATTACK / len(raw)

scaler = StandardScaler()
X_scaled = scaler.fit_transform(X)

clf = IsolationForest(n_estimators=200, contamination=CONTAMINATION,
                      random_state=42, max_samples="auto")
clf.fit(X_scaled)

raw_scores = clf.score_samples(X_scaled)
s_min, s_max = raw_scores.min(), raw_scores.max()
anomaly_score = (s_max - raw_scores) / (s_max - s_min)
y_pred = (clf.predict(X_scaled) == -1).astype(int)

cm   = confusion_matrix(y_true, y_pred)
prec = precision_score(y_true, y_pred, zero_division=0)
rec  = recall_score(y_true, y_pred, zero_division=0)
f1   = f1_score(y_true, y_pred, zero_division=0)

lines = [
    "=" * 60,
    "ML Anomaly Detection — Isolation Forest (FRONT-RUNNING)",
    f"Dataset: {len(raw)} transactions (N_normal={sum(y_true==0)}, N_attack={sum(y_true==1)})",
    f"Features: {', '.join(FEATURE_NAMES)}",
    f"reaction_time imputation (median) = {median_rt:.2f}s",
    f"contamination = {CONTAMINATION:.4f}",
    "=" * 60, "",
    "Confusion Matrix:",
    "  Predicted   Normal  Attack",
    f"  Normal        {cm[0,0]:>2}      {cm[0,1]:>2}",
    f"  Attack        {cm[1,0]:>2}      {cm[1,1]:>2}",
    "",
    f"Precision : {prec:.4f}",
    f"Recall    : {rec:.4f}",
    f"F1 Score  : {f1:.4f}",
    "",
    "Per-transaction:",
]
for r, sc, pr in zip(raw, anomaly_score, y_pred):
    flag = "<- ATTACK" if r["label"] == 1 else ""
    ps = "ANOMALY" if pr == 1 else "normal "
    lines.append(f"  Tx{r['tx_index']:02d} [{r['function_name']:>8}] score={sc:.4f} "
                 f"pred={ps} true={'attack' if r['label']==1 else 'normal '} {flag}")
lines.append("")
lines.append(classification_report(y_true, y_pred, target_names=["Normal","Attack"], zero_division=0))

txt = "\n".join(lines)
print(txt)
out_txt = os.path.join(OUT_DIR, "ml_results_frontrun.txt")
with open(out_txt, "w", encoding="utf-8") as f:
    f.write(txt)
print(f"\n[OK] {out_txt}")

COLOR_NORMAL = "#4C9BE8"; COLOR_ATTACK = "#E84C4C"; COLOR_FP = "#FF8C00"

# ── ff_fig5: Anomaly Scores ─────────────────────────────────────────────────
fig, ax = plt.subplots(figsize=(11, 4.5))
tx_labels = [f"Tx{r['tx_index']}" for r in raw]
bar_colors = []
for r, pr in zip(raw, y_pred):
    if r["label"]==1 and pr==1: bar_colors.append(COLOR_ATTACK)
    elif r["label"]==0 and pr==1: bar_colors.append(COLOR_FP)
    else: bar_colors.append(COLOR_NORMAL)
ax.bar(tx_labels, anomaly_score, color=bar_colors, edgecolor="white", linewidth=0.6)
thr = (s_max - clf.offset_) / (s_max - s_min)
ax.axhline(thr, color="#555", linestyle="--", linewidth=1)
ax.text(len(raw)-0.4, thr+0.02, f"decision boundary: {thr:.3f}", ha="right", fontsize=8, color="#555")
ax.set_xlabel("Συναλλαγή"); ax.set_ylabel("Anomaly Score (κανονικοποιημένο)")
ax.set_title("Σχήμα 4.11 — Isolation Forest: Anomaly Score ανά Συναλλαγή (Front-running)")
ax.legend(handles=[mpatches.Patch(color=COLOR_NORMAL,label="Normal (σωστά)"),
                   mpatches.Patch(color=COLOR_ATTACK,label="Attack (σωστά)"),
                   mpatches.Patch(color=COLOR_FP,label="False positive")],
          loc="upper left", frameon=False)
ax.spines["top"].set_visible(False); ax.spines["right"].set_visible(False)
fig.tight_layout()
out5 = os.path.join(OUT_DIR, "ff_fig5_anomaly_scores.png")
fig.savefig(out5, dpi=150); plt.close(fig); print(f"[OK] {out5}")

# ── ff_fig6: Scatter bid_increment vs reaction_time ─────────────────────────
fig, ax = plt.subplots(figsize=(7.5, 5.5))
for r, sc, pr in zip(raw, anomaly_score, y_pred):
    c = COLOR_ATTACK if r["label"]==1 else COLOR_NORMAL
    marker = "^" if pr==1 else "o"
    ax.scatter(r["bid_increment"], r["reaction_time"], c=c, s=80+sc*200,
               marker=marker, edgecolors="white", linewidths=0.8, zorder=3)
    ax.annotate(f"Tx{r['tx_index']}", xy=(r["bid_increment"], r["reaction_time"]),
                xytext=(r["bid_increment"]+0.00005, r["reaction_time"]+0.15),
                fontsize=7, color="#333")
ax.set_xlabel("Bid Increment (μονάδες)"); ax.set_ylabel("Reaction Time (s)")
ax.set_title("Σχήμα 4.12 — Feature Space: bid_increment × reaction_time\n"
             "(μέγεθος ∝ anomaly score · ▲ = εντοπίστηκε ως anomaly)")
ax.legend(handles=[mpatches.Patch(color=COLOR_NORMAL,label="Normal transaction"),
                   mpatches.Patch(color=COLOR_ATTACK,label="Front-running attack")], frameon=False)
ax.spines["top"].set_visible(False); ax.spines["right"].set_visible(False)
fig.tight_layout()
out6 = os.path.join(OUT_DIR, "ff_fig6_feature_scatter.png")
fig.savefig(out6, dpi=150); plt.close(fig); print(f"[OK] {out6}")

# ── ff_fig7: Feature Importance (permutation) ───────────────────────────────
baseline = clf.score_samples(X_scaled)
importance = []
for fi in range(len(FEATURE_NAMES)):
    Xp = X_scaled.copy()
    np.random.seed(42)
    Xp[:, fi] = np.random.permutation(Xp[:, fi])
    importance.append(np.mean(np.abs(baseline - clf.score_samples(Xp))))
order = np.argsort(importance)[::-1]
labels_sorted = [FEATURE_LABELS[FEATURE_NAMES[i]] for i in order]
imp_sorted    = [importance[i] for i in order]
fig, ax = plt.subplots(figsize=(7, 4))
ax.barh(labels_sorted[::-1], imp_sorted[::-1], color="#5B9BD5", edgecolor="white")
ax.set_xlabel("Μέση Μεταβολή Anomaly Score (permutation importance)")
ax.set_title("Σχήμα 4.13 — Feature Importance για Ανίχνευση Front-running")
ax.spines["top"].set_visible(False); ax.spines["right"].set_visible(False)
fig.tight_layout()
out7 = os.path.join(OUT_DIR, "ff_fig7_feature_importance.png")
fig.savefig(out7, dpi=150); plt.close(fig); print(f"[OK] {out7}")

print("\n[DONE] ML front-running ολοκληρώθηκε.")
