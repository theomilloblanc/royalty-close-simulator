-- Recording royalties per label and month, pro-rata on streams (before per-stream minimums).
-- Independent re-calculation in SQL, used to cross-check the Python engine.
WITH revenue_eur AS (
    SELECT r.month, r.market,
           r.premium_net_revenue * fx.rate_to_eur AS premium_eur,
           r.ad_net_revenue      * fx.rate_to_eur AS ad_eur
    FROM revenue r
    JOIN fx_rates fx ON fx.month = r.month AND fx.currency = r.currency
),
shares AS (
    SELECT s.month, s.market, s.track_id,
           1.0 * s.premium_streams / SUM(s.premium_streams) OVER (PARTITION BY s.month, s.market) AS premium_share,
           1.0 * s.free_streams    / SUM(s.free_streams)    OVER (PARTITION BY s.month, s.market) AS free_share
    FROM streams s
)
SELECT sh.month,
       t.label,
       ROUND(SUM(0.52 * (sh.premium_share * re.premium_eur + sh.free_share * re.ad_eur)), 2) AS recording_prorata_eur
FROM shares sh
JOIN revenue_eur re ON re.month = sh.month AND re.market = sh.market
JOIN tracks t       ON t.track_id = sh.track_id      -- drops the rest of the market (OTHER)
GROUP BY sh.month, t.label
ORDER BY sh.month, recording_prorata_eur DESC;
