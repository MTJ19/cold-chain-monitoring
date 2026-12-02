# Cloud-Based Cold Chain Monitoring System with Predictive Spoilage Alerts

Course project for **UCS531 Cloud Computing**, Thapar Institute of Engineering and Technology.
Team: Tanish and Mrityunjay. Faculty: Dr. V. P. Singh.
Cloud: Amazon Web Services (AWS), region **Asia Pacific (Mumbai), `ap-south-1`**.

This document is the complete record of the project: what it does, how every part works, how it was built (Phase 0 to Phase 6), the test results and evidence, the problems met and how they were fixed, how to run and demo it, and what remains.

Placeholders used below: `<ACCOUNT_ID>` is the 12-digit AWS account number, `<ENDPOINT>` is the IoT Core device data endpoint (`xxxxxxxx-ats.iot.ap-south-1.amazonaws.com`). Neither is secret, but they are left out so this file is safe to share. **No access keys, secret keys or certificate files appear in this document or in the repository.**

---

## 1. What the project does, in plain words

Vaccines, medicines and fresh food must stay inside a temperature range during transport. For vaccines this is typically **2 to 8 °C**. If a refrigerated truck drifts out of range, the goods can spoil, and by the time anyone notices it is usually too late.

This system:

1. **Reads** temperature and humidity from a truck's sensor every second (simulated in software, since no hardware is available).
2. **Sends** every reading to the cloud over MQTT, the standard IoT messaging protocol.
3. **Checks** each reading the moment it arrives. It raises a **BREACH** alert if the temperature is already outside 2 to 8 °C (or humidity above 80 %), and a **RISK** alert earlier, when the trend shows it *will* leave the range soon.
4. **Emails** the operator when the situation gets worse.
5. **Stores** every reading, both as a live record (for the dashboard) and as an archive (for history).
6. **Analyses** past shipments with SQL and shows a **dashboard**: current status of shipments, the share of out-of-range readings for each shipment, and a temperature curve.

The new idea compared with a plain threshold alarm is the **predictive** RISK alert: it fires *before* the limit is crossed, which gives staff time to act. In the drift tests it gave about **45 to 48 seconds** of warning.

---

## 2. Architecture

```
 Sensor simulator (laptop)
        |  MQTT over TLS, X.509 device certificate
        v
 AWS IoT Core  --  topic: coldchain/<shipment_id>/telemetry
        |
   IoT Rule:  SELECT * FROM 'coldchain/+/telemetry'
        |
        +--------------------+
        |                    |
        v                    v
  Lambda function      S3 bucket (archive)
  coldchain-spoilage   raw/<shipment_id>/<time>.json
        |                    |
        +--> DynamoDB        +--> Athena (SQL over the archive)
        |    ColdChainReadings        |
        |    ColdChainState           v
        |                       Streamlit dashboard
        +--> SNS topic coldchain-alerts --> email to the operator
```

**Message format.** Topic: `coldchain/<shipment_id>/telemetry`. Payload:

```json
{"shipment_id": "SHP-004", "ts": 1795087026220, "temp_c": 5.01, "humidity": 59.8}
```

`ts` is the Unix time in milliseconds. The simulator publishes with QoS 1 and the client id `coldchain-<shipment>`.

**Why this design.** The whole pipeline is *serverless*: nothing is a server we must install, patch or keep running. Each piece starts when a message arrives and costs almost nothing when idle.

### Real-time versus batch

| Part | Type | Detail |
| --- | --- | --- |
| IoT Rule to Lambda, DynamoDB, SNS | **Near-real-time, event-driven** | Every reading is analysed the moment it arrives (about a second end to end). The RISK prediction is a sliding-window analysis over the live stream. Alerts reach the inbox within seconds. |
| Live shipments table | Current state | Updated on every reading; the page itself refreshes when reloaded. |
| S3 + Athena history and charts | **Batch / on demand** | Queried when the page loads. |
| The sensor | Simulated | The data path is real, the sensor is software. |

