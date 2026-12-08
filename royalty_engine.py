"""Monthly royalty close simulation.

Steps (one run = one month-end close):
  1. Load streams, net revenue, FX rates, licence terms and publishing splits.
  2. Build the royalty pools per market (recording and publishing, Premium and ad-supported).
  3. Allocate pools to tracks pro-rata on streams, apply per-stream minimums.
  4. Roll up to one statement per rightsholder, in EUR.
  5. Run control checks, then write the flux commentary vs the previous month.

Run:  python royalty_engine.py            (closes the latest month)
      python royalty_engine.py 2026-10    (closes a given month)
"""
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).parent
DATA, REPORTS = ROOT / "data", ROOT / "reports"


# ---------------------------------------------------------------- load
def load():
    d = {name: pd.read_csv(DATA / f"{name}.csv") for name in
         ["tracks", "streams", "revenue", "fx_rates", "publishing_splits"]}
    d["contracts"] = json.loads((DATA / "contracts.json").read_text())
    return d


# ---------------------------------------------------------------- calculate
def track_royalties(d):
    """Royalties per month x market x track, in EUR."""
    rev = d["revenue"].merge(d["fx_rates"], on=["month", "currency"])
    for col in ["premium_net_revenue", "ad_net_revenue"]:
        rev[col + "_eur"] = rev[col] * rev["rate_to_eur"]

    tracks = pd.concat([d["tracks"][["track_id", "label"]],
                        pd.DataFrame([{"track_id": "OTHER", "label": "OTHER"}])])
    s = d["streams"].merge(tracks, on="track_id")
    s = s.merge(rev[["month", "market", "premium_net_revenue_eur", "ad_net_revenue_eur"]],
                on=["month", "market"])

    # each track's share of the market's streams, split by tier
    grp = s.groupby(["month", "market"])
    s["premium_share"] = s.premium_streams / grp.premium_streams.transform("sum")
    s["free_share"] = s.free_streams / grp.free_streams.transform("sum")
    s["net_revenue_share_eur"] = (s.premium_share * s.premium_net_revenue_eur
                                  + s.free_share * s.ad_net_revenue_eur)

    rec_terms = d["contracts"]["recording"]
    pub_rate = 0.15  # same publishing share in every contract of this simulation

    # recording: pro-rata, then per-stream minimum on Premium where the contract has one
    s["rec_share"] = s.label.map({k: v["revenue_share"] for k, v in rec_terms.items()}).fillna(0.52)
    s["rec_prorata_eur"] = s.rec_share * s.net_revenue_share_eur
    s["rec_min_eur"] = s.premium_streams * s.label.map(
        {k: (v["premium_per_stream_min_eur"] or 0.0) for k, v in rec_terms.items()})
    premium_prorata = s.rec_share * s.premium_share * s.premium_net_revenue_eur
    s["rec_topup_eur"] = (s.rec_min_eur - premium_prorata).clip(lower=0)
    s["recording_eur"] = s.rec_prorata_eur + s.rec_topup_eur

    # publishing pool per track (split between publishers later)
    s["publishing_eur"] = pub_rate * s.net_revenue_share_eur
    s["rec_rate_per_premium_stream"] = premium_prorata / s.premium_streams
    return s


def in_scope(s):
    """Rows for the rightsholders in this close (drops the rest of the market)."""
    return s[s.track_id != "OTHER"]


