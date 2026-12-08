"""Chart for the README: royalties per rightsholder, latest month vs previous month.

Run:  python make_chart.py   (after royalty_engine.py)
"""
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd

ROOT = Path(__file__).parent
st = pd.read_csv(ROOT / "reports" / "statements.csv")
months = sorted(st.month.unique())
cur, prev = months[-1], months[-2]

p = st[st.month.isin([prev, cur])].pivot_table(index="rightsholder", columns="month",
                                               values="amount_eur", aggfunc="sum").fillna(0)
p = p.sort_values(cur)

fig, ax = plt.subplots(figsize=(8, 5), dpi=150)
y = range(len(p))
ax.barh([i + 0.2 for i in y], p[prev] / 1000, height=0.38, color="#b9c7d8", label=prev)
ax.barh([i - 0.2 for i in y], p[cur] / 1000, height=0.38, color="#257de0", label=cur)
ax.set_yticks(list(y), p.index, fontsize=9)
ax.set_xlabel("Royalties (EUR thousands)")
ax.set_title(f"Royalties per rightsholder – {cur} vs {prev}", loc="left", fontsize=11)
for side in ["top", "right"]:
    ax.spines[side].set_visible(False)
ax.grid(axis="x", color="#e6e6e6")
ax.set_axisbelow(True)
ax.legend(frameon=False, loc="lower right")
fig.tight_layout()
fig.savefig(ROOT / "reports" / "royalties_by_rightsholder.png")
print("Chart saved")
