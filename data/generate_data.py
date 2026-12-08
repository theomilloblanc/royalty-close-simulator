"""Generate a synthetic (fictional) dataset for the royalty close simulation.

All labels, publishers, tracks and figures are invented. The goal is to have
realistic *shapes* of data: streams per track, market and month, net revenue per
market, licence terms per rightsholder and FX rates.

Run:  python data/generate_data.py
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

RNG = np.random.default_rng(42)
OUT = Path(__file__).parent

MONTHS = ["2026-09", "2026-10", "2026-11"]
# Recording royalty per Premium stream we want the market to land on (EUR), roughly
# in line with publicly reported streaming payouts. Used to size the rest of the market.
TARGET_RATE = {"FR": 0.0042, "SE": 0.0040, "DE": 0.0045, "GB": 0.0050, "US": 0.0048}
MARKETS = {  # market: (currency, monthly net revenue in local currency, millions)
    "FR": ("EUR", 3.1),
    "SE": ("SEK", 21.0),
    "DE": ("EUR", 4.0),
    "GB": ("GBP", 3.3),
    "US": ("USD", 12.5),
}
FX_TO_EUR = {"EUR": 1.0, "SEK": 0.087, "GBP": 1.17, "USD": 0.92}

LABELS = ["Northlight Records", "Basalt Music", "Riviera Sound", "Polar Grooves",
          "Midnight Tape", "Indie Collective"]
PUBLISHERS = ["Quill Publishing", "Harbor Songs", "Atlas Music Publishing", "Fjord Editions"]


def make_tracks(n=40):
    rows = []
    for i in range(1, n + 1):
        rows.append({
            "track_id": f"TRK{i:03d}",
            "isrc": f"FR-X{RNG.integers(10, 99)}-26-{i:05d}",
            "label": LABELS[RNG.integers(len(LABELS))],
            "popularity": float(RNG.lognormal(0, 1.0)),  # drives stream volume
        })
    return pd.DataFrame(rows)


def make_publishing_splits(tracks):
    """Each track has 1 or 2 publishers whose shares sum to 100%."""
    rows = []
    for t in tracks.track_id:
        pubs = RNG.choice(PUBLISHERS, size=RNG.integers(1, 3), replace=False)
        shares = [1.0] if len(pubs) == 1 else [0.6, 0.4]
        for p, s in zip(pubs, shares):
            rows.append({"track_id": t, "publisher": p, "share": s})
    splits = pd.DataFrame(rows)
    # Deliberate data issue: TRK040's split was never loaded in the system.
    return splits[splits.track_id != "TRK040"]


def make_streams(tracks):
    rows = []
    for m_idx, month in enumerate(MONTHS):
        for market, (_, rev) in MARKETS.items():
            market_size = rev * (1.0 + 0.04 * m_idx)
            for _, t in tracks.iterrows():
                base = t.popularity * market_size * 60_000
                # a couple of tracks "break out" in November
                if month == "2026-11" and t.track_id in ("TRK007", "TRK023"):
                    base *= 3.2
                premium = int(base * RNG.uniform(0.85, 1.15))
                free = int(premium * RNG.uniform(0.35, 0.6))
                rows.append({"month": month, "market": market, "track_id": t.track_id,
                             "premium_streams": premium, "free_streams": free})
            # The rest of the market (other rightsholders, out of scope of this close).
            # Sized from revenue so the per-stream rate is realistic; it grows a bit
            # faster than revenue, which slowly dilutes the per-stream rate.
            ccy = MARKETS[market][0]
            prem_rev_eur = rev * 1e6 * 0.86 * (1 + 0.02 * m_idx) * FX_TO_EUR[ccy]
            total_premium = prem_rev_eur * 0.52 / TARGET_RATE[market] * (1 + 0.015 * m_idx)
            sample = sum(r["premium_streams"] for r in rows
                         if r["month"] == month and r["market"] == market)
            other = int(total_premium - sample)
            rows.append({"month": month, "market": market, "track_id": "OTHER",
                         "premium_streams": other, "free_streams": int(other * 0.45)})
    return pd.DataFrame(rows)


def make_revenue():
    rows = []
    for m_idx, month in enumerate(MONTHS):
        for market, (ccy, rev) in MARKETS.items():
            growth = 1.0 + 0.02 * m_idx
            rows.append({"month": month, "market": market, "currency": ccy,
                         "premium_net_revenue": round(rev * 1e6 * 0.86 * growth, 2),
                         "ad_net_revenue": round(rev * 1e6 * 0.14 * growth, 2)})
    return pd.DataFrame(rows)


def make_fx():
    rows = []
    for month in MONTHS:
        for ccy, rate in FX_TO_EUR.items():
            drift = 1.0 if ccy == "EUR" else RNG.uniform(0.98, 1.02)
            rows.append({"month": month, "currency": ccy, "rate_to_eur": round(rate * drift, 5)})
    return pd.DataFrame(rows)


def make_contracts():
    """Simplified licence terms.

    recording: the label pool is a % of net revenue in the market, shared pro-rata
               on streams. Some labels have a per-stream minimum on Premium streams.
    publishing: the publishing pool is a % of net revenue, shared pro-rata on
               streams and then by each track's publisher split.
    """
    labels = {}
    for i, lab in enumerate(LABELS):
        labels[lab] = {"type": "recording", "revenue_share": 0.52,
                       "premium_per_stream_min_eur": 0.0045 if i < 2 else None}
    pubs = {p: {"type": "publishing", "revenue_share": 0.15} for p in PUBLISHERS}
    return {"recording": labels, "publishing": pubs,
            "notes": "Fictional terms for a learning project."}


if __name__ == "__main__":
    tracks = make_tracks()
    tracks.drop(columns="popularity").to_csv(OUT / "tracks.csv", index=False)
    make_publishing_splits(tracks).to_csv(OUT / "publishing_splits.csv", index=False)
    make_streams(tracks).to_csv(OUT / "streams.csv", index=False)
    make_revenue().to_csv(OUT / "revenue.csv", index=False)
    make_fx().to_csv(OUT / "fx_rates.csv", index=False)
    (OUT / "contracts.json").write_text(json.dumps(make_contracts(), indent=2))
    print("Synthetic data written to", OUT)
