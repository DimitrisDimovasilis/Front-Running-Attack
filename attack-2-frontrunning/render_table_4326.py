"""
render_table_4326.py
====================
Παράγει τον αντιπροσωπευτικό πίνακα του §4.3.2.6 ως εικόνα PNG,
με τονισμένη την επιθετική (front-running) γραμμή.
Έξοδος: table_4326_representative.png
"""
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                   "table_4326_representative.png")

col_labels = ["Συναλλαγή", "Ρόλος", "Συνάρτηση", "Ύψος", "Βήμα",
              "Χρόνος\nαντίδρασης", "Events", "Ετικέτα"]

rows = [
    ["W1",   "Θύμα",         "bid",      "0,018", "0,005", "—",   "2", "normal"],
    ["R1-1", "Θύμα",         "bid",      "0,029", "0,002", "5 s", "2", "normal"],
    ["R1-2", "Επιτιθέμενος", "bid",      "0,030", "0,001", "5 s", "2", "attack"],
    ["R1-3", "Θύμα",         "withdraw", "—",     "—",     "—",   "1", "normal"],
]

HEADER_BG = "#2F4B7C"   # σκούρο μπλε
HEADER_FG = "white"
ATTACK_BG = "#F8D7DA"   # ανοιχτό κόκκινο
NORMAL_BG = "#FFFFFF"
ALT_BG    = "#F2F5FA"   # ανοιχτό γκρι-μπλε (zebra)

plt.rcParams.update({"font.family": "DejaVu Sans"})

fig, ax = plt.subplots(figsize=(11, 2.6))
ax.axis("off")

table = ax.table(cellText=rows, colLabels=col_labels,
                 cellLoc="center", loc="center")
table.auto_set_font_size(False)
table.set_fontsize(11)
table.scale(1, 1.9)

n_cols = len(col_labels)
for (row, col), cell in table.get_celld().items():
    cell.set_edgecolor("#CFD8E3")
    cell.set_linewidth(0.8)
    if row == 0:  # header
        cell.set_facecolor(HEADER_BG)
        cell.set_text_props(color=HEADER_FG, fontweight="bold")
        cell.set_height(cell.get_height() * 1.25)
    else:
        data_row = row - 1
        if rows[data_row][-1] == "attack":
            cell.set_facecolor(ATTACK_BG)
            # τόνισε το βήμα (col 4) και την ετικέτα (col 7)
            if col in (4, 7):
                cell.set_text_props(fontweight="bold", color="#B02A37")
        else:
            cell.set_facecolor(NORMAL_BG if data_row % 2 == 0 else ALT_BG)

fig.suptitle("Πίνακας — Αντιπροσωπευτικό απόσπασμα ενός γύρου επίθεσης (§4.3.2.6)",
             fontsize=12, y=0.97)
fig.tight_layout(rect=[0, 0, 1, 0.93])
fig.savefig(OUT, dpi=200, bbox_inches="tight")
plt.close(fig)
print(f"[OK] {OUT}")
