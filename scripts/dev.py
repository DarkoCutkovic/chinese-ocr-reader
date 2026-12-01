"""Start the API and exactly one OCR worker. Stop both with Ctrl+C."""
import argparse
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

parser=argparse.ArgumentParser()
parser.add_argument('--host',default='127.0.0.1')
parser.add_argument('--port',type=int,default=8000)
args=parser.parse_args()
if args.host not in ('127.0.0.1','localhost','::1') and not os.environ.get('READER_PASSWORD'):
    parser.error('Set READER_PASSWORD before exposing the app on a network.')
os.chdir(Path(__file__).resolve().parents[1])
children=[]
def stop(*_):
    for child in children:
        if child.poll() is None:
            child.terminate()
signal.signal(signal.SIGTERM,stop)
try:
    children.append(subprocess.Popen([sys.executable,'-m','uvicorn','reader.app:app','--host',args.host,'--port',str(args.port)]))
    children.append(subprocess.Popen([sys.executable,'-m','reader.processing']))
    print(f'Panel reader: http://{args.host}:{args.port}',flush=True)
    while all(p.poll() is None for p in children):
        time.sleep(.5)
except KeyboardInterrupt:
    pass
finally:
    stop()
    for child in children:
        try:
            child.wait(timeout=10)
        except subprocess.TimeoutExpired:
            child.kill()
