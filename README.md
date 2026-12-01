# Cold chain monitoring: starter code

Serverless cold chain monitoring on AWS: simulated sensors -> IoT Core -> Lambda -> DynamoDB / S3 / SNS, with Athena for history.
The full step-by-step roadmap is in the project doc. This folder holds the code and config it refers to.

```
simulator/   sensor simulator (works offline with --dry-run)
lambda/      spoilage logic (spoilage.py) and the Lambda entry point (handler.py)
iot/         IoT Core rule query
iam/         least-privilege policies (replace REGION, ACCOUNT_ID, YOUR-BUCKET)
athena/      table definition and queries
tools/       seed_history.py: creates 10 past shipments for Athena and the dashboard
dashboard/   Streamlit dashboard (DEMO=1 works without AWS)
tests/       281 tests: logic, scenarios, Lambda handler (fake AWS), dashboard data
```

## Try it on your laptop first (no AWS)

```bash
pip install -r requirements.txt
python -m pytest tests -q                                          # all tests should pass
python simulator/simulator.py --dry-run --no-sleep --scenario drift --duration 120
python tools/seed_history.py --out seed_data
DEMO=1 streamlit run dashboard/app.py
```

## Simulator scenarios

| Scenario | Story | Expected result |
| --- | --- | --- |
| `normal` | Stays near 5 C | No alert |
| `drift` | Cooling fails at 20 s, rises 0.05 C/s to 10 C, then recovers | RISK about 40-50 s before BREACH |
| `spike` | Door open, 9.5 C for 10 s | BREACH, no RISK first |
| `wobble` | Slow swing up to 6.2 C inside the safe range | No alert |

The simulator stops after `--duration` seconds (default 300) so it cannot run up a bill if you forget it.

## Lambda settings

Package: zip `lambda/handler.py` and `lambda/spoilage.py` together. Runtime Python 3.12, handler `handler.lambda_handler`.

| Environment variable | Default | Meaning |
| --- | --- | --- |
| `READINGS_TABLE` | ColdChainReadings | DynamoDB table (key: shipment_id String, ts Number) |
| `STATE_TABLE` | ColdChainState | DynamoDB table (key: shipment_id String) |
| `ALERT_TOPIC_ARN` | (none) | SNS topic ARN. Without it, alerts are only logged. |
| `TEMP_MIN` / `TEMP_MAX` | 2 / 8 | Allowed temperature range in C |
| `HUMIDITY_MAX` | 80 | Humidity limit in % (our assumption) |
| `HORIZON_SEC` | 120 | RISK if the trend reaches a limit within this many seconds |
| `MIN_SLOPE` | 0.02 | Ignore trends slower than this (C per second) |
| `WATCH_MARGIN` | 2.5 | Only predict when within this many C of a limit |
| `WINDOW` | 30 | Readings used for the trend |
| `MIN_POINTS` | 10 | Readings needed before predicting |
| `ALERT_COOLDOWN_SEC` | 120 | Minimum gap between repeat alerts of the same level |

## Dashboard (real mode)

```bash
export AWS_REGION=ap-south-1
export ATHENA_OUTPUT=s3://YOUR-BUCKET/athena-results/
streamlit run dashboard/app.py
```

Never commit anything from `certs/`.
