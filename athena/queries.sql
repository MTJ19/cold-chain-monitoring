-- 1. Spoilage summary per shipment (limits: 2 to 8 C). Worst shipments first.
SELECT shipment_id,
       count(*)                                           AS readings,
       count_if(temp_c > 8 OR temp_c < 2)                 AS out_of_range,
       round(100.0 * count_if(temp_c > 8 OR temp_c < 2) / count(*), 2) AS pct_out_of_range,
       round(max(temp_c), 1)                              AS max_temp_c,
       round(min(temp_c), 1)                              AS min_temp_c
FROM coldchain.readings
GROUP BY shipment_id
ORDER BY pct_out_of_range DESC;

-- 2. Hourly average and peak temperature for one shipment (change the id).
SELECT date_trunc('hour', from_unixtime(ts / 1000)) AS hour,
       round(avg(temp_c), 2) AS avg_temp_c,
       round(max(temp_c), 2) AS max_temp_c
FROM coldchain.readings
WHERE shipment_id = 'SHP-001'
GROUP BY 1
ORDER BY 1;

-- 3. Every moment a shipment went out of range (audit trail).
SELECT shipment_id,
       from_unixtime(ts / 1000) AS reading_time_utc,
       temp_c,
       humidity
FROM coldchain.readings
WHERE temp_c > 8 OR temp_c < 2
ORDER BY shipment_id, ts;

-- 4. Daily count of out-of-range readings across all shipments (trend over time).
SELECT date(from_unixtime(ts / 1000)) AS day,
       count_if(temp_c > 8 OR temp_c < 2) AS out_of_range_readings,
       count(*) AS readings
FROM coldchain.readings
GROUP BY 1
ORDER BY 1;