No dedicated stream engine (Kinesis Data Analytics or Flink) is used. One Lambda call per reading is enough at this scale.

---

## 3. AWS services used and why

| Service | Role in the project | Why this one |
| --- | --- | --- |
| **IoT Core** | Receives MQTT messages from the sensor. Authenticates devices with X.509 certificates. Hosts the rule that fans each message out. | Built for device messaging. Handles TLS and per-device permissions. |
| **Lambda** | Runs the spoilage logic once per message. | Pay per run, no server. |
| **DynamoDB** | `ColdChainReadings` stores every reading. `ColdChainState` stores the latest status and last alert for each shipment. | Fast key-value reads and writes, on-demand pricing. |
| **S3** | Archive of every raw reading as small JSON files. | Cheap and durable, and Athena reads it directly. |
| **Athena** | Runs SQL over the S3 archive for history and reports. | No database to manage. You pay per data scanned (kilobytes here). |
| **SNS** | Sends the alert email. | Simple topic and subscription model. |
| **IAM** | Permissions for every service and person, as least privilege. | Each component can do only what it needs. |

**Why not EC2 (viva answer).** EC2 is a virtual server that you rent by the hour and must manage: the operating system, patches, scaling and uptime. Our work is event-driven (one small calculation per message, bursts and long idle periods), so a server would sit idle and still bill. Lambda runs only when a reading arrives and scales automatically. EC2 would be the better choice for long-running, steady, custom-software workloads, which this is not.

**Why Kinesis was dropped.** The original proposal listed Amazon Kinesis as a stream buffer. At this scale (one device, one message per second) the IoT Rule can call Lambda directly, so Kinesis would add cost and complexity without benefit. Kinesis becomes useful with thousands of devices that need replay or ordered buffering. **Action item: tell Dr. Singh that Kinesis was removed from the design and why, because the submitted proposal still lists it.**

---

## 4. The spoilage logic

Implemented in `lambda/spoilage.py` as plain Python with no AWS imports, so it is unit-tested on a laptop.

| Status | Condition |
| --- | --- |
| **BREACH** | Temperature below 2.0 °C or above 8.0 °C (exactly 2.0 and 8.0 are still safe), **or** humidity above 80 %. |
| **RISK** | All of these hold: at least 10 readings exist; the trend slope over the last 30 readings is at least 0.02 °C per second (rising or falling); the temperature is within 2.5 °C of a limit (above 5.5 °C when rising, below 4.5 °C when falling); and the trend line reaches that limit within 120 seconds. |
| **OK** | Everything else. |

**The trend** is the least-squares slope of temperature against time over the last 30 readings (including the new one).

**Why those numbers.** The slope floor (0.02 °C/s) and the 2.5 °C watch margin exist to avoid false alarms when temperature merely wobbles inside the safe range. The first version false-alarmed on 84 of 200 simulated wobble runs. Increasing the window to 30 readings, setting the slope floor to 0.02 and the margin to 2.5 °C removed the false alarms in the `wobble` scenario while keeping the early warning on real drifts. The 2 to 8 °C range is the standard cold chain range for vaccines. The **80 % humidity limit is our own assumption**, and the report should say so.

**Alert de-duplication** (`should_alert`). Nobody wants an email every second, so:
- An alert is sent when the status gets **worse** than the last alert (OK to RISK to BREACH).
- Repeats of the same level wait at least **120 seconds** (cooldown).
- OK never alerts. After a calm cooldown (an OK reading arrives 120 s or more after the last alert), the old incident is forgotten (`last_alert_status` returns to OK, the alert time is kept) so the next incident alerts at once.

All limits are Lambda environment variables, so they can be changed without touching the code (see Section 8).

---

## 5. Build log, phase by phase

### Phase 0: Local setup (2026-11-18)

