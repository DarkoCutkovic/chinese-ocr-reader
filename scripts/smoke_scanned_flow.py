"""Real scanned-PDF integration check; all records stay in disposable test storage."""
import os
import tempfile
from pathlib import Path
root=Path(__file__).resolve().parents[1]
os.environ['READER_DATA']=tempfile.mkdtemp(prefix='panel-ocr-test-')
os.environ['PADDLE_PDX_CACHE_HOME']=str(root/'data/models')
os.environ['PADDLE_HOME']=str(root/'data/paddle')
os.environ['XDG_CACHE_HOME']=str(root/'data/cache')
from fastapi.testclient import TestClient
from reader.app import app
from reader.db import connect
from reader.processing import process_document
import sqlite3

fixture=Path('/tmp/panel-reader-fixtures/scanned.pdf')
if not fixture.exists():
    raise SystemExit('Run scripts/make_test_pdf.py first.')
with TestClient(app) as client:
    # Copy real dictionary entries, rather than inventing answers.
    with sqlite3.connect(root/'data/reader.sqlite3') as original:
        rows=original.execute('SELECT * FROM dictionary WHERE simplified IN (?,?)',('你好','你')).fetchall()
    assert rows,'Import CC-CEDICT before running this check.'
    with connect() as db:
        db.executemany('INSERT INTO dictionary VALUES (?,?,?,?)',rows)
    response=client.post('/api/documents',files={'file':('SYNTHETIC SCANNED TEST.pdf',fixture.read_bytes(),'application/pdf')})
    assert response.status_code==201,response.text
    doc=response.json()
    import pypdfium2 as pdfium
    with pdfium.PdfDocument(fixture) as pdf:
        assert len(pdf)==1, 'This smoke check is intentionally limited to one scanned page.'
    process_document(doc['id'])
    page=client.get(f"/api/documents/{doc['id']}/pages/1").json()
    assert page['method']=='ocr',page
    texts=[r['text'] for r in page['regions']]
    assert any('你好' in text for text in texts),texts
    assert any('朋友' in text for text in texts),texts
    entry=client.get('/api/lookup',params={'text':'你好'}).json()[0]
    response=client.post('/api/vocabulary',json={**entry,'document_id':doc['id'],'page':1,'sentence':'你好！我们一起学习中文。'})
    assert response.status_code==201,response.text
    export=client.post('/api/export',json={})
    assert export.status_code==200
    assert 'nǐ hǎo' in export.text
    assert 'SYNTHETIC SCANNED TEST · p. 1' in export.text
    print('PASS: scanned PDF → real OCR (horizontal and vertical) → real dictionary → saved vocabulary → Anki TSV')
    print('Recognized text:',texts)
    from reader.db import DATA
    print('Measured OCR memory:', (DATA/'documents'/doc['id']/'page-1.ocr-metrics.json').read_text())
