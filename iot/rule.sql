-- IoT Core rule query. Create the rule with this query, then add TWO actions:
--   1. Lambda   -> coldchain-spoilage
--   2. S3       -> bucket YOUR-BUCKET, key:  raw/${topic(2)}/${timestamp()}.json
SELECT * FROM 'coldchain/+/telemetry'
