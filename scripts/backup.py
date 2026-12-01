"""Create a consistent SQLite snapshot plus files. Stop the worker during backup."""
import argparse
import datetime
import sqlite3
import tarfile
import tempfile
from pathlib import Path
from reader.db import DATA

parser=argparse.ArgumentParser()
parser.add_argument('destination',help='Directory outside the live reader data directory')
args=parser.parse_args()
destination=Path(args.destination).resolve()
if destination==DATA or DATA in destination.parents:
    parser.error('Backup destination must be outside READER_DATA.')
destination.mkdir(parents=True,exist_ok=True)
archive=destination / f'panel-{datetime.datetime.now(datetime.timezone.utc):%Y%m%d-%H%M%S}.tar.gz'
with tempfile.TemporaryDirectory() as temporary:
    snapshot=Path(temporary)/'reader.sqlite3'
    with sqlite3.connect(DATA/'reader.sqlite3') as source, sqlite3.connect(snapshot) as target:
        source.backup(target)
    with tarfile.open(archive,'w:gz') as tar:
        tar.add(snapshot,arcname='reader.sqlite3')
        for name in ('documents','session.key'):
            path=DATA/name
            if path.exists():
                tar.add(path,arcname=name)
archive.chmod(0o600)
print(archive)