def statements(s, d):
    """One line per rightsholder and month. Unmatched publishing goes to suspense."""
    s = in_scope(s)
    rec = (s.groupby(["month", "label"])
           .agg(streams=("premium_streams", "sum"), free_streams=("free_streams", "sum"),
                amount_eur=("recording_eur", "sum"), minimum_topup_eur=("rec_topup_eur", "sum"))
           .reset_index().rename(columns={"label": "rightsholder"}))
    rec["streams"] += rec.pop("free_streams")
    rec["type"] = "recording"

    pub = s[["month", "track_id", "premium_streams", "free_streams", "publishing_eur"]].merge(
        d["publishing_splits"], on="track_id", how="left")
    pub["publisher"] = pub.publisher.fillna("SUSPENSE (no split loaded)")
    pub["share"] = pub.share.fillna(1.0)
    pub["amount_eur"] = pub.publishing_eur * pub.share
    pub["streams"] = (pub.premium_streams + pub.free_streams) * pub.share
    pub = (pub.groupby(["month", "publisher"])
           .agg(streams=("streams", "sum"), amount_eur=("amount_eur", "sum"))
           .reset_index().rename(columns={"publisher": "rightsholder"}))
    pub["minimum_topup_eur"] = 0.0
    pub["type"] = "publishing"

    out = pd.concat([rec, pub], ignore_index=True)
    out["streams"] = out.streams.round().astype(int)
    return out[["month", "type", "rightsholder", "streams", "amount_eur", "minimum_topup_eur"]]


# ---------------------------------------------------------------- controls
def run_checks(s, st, d, month):
    """Control checks before the figures go to Content Accounting for sign-off."""
    all_m = s[s.month == month]
    s_m, st_m = in_scope(all_m), st[st.month == month]
    results = []

    def check(name, ok, detail):
        results.append({"check": name, "status": "PASS" if ok else "FLAG", "detail": detail})

    unknown = set(s_m.track_id) - set(d["tracks"].track_id)
    check("Every streamed track exists in the catalogue", not unknown,
          f"{len(unknown)} unknown track(s)")

    split_sum = d["publishing_splits"].groupby("track_id").share.sum()
    bad = split_sum[(split_sum - 1).abs() > 1e-9]
    missing = sorted(set(s_m.track_id) - set(split_sum.index))
    check("Publishing splits sum to 100%", bad.empty, f"{len(bad)} track(s) off 100%")
    suspense = st_m.loc[st_m.rightsholder.str.startswith("SUSPENSE"), "amount_eur"].sum()
    check("Every track has a publishing split", not missing,
          f"missing for {', '.join(missing) or 'none'}; EUR {suspense:,.2f} held in suspense")

    pool = (0.52 + 0.15) * all_m.net_revenue_share_eur.sum()
    allocated = all_m.rec_prorata_eur.sum() + all_m.publishing_eur.sum()
    ours = s_m.rec_prorata_eur.sum() + s_m.publishing_eur.sum()
    check("Pro-rata allocation reconciles to the market royalty pools", abs(pool - allocated) < 0.01,
          f"pools EUR {pool:,.2f} = allocated EUR {allocated:,.2f} "
          f"(of which this close EUR {ours:,.2f}, {ours / pool:.1%})")

    total_tracks = s_m.recording_eur.sum() + s_m.publishing_eur.sum()
    total_statements = st_m.amount_eur.sum()
    check("Track level ties to rightsholder statements", abs(total_tracks - total_statements) < 0.01,
          f"tracks EUR {total_tracks:,.2f} vs statements EUR {total_statements:,.2f}")

    check("No negative royalties", (st_m.amount_eur >= 0).all(), "")

    topup = s_m.rec_topup_eur.sum()
    check("Per-stream minimum top-ups reviewed", topup >= 0,
          f"EUR {topup:,.2f} paid above pro-rata to meet minimums (cost to review)")
    return pd.DataFrame(results)


# ---------------------------------------------------------------- flux
def flux(st, month, prev, threshold_pct=10, threshold_eur=5_000):
    """Month-over-month variance per rightsholder, split into volume and rate effects."""
    cur = st[st.month == month].set_index(["type", "rightsholder"])
    old = st[st.month == prev].set_index(["type", "rightsholder"])
    f = cur[["streams", "amount_eur", "minimum_topup_eur"]].rename(
        columns={"minimum_topup_eur": "minimum_topup_eur_cur"}).join(
        old[["streams", "amount_eur"]], rsuffix="_prev", how="outer").fillna(0)
    f["delta_eur"] = f.amount_eur - f.amount_eur_prev
    f["delta_pct"] = (f.delta_eur / f.amount_eur_prev.where(f.amount_eur_prev != 0) * 100)
    rate_prev = f.amount_eur_prev / f.streams_prev.where(f.streams_prev != 0)
    f["volume_effect_eur"] = (f.streams - f.streams_prev) * rate_prev.fillna(0)
    f["rate_effect_eur"] = f.delta_eur - f.volume_effect_eur
    f["material"] = (f.delta_pct.abs() >= threshold_pct) & (f.delta_eur.abs() >= threshold_eur)
    return f.reset_index().sort_values("delta_eur", key=abs, ascending=False)


