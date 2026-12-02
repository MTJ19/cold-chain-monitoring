"""Prompt privately for AWS credentials, validate them, then run the dashboard."""
import getpass
import os
from pathlib import Path
import subprocess
import sys

import boto3
from botocore.exceptions import BotoCoreError, ClientError


def main():
    print('Cold chain dashboard — AWS login\n')
    print('Enter the CURRENT coldchain-dashboard credentials.')
    print('Typing and pasting will be hidden. Credentials are kept in memory only.\n')
    access_key = getpass.getpass('Access key ID (hidden): ').strip()
    secret_key = getpass.getpass('Secret access key (hidden): ').strip()
    if not access_key or not secret_key:
        print('Both fields are required. Nothing was saved.')
        return 1
    session_token = getpass.getpass('Session token (hidden): ').strip() if access_key.startswith('ASIA') else None
    session = boto3.Session(aws_access_key_id=access_key, aws_secret_access_key=secret_key,
                            aws_session_token=session_token, region_name='ap-south-1')
    try:
        account = session.client('sts').get_caller_identity()['Account']
        if account != '240039020554':
            print('These credentials belong to a different account. Stopped.')
            return 1
        result = session.client('dynamodb').scan(TableName='ColdChainState', Select='COUNT')
        print(f"\nAWS access verified. Found {result['Count']} shipment states.")
    except ClientError as exc:
        print('\nAWS rejected the connection:', exc.response['Error']['Code'])
        print('Check the current keys with the account owner. Nothing was saved.')
        return 1
    except BotoCoreError:
        print('\nCould not connect to AWS. Check the network and try again.')
        return 1

    env = dict(os.environ)
    for name in ('AWS_PROFILE', 'AWS_SESSION_TOKEN', 'AWS_SECURITY_TOKEN'):
        env.pop(name, None)
    env.update(AWS_ACCESS_KEY_ID=access_key, AWS_SECRET_ACCESS_KEY=secret_key,
               AWS_REGION='ap-south-1', AWS_DEFAULT_REGION='ap-south-1',
               ATHENA_OUTPUT='s3://coldchain-tanish-240039020554/athena-results/',
               STATE_TABLE='ColdChainState', DEMO='0')
    if session_token:
        env['AWS_SESSION_TOKEN'] = session_token
    if '--frontend' in sys.argv:
        print('Starting ColdChain frontend at http://127.0.0.1:3000\n')
        return subprocess.call([sys.executable, 'frontend/server.py'],
                               cwd=Path(__file__).resolve().parent.parent, env=env)
    print('Starting AWS dashboard at http://127.0.0.1:8503\n')
    return subprocess.call([sys.executable, '-m', 'streamlit', 'run', 'dashboard/app.py',
                            '--server.address', '127.0.0.1', '--server.port', '8503',
                            '--browser.gatherUsageStats', 'false'],
                           cwd=Path(__file__).resolve().parent.parent, env=env)


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print('\nStopped. No credentials were saved.')
