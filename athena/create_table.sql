-- Run these one at a time in the Athena query editor (region: Mumbai).
-- Replace YOUR-BUCKET with your S3 bucket name.

CREATE DATABASE IF NOT EXISTS coldchain;

CREATE EXTERNAL TABLE IF NOT EXISTS coldchain.readings (
  shipment_id string,
  ts          bigint,
  temp_c      double,
  humidity    double
)
ROW FORMAT SERDE 'org.apache.hive.hcatalog.data.JsonSerDe'
LOCATION 's3://YOUR-BUCKET/raw/';

-- Quick check: this should return rows after the simulator or the seed script has run.
SELECT * FROM coldchain.readings LIMIT 10;
