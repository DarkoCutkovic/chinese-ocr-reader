"""Import the real CC-CEDICT archive. Downloads only when --download is passed."""
import argparse
import gzip
import io
import re
import sys
import urllib.request
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from reader.db import connect, init

parser = argparse.ArgumentParser()
parser.add_argument("file", nargs="?")
parser.add_argument("--download", action="store_true")
args = parser.parse_args()
if args.download:
    request = urllib.request.Request("https://www.mdbg.net/chinese/export/cedict/cedict_1_0_ts_utf-8_mdbg.txt.gz", headers={"User-Agent": "PanelReader/0.1 personal dictionary setup"})
    with urllib.request.urlopen(request, timeout=90) as response:
        content = gzip.decompress(response.read()).decode("utf-8-sig")
elif args.file:
    raw = Path(args.file).read_bytes()
    content = (gzip.decompress(raw) if raw[:2] == b'\x1f\x8b' else raw).decode("utf-8-sig")
else:
    parser.error("provide a CC-CEDICT file or --download")
rows = []
for line in io.StringIO(content):
    match = re.match(r"^(\S+) (\S+) \[(.*?)\] /(.*)/\s*$", line)
    if match:
        traditional, simplified, pinyin, meaning = match.groups()
        rows.append((simplified, traditional, pinyin, meaning.replace("/", "; ")))
if len(rows) < 1000:
    raise SystemExit("Input does not look like a complete CC-CEDICT dictionary; existing data preserved.")
init()
with connect() as db:
    db.execute("DELETE FROM dictionary")
    db.executemany("INSERT INTO dictionary VALUES (?,?,?,?)", rows)
print(f"Imported {len(rows):,} real CC-CEDICT entries. CC BY-SA 4.0; see https://www.mdbg.net/chinese/dictionary?page=cedict")
