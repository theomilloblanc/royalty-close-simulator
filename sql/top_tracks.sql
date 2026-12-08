-- Top 5 tracks by month-over-month growth in Premium streams (all markets), latest month.
WITH monthly AS (
    SELECT month, track_id, SUM(premium_streams) AS premium_streams
    FROM streams
    WHERE track_id <> 'OTHER'
    GROUP BY month, track_id
),
growth AS (
    SELECT month, track_id, premium_streams,
           premium_streams - LAG(premium_streams) OVER (PARTITION BY track_id ORDER BY month) AS delta
    FROM monthly
)
SELECT g.track_id, t.label, g.premium_streams, g.delta,
       ROUND(100.0 * g.delta / (g.premium_streams - g.delta), 1) AS delta_pct
FROM growth g
JOIN tracks t ON t.track_id = g.track_id
WHERE g.month = (SELECT MAX(month) FROM streams)
ORDER BY g.delta DESC
LIMIT 5;