- Downloaded and unzipped the starter project `cold-chain-starter` to the Desktop (`C:\Users\hp\OneDrive\Desktop\cold-chain-starter`).
- Installed Python packages: `pip install -r requirements.txt` (`awsiotsdk`, `boto3`, `pandas`, `streamlit`, `pytest`).
- Ran the test suite: `python -m pytest tests -q` gave **281 passed**. The tests cover the logic, the simulator scenarios, the Lambda handler (using fake AWS clients) and the dashboard data code.
- Ran the simulator offline: `python simulator/simulator.py --dry-run --no-sleep --scenario drift --duration 120`.

**Simulator scenarios**

| Scenario | Story | Expected result |
| --- | --- | --- |
| `normal` | Stays near 5 °C | No alert |
| `drift` | Cooling fails at 20 s, rises about 0.05 °C/s to about 10 °C, then recovers | RISK shortly before BREACH |
| `spike` | Door opens: about 9.5 °C for 10 s | BREACH with no RISK first |
| `wobble` | Slow swing up to about 6.2 °C, inside the safe range | No alert |

The simulator stops itself after `--duration` seconds (default 300) so it cannot run up a bill if forgotten.

### Phase 1: AWS account, budget and identity

- Account on the AWS **Free plan** with credits. Working region fixed to **Mumbai (`ap-south-1`)**.
- Created a cost **Budget** with an email alert (initially $5 per month).
- **Identity decision.** The root account owns everything and can spend without limit, so it is used only for billing and MFA. Day-to-day work uses an **IAM user, `tanish-admin`**.
- **Root MFA** is on (authenticator app), and root has **zero access keys**.

### Phase 2: Connect the device to IoT Core

1. **IoT policy** (from `iam/iot_device_policy.json`): the device may connect only as a client named `coldchain-*` and may publish only to `coldchain/*/telemetry`.
2. **Thing** `coldchain-sim-01` created, with an auto-generated certificate attached to the policy.
3. Downloaded the **device certificate, private key and Amazon Root CA 1**, and stored them in `D:\coldchain-certs` (outside OneDrive so they do not sync). Files: `device.pem.crt`, `private.pem.key`, `AmazonRootCA1.pem`. The private key can only be downloaded once.
4. Found the **device data endpoint** through the IoT **MQTT test client, Connection details**.
5. In the MQTT test client we subscribed to `coldchain/+/telemetry`, then ran the simulator against the real endpoint. **Messages appeared in the console**, proving the device, certificate, policy and topic work.

### Phase 3: Process and store

1. **DynamoDB tables**, both with **on-demand** capacity:
   - `ColdChainReadings`: partition key `shipment_id` (String), sort key `ts` (Number). One row per reading, with `temp_c`, `humidity` and `status`.
   - `ColdChainState`: partition key `shipment_id` (String). One row per shipment with `last_status`, `last_message`, `last_temp_c`, `last_humidity`, `last_ts`, `last_alert_status`, `last_alert_ts`.
2. **IAM policy and role for Lambda** (`coldchain-lambda-policy`, `coldchain-lambda-role`). Allowed only: `PutItem` and `Query` on `ColdChainReadings`; `PutItem` and `GetItem` on `ColdChainState`; `sns:Publish` on the one topic `coldchain-alerts`; and CloudWatch Logs.
3. **Lambda function `coldchain-spoilage`**: Python 3.12, x86_64, handler `handler.lambda_handler`, timeout 15 s, 128 MB. Code package = `handler.py` + `spoilage.py` zipped **at the top level of the zip**.
4. **What the handler does for each message:** read the previous 29 readings for that shipment, run `evaluate`, store the new reading with its status, update the state row, and publish to SNS if `should_alert` says so. Malformed messages are ignored without error.
5. **Console test** with `{"shipment_id": "SHP-TEST", "ts": 1795070000000, "temp_c": 5.0, "humidity": 60.0}` returned status `OK`; rows appeared in both tables (326 ms, 91 MB of 128 MB used).
6. **IoT Rule `coldchain_rule`**: `SELECT * FROM 'coldchain/+/telemetry'` with a Lambda action.
7. **End-to-end run** with `--scenario drift --shipment SHP-002`: readings flowed into DynamoDB and `ColdChainState` recorded `last_alert_status = BREACH`.

