"""Load the data into SQLite, re-calculate recording royalties in SQL and compare with Python.

Run:  python sql_crosscheck.py
"""
import sqlite3
from pathlib import Path

import pandas as pd

import royalty_engine as engine

ROOT = Path(__file__).parent

con = sqlite3.connect(":memory:")
for name in ["tracks", "streams", "revenue", "fx_rates"]:
    pd.read_csv(ROOT / "data" / f"{name}.csv").to_sql(name, con, index=False)

sql = pd.read_sql((ROOT / "sql" / "recording_prorata.sql").read_text(), con)

d = engine.load()
py = (engine.in_scope(engine.track_royalties(d))
      .groupby(["month", "label"]).rec_prorata_eur.sum().round(2).reset_index())

cmp = sql.merge(py, on=["month", "label"], how="outer")
cmp["diff_eur"] = (cmp.recording_prorata_eur - cmp.rec_prorata_eur).round(2)
ok = (cmp.diff_eur.abs() <= 0.01).all()
print(cmp.to_string(index=False))
print("\nSQL vs Python:", "MATCH" if ok else "MISMATCH")

print("\nTop growing tracks (latest month):")
print(pd.read_sql((ROOT / "sql" / "top_tracks.sql").read_text(), con).to_string(index=False))
