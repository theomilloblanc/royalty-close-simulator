# Royalty Close Simulator

A small Python + SQL project that simulates a **monthly music royalty close** for a streaming service: from streams and net revenue to one statement per rightsholder, with control checks and a month-over-month flux commentary.

I built it to understand how streaming royalties are calculated and controlled, and to practise the workflow of a Royalty Operations team. I used AI tools (Claude) to help write and review the code. **All data is synthetic**: labels, publishers, tracks and figures are fictional.

![Royalties per rightsholder](reports/royalties_by_rightsholder.png)

## What it does

| Step | What happens | Where |
|---|---|---|
| 1. Load | Streams per track, market and month; net revenue per market; FX rates; licence terms; publishing splits | `data/` |
| 2. Pools | Recording pool (52% of net revenue) and publishing pool (15%), split by Premium / ad-supported | `royalty_engine.py` |
| 3. Allocate | Pro-rata on each track's share of streams in the market; per-stream minimum on Premium streams for two labels (top-up when pro-rata falls below it) | `royalty_engine.py` |
| 4. Statements | One line per rightsholder and month in EUR; publishing split between co-publishers; unmatched tracks go to suspense | `reports/statements.csv` |
| 5. Controls | 7 checks before sign-off: catalogue match, splits = 100%, missing splits, pools reconcile, track level ties to statements, no negatives, minimum top-ups | `reports/checks_<month>.csv` |
| 6. Flux | Change vs previous month per rightsholder, split into **volume effect** (more or fewer streams) and **rate effect** (value per stream), with an auto-written commentary | `reports/flux_commentary_<month>.md` |
| 7. SQL cross-check | Recording royalties re-calculated independently in SQL (SQLite, window functions) and compared with Python | `sql/`, `sql_crosscheck.py` |

## Results for the November 2026 close (synthetic data)

- **EUR 1.14M** of royalties to 10 rightsholders (6 labels, 4 publishers), +21.4% vs October.
- Average recording rate per Premium stream: **EUR 0.00449** (-1.6%): market streams grew faster than revenue.
- Main movement: Polar Grooves +76%, almost entirely a **volume effect** from one breakout track (TRK007, +20M Premium streams).
- **EUR 13.9k** of per-stream minimum top-ups paid above pro-rata, flagged for review.
- **1 control flagged**: track TRK040 has no publishing split in the system, so **EUR 2.9k** is held in suspense and escalated to Legal & Licensing.
- SQL and Python results **match to the cent** for every label and month.

## Run it

```bash
pip install -r requirements.txt
python data/generate_data.py      # create the synthetic dataset
python royalty_engine.py          # close the latest month: checks + flux commentary
python sql_crosscheck.py          # SQL re-calculation and comparison
python make_chart.py              # chart for this README
```

## Simplifications

Real royalty systems handle far more: hundreds of contract types, advances and recoupment, mechanical vs performance rights, collective management organisations, territory-specific rules, late claims and adjustments. This project keeps one simple model on purpose, so the logic and the controls stay readable.

## Author

Théo Millo – EDHEC Business School (Corporate Finance & Financial Markets). [LinkedIn](https://www.linkedin.com/in/theomillo/)