### Phase 4: Alerts, archive and history

1. **SNS topic `coldchain-alerts`** (Standard) with a confirmed **email subscription**. The Lambda gets the topic through `ALERT_TOPIC_ARN`.
2. **Alert test** with a fresh shipment (`SHP-003`, drift scenario). A fresh ID matters because the state table remembers the last alert.
3. **S3 bucket** `coldchain-tanish-<ACCOUNT_ID>` (private, Block All Public Access on).
4. **Second IoT Rule action**: store each message in S3 with key `raw/${topic(2)}/${timestamp()}.json` (role `coldchain-iot-s3-role`). A 60-second `normal` run on `SHP-004` produced **60 objects of about 81 bytes**.
5. **Athena**: query results go to `s3://<bucket>/athena-results/`. Database `coldchain`, table `coldchain.readings` (`shipment_id string, ts bigint, temp_c double, humidity double`) with the JSON SerDe over `s3://<bucket>/raw/`.
6. **History data.** `python tools/seed_history.py --out seed_data` generated 10 past shipments (`SHP-101` to `SHP-110`, 360 readings each), uploaded to `raw/seed/`. They are synthetic but realistic: some clean, some with excursions.

### Phase 5: Dashboard and security

1. **Streamlit dashboard** (`dashboard/app.py`). **Demo mode** (`DEMO=1`) uses local sample data and needs no AWS. **Real mode** reads live status from `ColdChainState` (DynamoDB) and history from Athena.
2. **Dedicated read-only IAM user `coldchain-dashboard`** with `dynamodb:Scan` on `ColdChainState` only, Athena query actions, Glue catalog reads, and S3 access to the project bucket only. No console login.
3. **Key handling.** The access key is entered only as environment variables in the command window, never written to a file. (A key shown in a screenshot was deleted and replaced the same day. Keys are rotated whenever exposed.)
4. **Security checklist completed:** root MFA on, root has no keys, S3 public access blocked, least-privilege roles for IoT, Lambda and the dashboard.

### Phase 6: Testing and demo preparation (2026-11-27)

Each test used a fresh shipment ID so earlier alert state could not hide a result.

| Test | Shipment | Scenario | Expected | Result |
| --- | --- | --- | --- | --- |
| 1 | SHP-T1 (Nov 20, run twice) | spike | One BREACH email, no RISK | **Passed.** One BREACH email per run (10:14 and 14:15 IST) |
| 2 | SHP-T2 | wobble, 240 s | No email | **Passed.** 240 readings, max 6.39 °C, all OK, no email |
| 3 | SHP-T3 | normal, 120 s | No email | **Passed.** 120 readings, max 5.25 °C, all OK, no email |
| 4 | SHP-T4 | drift, 150 s | RISK then BREACH | **Passed.** RISK 05:03:57 UTC (5.76 °C), BREACH 05:04:45 UTC (8.1 °C), **48 s** apart |
| 5 | SHP-T5 | spike, 90 s (re-check of Test 1) | One BREACH email | **Passed.** One email 11:16 IST, 9.46 °C. State row `last_alert_status = BREACH` |

The Test 4 RISK email read: "Temperature 5.8 C is rising 1.37 C/min; will reach 8.0 C in about 98 s". The wobble and normal tests together (360 readings) produced **zero false alarms**.

---

## 6. The dashboard, section by section

A single Streamlit page called **Cold chain monitor**. It only reads data.