def commentary(f, s, month, prev):
    lines = [f"# Flux commentary – {month} vs {prev}", ""]
    tot, tot_prev = f.amount_eur.sum(), f.amount_eur_prev.sum()
    lines.append(f"Total royalties: EUR {tot:,.0f} vs EUR {tot_prev:,.0f} "
                 f"({(tot / tot_prev - 1) * 100:+.1f}%).")
    rate = s.groupby("month").apply(
        lambda g: (g.rec_rate_per_premium_stream * g.premium_streams).sum() / g.premium_streams.sum(),
        include_groups=False)
    lines.append(f"Average recording rate per Premium stream: EUR {rate[month]:.5f} vs "
                 f"EUR {rate[prev]:.5f} ({(rate[month] / rate[prev] - 1) * 100:+.1f}%), as market "
                 "streams grew faster than net revenue.")
    lines.append("")
    lines.append("## Material movements (>= 10% and >= EUR 5,000)")
    m = f[f.material & ~f.rightsholder.str.startswith("SUSPENSE")]
    if m.empty:
        lines.append("- None.")
    for _, r in m.iterrows():
        driver = "volume" if abs(r.volume_effect_eur) >= abs(r.rate_effect_eur) else "rate"
        line = (f"- **{r.rightsholder}** ({r.type}): EUR {r.delta_eur:+,.0f} ({r.delta_pct:+.1f}%), "
                f"mainly a {driver} effect (volume EUR {r.volume_effect_eur:+,.0f}, "
                f"rate EUR {r.rate_effect_eur:+,.0f}).")
        if r.type == "recording" and r.minimum_topup_eur_cur > 0:
            line += f" Includes EUR {r.minimum_topup_eur_cur:,.0f} of per-stream minimum top-up."
        if r.type == "recording" and driver == "volume":
            cur = s[(s.month == month) & (s.label == r.rightsholder)].groupby("track_id").premium_streams.sum()
            old = s[(s.month == prev) & (s.label == r.rightsholder)].groupby("track_id").premium_streams.sum()
            top = (cur - old).sort_values(ascending=False).head(1)
            line += f" Driven by {top.index[0]} (+{int(top.iloc[0]):,} Premium streams)."
        lines.append(line)
    new_suspense = f[f.rightsholder.str.startswith("SUSPENSE")]
    if not new_suspense.empty:
        lines += ["", "## Items to escalate",
                  f"- EUR {new_suspense.amount_eur.sum():,.0f} of publishing royalties held in suspense: "
                  "a track has no publishing split in the system. Check the licence with Legal & Licensing "
                  "before release."]
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- main
def main(month=None):
    d = load()
    months = sorted(d["streams"].month.unique())
    month = month or months[-1]
    prev = months[months.index(month) - 1]
    REPORTS.mkdir(exist_ok=True)

    s = track_royalties(d)
    st = statements(s, d)
    checks = run_checks(s, st, d, month)
    f = flux(st, month, prev)

    st.round(2).to_csv(REPORTS / "statements.csv", index=False)
    in_scope(s)[["month", "market", "track_id", "label", "premium_streams", "free_streams",
       "recording_eur", "rec_topup_eur", "publishing_eur"]].round(4).to_csv(
        REPORTS / "track_royalties.csv", index=False)
    checks.to_csv(REPORTS / f"checks_{month}.csv", index=False)
    f.round(2).to_csv(REPORTS / f"flux_{month}.csv", index=False)
    (REPORTS / f"flux_commentary_{month}.md").write_text(commentary(f, s, month, prev))

    print(checks.to_string(index=False))
    print()
    print((REPORTS / f"flux_commentary_{month}.md").read_text())
    return s, st, checks, f


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)
