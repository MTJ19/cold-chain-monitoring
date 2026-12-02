# ColdChain frontend

A browser application backed by the project's existing AWS services. The server binds only
to `127.0.0.1`, and AWS credentials remain in the Python process. This local server is not
intended for direct public hosting. Public deployment needs authentication and a hosted backend.

## Start

From the repository root, with the existing virtual environment:

```sh
.venv/bin/python tools/run_aws_dashboard.py --frontend
```

Enter the current dashboard IAM user's credentials at the hidden prompts. Open
http://127.0.0.1:3000. No credentials are saved by the launcher.

Alternatively, with an existing AWS SDK credential provider configured:

```sh
export AWS_REGION=ap-south-1
export ATHENA_OUTPUT=s3://YOUR-BUCKET/athena-results/
.venv/bin/python frontend/server.py
```

`STATE_TABLE` defaults to `ColdChainState`; `FRONTEND_PORT` defaults to `3000`.
`IOT_ENDPOINT` overrides the existing project endpoint. The credential-prompt launcher is
configured for this project's account and bucket.

## Features

- Overview with real shipment counts, last-reading freshness, and temperature history.
- Shipment search, status filtering, shipment details, and CSV export.
- Athena historical excursion reports and CSV export.
- Latest recorded alert for each shipment (not an email delivery log).
- Simulator with normal, drift, spike and wobble scenarios; start, stop, progress and output.
- Project explanation and architecture.
- Responsive layouts, keyboard controls, reduced-motion support, and labeled charts.

Live shipment data refreshes every 10 seconds. History is cached for 60 seconds and trends
for 30 seconds to limit Athena requests. Timestamps use the viewer's local timezone.
The simulator needs `certs/device.pem.crt`, `certs/private.pem.key`, and
`certs/AmazonRootCA1.pem`; these files are excluded from Git. Normal runs should not send
alerts, while drift and spike runs may trigger the existing SNS email subscriptions.

Only one simulation can run through this frontend at a time. Runs are limited to 300
seconds. These are simulated sensor readings through real AWS services, not physical sensors.
