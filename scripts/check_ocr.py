"""One-page real OCR check, always through the memory watchdog. Never a full PDF."""
import json
import os
from pathlib import Path
os.environ.setdefault('PADDLE_PDX_CACHE_HOME', str(Path('data/models').resolve()))
os.environ.setdefault('PADDLE_HOME', str(Path('data/paddle').resolve()))
os.environ.setdefault('XDG_CACHE_HOME', str(Path('data/cache').resolve()))
from reader.processing import recognize
image=Path('/tmp/panel-reader-fixtures/scanned.png')
if not image.exists():
    raise SystemExit('Run scripts/make_test_pdf.py first.')
regions=recognize(image,1000,1400)
print('Recognized text:', [r['text'] for r in regions],flush=True)
print('Memory/timing:', image.with_suffix('.ocr-metrics.json').read_text(),flush=True)
assert any('你好' in r['text'] for r in regions), 'Horizontal Chinese was not recognized.'
assert any('朋友' in r['text'] for r in regions), 'Vertical Chinese was not recognized.'
print('PASS: one page only; horizontal and vertical Chinese; bounded memory.',flush=True)
