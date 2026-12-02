"""Local frontend and AWS API. Run through tools/run_aws_dashboard.py --frontend."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError, NoCredentialsError

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / 'frontend' / 'public'
REGION = os.environ.get('AWS_REGION', 'ap-south-1')
OUTPUT = os.environ.get('ATHENA_OUTPUT', '')
SESSION = boto3.Session(region_name=REGION)
CONFIG = Config(connect_timeout=8, read_timeout=20, retries={'max_attempts': 2})
CACHE = {}
LOCK = threading.Lock()
SIM = {'process': None, 'shipment': None, 'scenario': None, 'duration': 0, 'started': 0, 'lines': [], 'exit_code': None}
ID = re.compile(r'^[A-Za-z0-9_-]{1,40}$')


def athena(sql):
    if not OUTPUT:
        raise ValueError('Set ATHENA_OUTPUT to the project’s Athena result folder.')
    client = SESSION.client('athena', config=CONFIG)
    qid = client.start_query_execution(QueryString=sql, QueryExecutionContext={'Database': 'coldchain'},
                                     ResultConfiguration={'OutputLocation': OUTPUT})['QueryExecutionId']
    deadline = time.monotonic() + 50
    while time.monotonic() < deadline:
        status = client.get_query_execution(QueryExecutionId=qid)['QueryExecution']['Status']
        if status['State'] == 'SUCCEEDED':
            rows = []
            for page in client.get_paginator('get_query_results').paginate(QueryExecutionId=qid):
                rows.extend([[c.get('VarCharValue', '') for c in r['Data']] for r in page['ResultSet']['Rows']])
            return [dict(zip(rows[0], row)) for row in rows[1:]] if rows else []
        if status['State'] in ('FAILED', 'CANCELLED'):
            raise ValueError(status.get('StateChangeReason', 'The Athena query failed.'))
        time.sleep(.6)
    client.stop_query_execution(QueryExecutionId=qid)
    raise ValueError('History query timed out. Try refreshing in a moment.')


def cached(key, fn, ttl=60):
    with LOCK:
        hit = CACHE.get(key)
        if hit and time.monotonic() - hit[0] < ttl:
            return hit[1]
    value = fn()
    with LOCK:
        CACHE[key] = (time.monotonic(), value)
    return value


def shipments():
    client = SESSION.client('dynamodb', config=CONFIG)
    from boto3.dynamodb.types import TypeDeserializer
    decode = TypeDeserializer().deserialize
    rows = []
    for page in client.get_paginator('scan').paginate(TableName=os.environ.get('STATE_TABLE', 'ColdChainState')):
        for item in page.get('Items', []):
            d = {k: decode(v) for k, v in item.items()}
            rows.append({'id': d['shipment_id'], 'status': d.get('last_status', 'UNKNOWN'),
                         'temperature': float(d.get('last_temp_c', 0)), 'humidity': float(d.get('last_humidity', 0)),
                         'ts': int(d.get('last_ts', 0)), 'message': d.get('last_message', ''),
                         'alert_status': d.get('last_alert_status', 'OK'),
                         'alert_ts': float(d.get('last_alert_ts', 0)) * 1000})
    return sorted(rows, key=lambda r: r['ts'], reverse=True)


def history():
    rows = athena('SELECT shipment_id, count(*) AS readings, count_if(temp_c < 2 OR temp_c > 8) AS out_of_range, '
                  'round(100.0 * count_if(temp_c < 2 OR temp_c > 8) / count(*), 2) AS pct_out_of_range, '
                  'round(max(temp_c), 2) AS max_temp_c, round(min(temp_c), 2) AS min_temp_c '
                  'FROM coldchain.readings GROUP BY shipment_id ORDER BY pct_out_of_range DESC')
    return [{k: (v if k == 'shipment_id' else float(v)) for k, v in r.items()} for r in rows]


def simulation_state():
    with LOCK:
        p = SIM['process']
        return {k: v for k, v in SIM.items() if k != 'process'} | {'running': p is not None and p.poll() is None}


def start_simulation(body):
    scenario = body.get('scenario', 'normal')
    shipment = body.get('shipment', '')
    duration = body.get('duration', 30)
    if scenario not in ('normal', 'drift', 'spike', 'wobble') or not ID.fullmatch(shipment):
        raise ValueError('Use a valid shipment ID and scenario.')
    if type(duration) is not int or not 10 <= duration <= 300:
        raise ValueError('Choose a duration between 10 and 300 seconds.')
    files = [ROOT / 'certs' / f for f in ('device.pem.crt', 'private.pem.key', 'AmazonRootCA1.pem')]
    if not all(p.is_file() for p in files):
        raise ValueError('The device certificate files are missing from certs/.')
    with LOCK:
        if SIM['process'] and SIM['process'].poll() is None:
            raise ValueError('A simulation is already running. Stop it before starting another.')
        command = [sys.executable, '-u', str(ROOT / 'simulator/simulator.py'), '--scenario', scenario,
                   '--shipment', shipment, '--duration', str(duration), '--endpoint',
                   os.environ.get('IOT_ENDPOINT', 'a2ejnmbqja8499-ats.iot.ap-south-1.amazonaws.com'),
                   '--cert', str(files[0]), '--key', str(files[1]), '--ca', str(files[2])]
        p = subprocess.Popen(command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        SIM.update(process=p, shipment=shipment, scenario=scenario, duration=duration,
                   started=time.time(), lines=[], exit_code=None)
    def collect():
        for line in p.stdout:
            with LOCK:
                SIM['lines'] = (SIM['lines'] + [line.strip()])[-400:]
        code = p.wait()
        with LOCK:
            SIM['exit_code'] = code
            CACHE.clear()
    threading.Thread(target=collect, daemon=True).start()
    return simulation_state()


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(STATIC), **kwargs)

    def end_headers(self):
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'same-origin')
        self.send_header('Content-Security-Policy', "default-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; img-src 'self' data:; script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'")
        self.send_header('Cache-Control', 'no-store')
        super().end_headers()

    def reply(self, value, status=200):
        data = json.dumps(value).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def error_reply(self, exc):
        if isinstance(exc, NoCredentialsError):
            return self.reply({'error': 'AWS sign-in is required to load shipments and history. Start the frontend with tools/run_aws_dashboard.py --frontend and enter your current credentials in the terminal.'}, 503)
        if isinstance(exc, ClientError):
            message = exc.response['Error'].get('Message', 'AWS access failed.')
        elif isinstance(exc, ValueError):
            message = str(exc)
        else:
            message = 'Could not connect to AWS. Check your credentials and network, then refresh.'
        self.reply({'error': message}, 400)

    def do_GET(self):
        if self.headers.get('Host') not in (f'127.0.0.1:{self.server.server_port}', f'localhost:{self.server.server_port}'):
            return self.reply({'error': 'Host not allowed'}, 403)
        url = urlparse(self.path)
        if not url.path.startswith('/api/'):
            return super().do_GET()
        try:
            if url.path == '/api/shipments':
                self.reply({'items': shipments(), 'fetched_at': time.time() * 1000, 'region': REGION})
            elif url.path == '/api/history':
                self.reply({'items': cached('history', history)})
            elif url.path == '/api/trend':
                shipment = parse_qs(url.query).get('shipment', [''])[0]
                if not ID.fullmatch(shipment):
                    raise ValueError('Choose a valid shipment.')
                rows = cached('trend:' + shipment, lambda: athena(
                    f"SELECT ts, temp_c, humidity FROM coldchain.readings WHERE shipment_id = '{shipment}' ORDER BY ts"), 30)
                self.reply({'items': [{k: float(v) for k, v in r.items()} for r in rows]})
            elif url.path == '/api/simulation':
                self.reply(simulation_state())
            else:
                self.reply({'error': 'Not found'}, 404)
        except Exception as exc:
            self.error_reply(exc)

    def do_POST(self):
        if self.headers.get('Host') not in (f'127.0.0.1:{self.server.server_port}', f'localhost:{self.server.server_port}'):
            return self.reply({'error': 'Host not allowed'}, 403)
        # Local operation controls accept only requests from this exact origin.
        origin = self.headers.get('Origin')
        if origin != f'http://{self.headers.get("Host")}':
            return self.reply({'error': 'Origin not allowed'}, 403)
        if self.headers.get('Content-Type') != 'application/json':
            return self.reply({'error': 'JSON required'}, 415)
        try:
            length = int(self.headers.get('Content-Length', 0))
            if not 0 < length <= 4096:
                raise ValueError('Invalid request size.')
            body = json.loads(self.rfile.read(length))
            if not isinstance(body, dict):
                raise ValueError('Invalid request.')
            if self.path == '/api/simulation/start':
                self.reply(start_simulation(body))
            elif self.path == '/api/simulation/stop':
                with LOCK:
                    if SIM['process'] and SIM['process'].poll() is None:
                        SIM['process'].terminate()
                self.reply(simulation_state())
            else:
                self.reply({'error': 'Not found'}, 404)
        except Exception as exc:
            self.error_reply(exc)


if __name__ == '__main__':
    port = int(os.environ.get('FRONTEND_PORT', 3000))
    server = ThreadingHTTPServer(('127.0.0.1', port), Handler)
    print(f'ColdChain frontend: http://127.0.0.1:{port}', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        if SIM['process'] and SIM['process'].poll() is None:
            SIM['process'].terminate()
        server.server_close()
