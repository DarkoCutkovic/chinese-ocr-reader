import io
import os
import tempfile
from pathlib import Path
os.environ['READER_DATA'] = tempfile.mkdtemp(prefix='panel-test-')
from fastapi.testclient import TestClient
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reader.app import app
from reader.db import connect, init
from reader.processing import process_document


def chinese_pdf():
    pdfmetrics.registerFont(UnicodeCIDFont('STSong-Light'))
    output=io.BytesIO()
    pdf=canvas.Canvas(output,pagesize=(600,800))
    pdf.setFont('STSong-Light',25)
    pdf.drawString(60,650,'你好！我们学习中文。')
    pdf.showPage()
    pdf.setFont('STSong-Light',25)
    pdf.drawString(60,650,'朋友你好。')
    pdf.save()
    return output.getvalue()


def test_real_pdf_vocabulary_export_flow():
    with TestClient(app) as client:
        # Dictionary records are explicit isolated test fixtures, never application demo data.
        with connect() as db:
            db.execute('DELETE FROM dictionary')
            db.executemany('INSERT INTO dictionary VALUES (?,?,?,?)', [('你好','你好','ni3 hao3','hello'),('你','你','ni3','you')])
        response=client.post('/api/documents',files={'file':('fixture.pdf',chinese_pdf(),'application/pdf')})
        assert response.status_code==201
        doc=response.json()
        process_document(doc['id'])
        docs=client.get('/api/documents').json()
        doc=next(d for d in docs if d['id']==doc['id'])
        assert doc['status']=='ready',doc
        assert doc['processed_pages']==2
        page=client.get(f"/api/documents/{doc['id']}/pages/1").json()
        assert page['method']=='embedded'
        assert '你好' in ''.join(r['text'] for r in page['regions'])
        assert client.get(f"/api/documents/{doc['id']}/pages/1/image").headers['content-type']=='image/jpeg'
        assert all(0<=coord<=1 for r in page['regions'] for box in r['boxes'] for point in box for coord in point)
        candidates=client.get('/api/lookup',params={'text':'你好','index':0}).json()
        assert candidates[0]['chinese']=='你好'
        assert candidates[0]['pinyin']=='nǐ hǎo'
        entry={'chinese':'你好','pinyin':'nǐ hǎo','definition':'hello','sentence':'你好！','document_id':doc['id'],'page':1}
        saved=client.post('/api/vocabulary',json=entry)
        assert saved.status_code==201,saved.text
        word=saved.json()
        assert client.post('/api/vocabulary',json=entry).status_code==409
        assert client.get('/api/vocabulary',params={'q':'nǐ'}).json()
        assert client.patch(f"/api/documents/{doc['id']}",json={'last_page':2,'direction':'ltr','title':'My test story'}).status_code==200
        assert client.patch(f"/api/documents/{doc['id']}",json={'last_page':3}).status_code==400
        exported=client.post('/api/export',json={'ids':[word['id']]})
        assert exported.status_code==200
        assert '你好\tnǐ hǎo\thello\t你好！\tfixture · p. 1' in exported.text
        assert client.post('/api/export',json={'ids':[]}).status_code==400
        entry.update(definition='hello; hi',sentence='A sentence\twith a tab\nand a newline')
        assert client.put(f"/api/vocabulary/{word['id']}",json=entry).status_code==200
        export=client.post('/api/export',json={}).text
        assert 'A sentence with a tab and a newline' in export
        assert client.delete(f"/api/documents/{doc['id']}").status_code==200
        remaining=client.get('/api/vocabulary').json()
        assert remaining[0]['document_id'] is None
        assert remaining[0]['source_title']=='My test story'
        assert client.delete(f"/api/vocabulary/{word['id']}").status_code==200


def test_invalid_upload_and_private_boundaries():
    with TestClient(app) as client:
        assert client.post('/api/documents',files={'file':('fake.pdf',b'not a pdf')}).status_code==400
        response=client.post('/api/documents',files={'file':('broken.pdf',b'%PDF-invalid')})
        assert response.status_code==201
        doc=response.json()
        process_document(doc['id'])
        assert next(d for d in client.get('/api/documents').json() if d['id']==doc['id'])['status']=='error'
        assert client.get('/api/documents/missing/cover').status_code==404
        assert client.post('/api/export',json={},headers={'Origin':'https://other.example'}).status_code==403
        import reader.app as module
        original=module.PASSWORD
        module.PASSWORD='test-password'
        try:
            assert client.get('/api/documents').status_code==401
            assert client.post('/api/session',json={'password':'wrong'}).status_code==401
            assert client.post('/api/session',json={'password':'test-password'}).status_code==200
            assert client.get('/api/documents').status_code==200
            assert client.delete('/api/session').status_code==200
            assert client.get('/api/documents').status_code==401
        finally:
            module.PASSWORD=original
