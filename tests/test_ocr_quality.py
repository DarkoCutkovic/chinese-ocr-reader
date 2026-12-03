import json
from pathlib import Path
from reader.alignment import aligned_characters, map_crop, replace_area
from reader.db import connect
from reader.app import app
from reader.processing import process_document, process_page_job
from fastapi.testclient import TestClient
from test_flow import chinese_pdf


def box(l,t,r,b):
    return [[l,t],[r,t],[r,b],[l,b]]


def test_model_boxes_preserve_variable_spacing_and_repeated_characters():
    tokens=['A',':','你','好','你']
    boxes=[box(0,0,.03,.1),box(.04,0,.05,.1),box(.12,0,.22,.1),box(.23,0,.33,.1),box(.4,0,.5,.1)]
    result=aligned_characters('A: 你好你',tokens,boxes)
    assert result[2] is None
    assert result[3]==boxes[2]
    assert result[5]==boxes[4]
    assert result[3][0][0]==.12 # no equal-width splitting of the A: prefix
    assert aligned_characters('你好',['你'],[boxes[0]])[1] is None # never invent a missing target


def test_crop_mapping_and_replacement_preserve_text_outside_selection():
    r={'text':'你好中文','boxes':[box(i/4,0,(i+1)/4,.2) for i in range(4)],'polygon':box(0,0,1,.2)}
    replacement={'text':'好','boxes':[box(0,0,1,1)],'polygon':box(0,0,1,1),'alignment':'model'}
    area=[.25,0,.5,.2]
    mapped=map_crop([replacement],area)
    assert mapped[0]['boxes'][0]==box(.25,0,.5,.2)
    result=replace_area([r],mapped,area)
    assert [r['text'] for r in result]==['你','中文','好']


def test_page_reread_queue_validation_success_and_failure(monkeypatch):
    with TestClient(app) as client:
        doc=client.post('/api/documents',files={'file':('quality.pdf',chinese_pdf())}).json()
        process_document(doc['id'])
        url=f"/api/documents/{doc['id']}/pages/1"
        assert client.post(url+'/ocr',json={'area':[.5,.1,.4,.8]}).status_code==400
        assert client.post(url+'/ocr',json={'area':[-.1,0,1,1]}).status_code==400
        assert client.post(url+'/ocr',json={'area':[0,0]}).status_code==422
        assert client.post(url+'/ocr',json={'area':['NaN',0,1,1]}).status_code==400
        response=client.post(url+'/ocr',json={'area':None})
        assert response.status_code==202
        job_id=response.json()['id']
        assert client.post(url+'/ocr',json={}).status_code==409
        before=client.get(url).json()
        with connect() as db:
            job=dict(db.execute('SELECT * FROM ocr_jobs WHERE id=?',(job_id,)).fetchone())
        def fail(*args):
            raise RuntimeError('Test-only recognition failure')
        monkeypatch.setattr('reader.processing.recognize',fail)
        process_page_job(job)
        assert client.get('/api/ocr-jobs/'+job_id).json()['status']=='error'
        assert client.get(url).json()['regions']==before['regions']
        def recognize_fixture(path,*args):
            # Isolated fixture verifies persistence/coordinate mapping, not OCR quality.
            Path(path).with_suffix('.ocr-metrics.json').write_text('{}')
            return [{'text':'你好','boxes':[box(0,0,.5,.2),box(.5,0,1,.2)],'polygon':box(0,0,1,.2),'alignment':'model'}]
        monkeypatch.setattr('reader.processing.recognize',recognize_fixture)
        for area in (None,[.1,.1,.8,.8]):
            new=client.post(url+'/ocr',json={'area':area}).json()['id']
            with connect() as db:
                job=dict(db.execute('SELECT * FROM ocr_jobs WHERE id=?',(new,)).fetchone())
            process_page_job(job)
            assert client.get('/api/ocr-jobs/'+new).json()['status']=='done'
            page=client.get(url).json()
            assert page['method']=='ocr'
            assert any(r.get('alignment')=='model' for r in page['regions'])
        client.delete('/api/documents/'+doc['id'])
        assert client.get('/api/ocr-jobs/'+job_id).status_code==404


def test_common_dictionary_reading_precedes_surname():
    from reader.dictionary import lookup
    with connect() as db:
        db.execute("DELETE FROM dictionary WHERE simplified='三'")
        db.executemany('INSERT INTO dictionary VALUES (?,?,?,?)',[('三','三','San1','surname San'),('三','三','san1','three; 3')])
    assert lookup('三')[0]['definition']=='three; 3'