**1. Live shipments** (source: DynamoDB `ColdChainState`). One row per shipment: `shipment_id`, `status` (of the latest reading), `temp_c`, `humidity`, `last_reading (UTC)`. A RISK or BREACH row needs attention. A stale `last_reading` suggests a dead sensor. It shows the *current* status, not alert history, so shipments whose test ended back in range read OK. Alert history lives in the emails and in `last_alert_status`.

**2. Spoilage across past shipments** (source: Athena over S3). A bar chart and table, worst first, of the percentage of readings outside 2 to 8 °C per shipment, with columns `readings`, `out_of_range`, `pct_out_of_range`, `max_temp_c`, `min_temp_c`. A missing bar means 0 % (a perfect trip). The percentage depends on shipment length, so a short test can outrank a long shipment.

**3. Temperature trend** (source: Athena, shipment chosen in a dropdown). A blue temperature line with the 8 °C upper limit (red) and the 2 °C lower limit (light blue). For SHP-T4 it shows the normal phase near 5 °C, the climb with the RISK alert while still in range, the crossing of 8 °C at 05:04:45, a peak of about 10 °C, and the recovery below 8 °C at about 05:05:47.

---

## 7. Evidence that it works

| Check | Result |
| --- | --- |
| Unit tests | 281 passed |
| Simulator to IoT Core | Messages visible in the MQTT test client |
| Lambda console test | Status `OK`, rows written to both tables |
| Drift `SHP-003` | RISK email 10:59:39 UTC, BREACH email 11:00:24 UTC, **45 s** apart |
| Drift `SHP-002` | RISK to BREACH **48.1 s** (from stored readings) |
| Drift `SHP-T4` | RISK 05:03:57 UTC to BREACH 05:04:45 UTC, **48.1 s** |
| Spike `SHP-T5` | One BREACH email, state `BREACH` |
| Wobble `SHP-T2` | 240 readings, all OK, no email, state `OK` |
| Normal `SHP-T3` | 120 readings, all OK, no email, state `OK` |
| S3 archive `SHP-004` | 60 objects, about 81 B each |
| Athena history | `SHP-103` 63 (17.5 %), `SHP-107` 59 (16.39 %), `SHP-105` and `SHP-109` 10 (2.78 %), others 0. Test shipments: T4 63 of 150 (42 %), T1 20 of 180 (11.11 %), T5 10 of 90 (11.11 %), T2 and T3 0 |
| Dashboard (real mode) | No demo banner. Live table, spoilage chart and trend chart match the Athena and DynamoDB data |

**Prediction accuracy (include in the report).** The RISK emails estimated 98 to 103 seconds to the limit, but the limit was actually reached after about 45 to 48 seconds. The prediction is a **straight-line (linear) trend** over the last 30 readings, which still includes the earlier flat period, and the simulated rise accelerates. So the "seconds to breach" figure **underestimates the urgency**: it is a useful warning, not an exact countdown. Using a shorter window near a limit or a curve fit would be an improvement.

**Known observations**
- The laptop clock runs about 1.5 to 2 seconds ahead of AWS, so alert times appear slightly earlier than reading times. It does not affect the logic.
- The `ColdChainState` row for `SHP-T1` shows `last_alert_status = OK` with alert time 0 even though two BREACH emails were sent. Test 5 (`SHP-T5`) recorded the alert correctly, so the pipeline is fine. The cause was not found; it is most likely related to repeated manual runs on the same shipment ID.
- `SHP-002`, `SHP-003` and `SHP-TEST` did not appear in the dashboard's spoilage chart although their readings exist in the Athena exports. Run query 1 from `athena/queries.sql` in the Athena editor and restart Streamlit to check.

---

## 8. Configuration reference

**Lambda environment variables** (code defaults)

| Variable | Default | Meaning |
| --- | --- | --- |
| `READINGS_TABLE` | ColdChainReadings | DynamoDB readings table |
| `STATE_TABLE` | ColdChainState | DynamoDB state table |
| `ALERT_TOPIC_ARN` | (none) | SNS topic ARN, `arn:aws:sns:ap-south-1:<ACCOUNT_ID>:coldchain-alerts`. Without it, alerts are only logged. |
| `TEMP_MIN` / `TEMP_MAX` | 2 / 8 | Allowed range in °C |
| `HUMIDITY_MAX` | 80 | Humidity limit in % (our assumption) |
| `HORIZON_SEC` | 120 | RISK if the trend reaches a limit within this many seconds |
| `MIN_SLOPE` | 0.02 | Ignore trends slower than this, in °C per second |
| `WATCH_MARGIN` | 2.5 | Predict only when within this many °C of a limit |
| `WINDOW` | 30 | Readings used for the trend |
| `MIN_POINTS` | 10 | Readings required before predicting |
| `ALERT_COOLDOWN_SEC` | 120 | Minimum gap between repeat alerts of the same level |

**Resource names**

| Resource | Name |
| --- | --- |
| IoT thing | `coldchain-sim-01` |
| IoT rule | `coldchain_rule` |
| Lambda function | `coldchain-spoilage` |
| Lambda role and policy | `coldchain-lambda-role`, `coldchain-lambda-policy` |
| DynamoDB tables | `ColdChainReadings`, `ColdChainState` |
| SNS topic | `coldchain-alerts` |
| S3 bucket | `coldchain-tanish-<ACCOUNT_ID>` |
| IoT-to-S3 role | `coldchain-iot-s3-role` |
| Athena database, table | `coldchain`, `readings` |
| IAM users | `tanish-admin` (console work), `coldchain-dashboard` (dashboard, read-only, no console), `mtj` (teammate, console) |

**Teammate access.** `mtj` signs in to the console through his own IAM user. Permissions come from the group `coldchain-project` (DynamoDB full access, SNS full access, Lambda full access) plus direct policies: Athena full access, S3 read-only, IoT config read-only and permission to change his own password. He has no IAM, billing or EC2 access. Athena may need S3 write access to save query results. Anyone with edit rights should avoid changing resources before a demo.

---

## 9. How to run everything

**Offline check (no AWS):**
```
pip install -r requirements.txt
python -m pytest tests -q
python simulator/simulator.py --dry-run --no-sleep --scenario drift --duration 120
set DEMO=1
streamlit run dashboard/app.py
```

**Send a scenario to AWS** (use a fresh shipment ID for each test):
```
python simulator/simulator.py --scenario drift --shipment SHP-D1 --duration 150 --endpoint <ENDPOINT> --cert D:\coldchain-certs\device.pem.crt --key D:\coldchain-certs\private.pem.key --ca D:\coldchain-certs\AmazonRootCA1.pem
```
Durations: spike 90 s, normal 120 s, drift 150 s, wobble 240 s.

**Dashboard on real data** (new command window; paste your own key values; never put them in a file; the file is `dashboard/app.py`, not `app.py`):
```
cd C:\Users\hp\OneDrive\Desktop\cold-chain-starter
set AWS_REGION=ap-south-1
set ATHENA_OUTPUT=s3://coldchain-tanish-<ACCOUNT_ID>/athena-results/
set STATE_TABLE=ColdChainState
set AWS_ACCESS_KEY_ID=<paste>
set AWS_SECRET_ACCESS_KEY=<paste>
cls
streamlit run dashboard/app.py
```
Run `cls` after the `set` lines so no secret stays on the screen. Do not set `DEMO=1` in the same window. Press **R** in the browser page to refresh.

**Pushing to GitHub**
```
git init
git branch -M main
git add .
git status
git commit -m "Cold chain monitoring system on AWS"
git remote add origin https://github.com/<username>/cold-chain-monitoring.git
git push -u origin main
```
Read `git status` before committing: no `.pem`, `.key`, `.crt`, key files or screenshots showing secrets. The `.gitignore` already excludes `certs/`, `*.pem`, `*.key`, `*.crt`, `seed_data/` and `*.zip`.

**Repository layout**
```
simulator/   sensor simulator (--dry-run works offline)
lambda/      spoilage.py (logic) and handler.py (Lambda entry point)
iot/         rule query
iam/         least-privilege policies (replace REGION, ACCOUNT_ID, YOUR-BUCKET)
athena/      table definition and queries
tools/       seed_history.py (10 past shipments)
dashboard/   Streamlit app (DEMO=1 works without AWS)
tests/       281 tests
```

---

## 10. Demo plan (about 6 minutes)

Before the demo: open a cmd window with the drift command typed (fresh ID such as `SHP-D1`), a second cmd window running the dashboard, a browser with DynamoDB `ColdChainState`, S3 `raw/` and Gmail, and your phone beside the laptop. Do not show any window with keys, and do not open the billing pages.

| Time | Action | Say |
| --- | --- | --- |
| 0:00 | Show the architecture | Simulated sensor to IoT Core, rule to Lambda and S3, DynamoDB, SNS, Athena, dashboard |
| 1:00 | Run the drift command | The fridge slowly warms; nothing is out of range yet |
| 1:30 | Refresh `ColdChainState` and the dashboard trend | Lambda updates the state live; the line climbs |
| about 2:15 | RISK email arrives | Predictive alert while still in range |
| about 3:00 | BREACH email arrives | Breach about 48 s later, so real lead time |
| 3:30 | Show S3 `raw/` and the spoilage report | Every reading is archived and queryable |
| 4:30 | Show the Phase 6 results table | Spike, wobble, normal and drift all behaved; 360 readings with no false alarms |
| 5:30 | Cost | Serverless, a few cents |

Fallback: if the network fails, walk through the screenshots and the results table. If an email is slow, show `ColdChainState` turning BREACH.

---

## 11. Problems met and how they were solved

| Problem | Cause | Fix |
| --- | --- | --- |
| Wobble scenario false-alarmed in 84 of 200 simulated runs | Window too short, thresholds too sensitive | Window 30, minimum slope 0.02 °C/s, watch margin 2.5 °C, wobble peak 6.2 °C |
| Lambda handler tests errored in the build environment | `boto3` not installed there | Installed `boto3` and `streamlit`; all tests then passed |
| CloudShell showed "account verification in progress" | New account still being verified | Found the endpoint through the MQTT test client |
| Unsure whether signed in as root or IAM | The console looked similar | Checked the IAM Users list and account dropdown, then created `tanish-admin` |
| Athena landing page offered SageMaker Unified Studio | Console redesign | Used the plain **Query editor** and set the result location first |
| Dashboard showed a "Demo mode" banner | `DEMO=1` still set in that window | New window without `DEMO` |
| Dashboard secret keys appeared in screenshots (twice) | Typed `set` lines were visible on screen | Deleted the exposed key each time and created a new one; use `cls` and never screenshot the key window |
| `streamlit run app.py` failed: "File does not exist" | The app is in the `dashboard` folder | `streamlit run dashboard/app.py` |
| Monthly cost of about $22 | Other ongoing AWS projects in the same account, not this one (EC2, VPC) | Cost Explorer with the **Credit** charge type excluded, grouped by service |
| `SHP-T1` state row shows OK with alert time 0 | Unknown; repeated manual runs on one ID | Re-tested with a fresh ID (`SHP-T5`), which behaved correctly |

---

## 12. Cost and security notes

- Cold chain services run in the free tier or cost cents at this volume.
- The account has other projects running. Credits cover the bill, but at the current spend they last about two months, so check Cost Explorer weekly.
- The original $5 budget is always exceeded by the other projects, so raise it to a realistic figure (about $45 per month, alert at 80 %).
- **Security measures:** root has MFA and no keys; work uses a named IAM user; every service role is least privilege; devices authenticate with certificates and can only publish to `coldchain/*/telemetry`; S3 is private; certificates sit outside OneDrive; the dashboard user is read-only; access keys are never stored in files; IAM access keys never expire on their own, so **delete or deactivate them after submission**.
- AWS Settings "Projects" (settings.aws.com) create a separate new account, so an existing build cannot be moved into one; it would have to be rebuilt, in a different region (us-east-2, eu-north-1 or ap-southeast-2).

---

## 13. Likely viva questions

1. **Why serverless and not EC2?** Event-driven small work, pay only per run, no server maintenance, automatic scaling.
2. **Why was Kinesis removed?** One device at one message per second does not need a stream buffer. IoT Rule to Lambda is simpler and cheaper. Kinesis fits large fleets and replay needs.
3. **How does prediction work?** Least-squares slope over the last 30 readings. RISK if the slope is at least 0.02 °C/s, the temperature is within 2.5 °C of a limit and the limit is reached within 120 s.
4. **Is it real time?** Each reading is analysed as it arrives (event-driven, about a second end to end). History through Athena is batch.
5. **How do you avoid false alarms and alert spam?** Slope floor and watch margin, plus escalation-only alerts and a 120 s cooldown. Wobble and normal tests: 360 readings, no alerts.
6. **How are devices secured?** X.509 certificate for each device, TLS, and an IoT policy limiting connect and publish.
7. **Why two DynamoDB tables?** Readings are an append-only time series (key: shipment and time). State is one small row per shipment for fast "current status" reads and alert de-duplication.
8. **Why S3 and Athena as well as DynamoDB?** DynamoDB serves live reads. S3 is cheap long-term storage, and Athena gives SQL analysis without a database server.
9. **Where does 2 to 8 °C come from?** Standard cold chain range for vaccines and many medicines. The 80 % humidity limit is our own assumption.
10. **What are the limits?** Simulated sensor, one device, email only (SMS in India needs DLT registration), assumed humidity limit, and a linear trend that underestimates urgency on an accelerating rise.
11. **Early-warning result?** 45 to 48 seconds between RISK and BREACH in three drift runs (SHP-003, SHP-002, SHP-T4).
12. **What happens with real sensors?** The same MQTT topic and message format; only the sender changes.

---

## 14. What is left

- [ ] Final screenshots for the report: RISK and BREACH emails, the IoT rule with two actions, S3 `raw/` folder, DynamoDB tables, Athena results, the dashboard, the Phase 6 results table. Keep them in an `evidence` folder and exclude any that show keys.
- [ ] Write the report and slides, and rehearse the demo with a throwaway shipment ID.
- [ ] Tell Dr. Singh that Kinesis was removed from the design.
- [ ] Confirm the real submission deadline (planned lab checkpoints: 4, 11 and 18 December).
- [ ] Raise the budget to a realistic figure.
- [ ] Check why SHP-002, SHP-003 and SHP-TEST are missing from the spoilage chart.
- [ ] After submission: delete the dashboard access key and `mtj`'s extra permissions if no longer needed.
- [ ] Optional extras: prediction accuracy over many runs, a cleanup step, auto-refreshing live table, or bring Kinesis back as an extension.

---

## 15. Glossary

- **MQTT**: lightweight publish/subscribe protocol used by IoT devices.
- **Topic**: the address a message is published to, e.g. `coldchain/SHP-004/telemetry`.
- **X.509 certificate**: a digital identity that proves which device is connecting.
- **IoT Rule**: SQL-like filter that routes matching messages to other services.
- **Serverless**: you run code without managing servers; the provider starts it on demand.
- **On-demand capacity**: DynamoDB billing per request, with no capacity planning.
- **Least privilege**: each component gets only the permissions it needs.
- **SerDe**: the "serializer/deserializer" that tells Athena how to read a file format such as JSON.
- **Slope**: how fast the temperature is changing, in °C per second.
- **Cooldown**: the minimum time between two alerts of the same level.
