import csv
import hashlib
import hmac
import importlib.util
import io
import json
import math
import os
import secrets
import shutil
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional
from fastapi import FastAPI, Request, HTTPException, UploadFile, File
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from .db import DATA, connect, init
from .dictionary import lookup, candidates

STATIC = Path(__file__).parent / "static"
PASSWORD = os.environ.get("READER_PASSWORD", "")
SECURE_COOKIE = os.environ.get("READER_SECURE_COOKIE", "0") == "1"
SECRET_FILE = DATA / "session.key"
if not SECRET_FILE.exists():
    try:
        fd = os.open(SECRET_FILE, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, 'wb') as f:
            f.write(secrets.token_bytes(32))
    except FileExistsError:
        pass
SECRET = SECRET_FILE.read_bytes()
_login_failures = {}


@asynccontextmanager
async def lifespan(app):
    init()
    yield


app = FastAPI(title="Panel · Chinese manga reader", lifespan=lifespan, docs_url=None, redoc_url=None)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


def valid_session(value):
    try:
        expiry, signature = value.split(".")
        return int(expiry) > time.time() and hmac.compare_digest(signature, hmac.new(SECRET, expiry.encode(), hashlib.sha256).hexdigest())
    except (ValueError, AttributeError):
        return False


@app.middleware("http")
async def access(request, call_next):
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        origin = request.headers.get("origin")
        if origin and origin != str(request.base_url).rstrip("/"):
            return JSONResponse({"detail": "Cross-origin requests are not allowed."}, status_code=403)
    if request.url.path.startswith("/api/") and request.url.path != "/api/session":
        if PASSWORD and not valid_session(request.cookies.get("session")):
            return JSONResponse({"detail": "Please sign in."}, status_code=401)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["Content-Security-Policy"] = "default-src 'self'; img-src 'self' blob: data:; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'"
    if request.url.path.startswith('/api/'):
        response.headers['Cache-Control'] = 'no-store'
    return response


@app.get("/")
def home():
    return FileResponse(STATIC / "index.html")


@app.get("/api/session")
def session(request: Request):
    return {"authenticated": not PASSWORD or valid_session(request.cookies.get("session")), "password_required": bool(PASSWORD)}


class Login(BaseModel):
    password: str = Field(max_length=1000)


@app.post("/api/session")
def login(body: Login, request: Request):
    address = request.client.host
    now = time.time()
    failures = [t for t in _login_failures.get(address, []) if now-t < 300]
    if len(failures) >= 10:
        raise HTTPException(429, "Too many attempts. Try again in five minutes.")
    if PASSWORD and not hmac.compare_digest(body.password.encode(), PASSWORD.encode()):
        _login_failures[address] = failures + [now]
        raise HTTPException(401, "Incorrect password.")
    _login_failures.pop(address, None)
    expiry = str(int(now+7*86400))
    token = expiry + "." + hmac.new(SECRET, expiry.encode(), hashlib.sha256).hexdigest()
    response = JSONResponse({"authenticated": True})
    response.set_cookie("session", token, httponly=True, secure=SECURE_COOKIE, samesite="strict", max_age=7*86400)
    return response


@app.delete("/api/session")
def logout():
    response = JSONResponse({"ok": True})
    response.delete_cookie("session")
    return response


@app.get("/api/status")
def status():
    with connect() as db:
        count = db.execute("SELECT COUNT(*) FROM dictionary").fetchone()[0]
    return {"dictionary_entries": count, "ocr_installed": importlib.util.find_spec("paddleocr") is not None, "local_no_password": not bool(PASSWORD)}


def document(doc_id):
    with connect() as db:
        row = db.execute("SELECT * FROM documents WHERE id=?", (doc_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Document not found.")
    return dict(row)


@app.get("/api/documents")
def documents():
    with connect() as db:
        return [dict(r) for r in db.execute("SELECT * FROM documents ORDER BY created_at DESC")]


@app.post("/api/documents", status_code=201)
async def upload(file: UploadFile = File(...)):
    doc_id = secrets.token_hex(16)
    directory = DATA / 'documents' / doc_id
    directory.mkdir(parents=True)
    size = 0
    try:
        with (directory / 'original.pdf').open('wb') as output:
            while chunk := await file.read(1024*1024):
                if size == 0 and not chunk.startswith(b'%PDF-'):
                    raise HTTPException(400, "This file does not have a PDF header.")
                size += len(chunk)
                if size > 100*1024*1024:
                    raise HTTPException(413, "Maximum PDF size is 100 MB.")
                output.write(chunk)
        if size == 0:
            raise HTTPException(400, "The PDF is empty.")
        title = Path(file.filename or 'Untitled.pdf').stem[:160] or 'Untitled'
        with connect() as db:
            db.execute("INSERT INTO documents(id,title) VALUES (?,?)", (doc_id,title))
    except Exception:
        shutil.rmtree(directory, ignore_errors=True)
        raise
    finally:
        await file.close()
    return document(doc_id)


class DocumentUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=160)
    last_page: Optional[int] = Field(default=None, ge=1)
    direction: Optional[str] = None


@app.patch("/api/documents/{doc_id}")
def update_document(doc_id: str, body: DocumentUpdate):
    doc = document(doc_id)
    changes = body.model_dump(exclude_none=True)
    if 'direction' in changes and changes['direction'] not in ('rtl','ltr'):
        raise HTTPException(400, "Invalid reading direction.")
    if 'last_page' in changes and changes['last_page'] > max(doc['total_pages'],1):
        raise HTTPException(400, "Page is outside the document.")
    if 'title' in changes:
        changes['title'] = changes['title'].strip()
        if not changes['title']:
            raise HTTPException(400, "Please enter a title.")
    with connect() as db:
        for key,value in changes.items():
            db.execute(f"UPDATE documents SET {key}=?, updated_at=CURRENT_TIMESTAMP WHERE id=?", (value,doc_id))
    return document(doc_id)


@app.delete("/api/documents/{doc_id}")
def delete_document(doc_id: str):
    doc = document(doc_id)
    with connect() as db:
        db.execute("DELETE FROM documents WHERE id=?", (doc_id,))
    # A running worker cleans up after itself once it observes the deletion.
    if doc['status'] != 'processing':
        shutil.rmtree(DATA / 'documents' / doc_id, ignore_errors=True)
    return {"ok": True}


@app.post("/api/documents/{doc_id}/retry")
def retry(doc_id: str):
    doc = document(doc_id)
    if doc['status'] in ('queued','processing'):
        raise HTTPException(409, "This document is already processing.")
    with connect() as db:
        db.execute("DELETE FROM pages WHERE document_id=? AND (method='unavailable' OR warning IS NOT NULL)", (doc_id,))
        db.execute("UPDATE documents SET status='queued', error=NULL, processed_pages=(SELECT COUNT(*) FROM pages WHERE document_id=?) WHERE id=?", (doc_id,doc_id))
    return document(doc_id)


@app.get("/api/documents/{doc_id}/cover")
def cover(doc_id: str):
    document(doc_id)
    path = DATA / 'documents' / doc_id / 'cover.jpg'
    if not path.exists():
        raise HTTPException(404, "Cover is not ready.")
    return FileResponse(path)


@app.get("/api/documents/{doc_id}/pages/{number}")
def page_data(doc_id: str, number: int):
    document(doc_id)
    with connect() as db:
        row = db.execute("SELECT * FROM pages WHERE document_id=? AND number=?", (doc_id,number)).fetchone()
    if not row:
        raise HTTPException(404, "This page has not finished processing yet.")
    result = dict(row)
    result['regions'] = json.loads(result['regions'])
    with connect() as db:
        pending = db.execute("SELECT id FROM ocr_jobs WHERE document_id=? AND number=? AND status IN ('queued','processing') LIMIT 1",(doc_id,number)).fetchone()
    result['ocr_job'] = pending['id'] if pending else None
    return result


@app.get("/api/documents/{doc_id}/pages/{number}/image")
def page_image(doc_id: str, number: int):
    page_data(doc_id,number)
    return FileResponse(DATA / 'documents' / doc_id / f'page-{number}.jpg')


class OCRRequest(BaseModel):
    area: Optional[list[float]] = Field(default=None, min_length=4, max_length=4)


@app.post('/api/documents/{doc_id}/pages/{number}/ocr', status_code=202)
def queue_page_ocr(doc_id: str, number: int, body: OCRRequest):
    page_data(doc_id, number)
    if document(doc_id)['status'] in ('queued', 'processing'):
        raise HTTPException(409, 'Wait for document processing to finish first.')
    if body.area is not None:
        l,t,r,b = body.area
        if not all(math.isfinite(x) and 0 <= x <= 1 for x in body.area) or r-l < .005 or b-t < .005:
            raise HTTPException(400, 'Select a larger area within the page.')
    job_id = secrets.token_hex(16)
    with connect() as db:
        if db.execute("SELECT 1 FROM ocr_jobs WHERE document_id=? AND number=? AND status IN ('queued','processing')", (doc_id, number)).fetchone():
            raise HTTPException(409, 'This page already has an OCR request in progress.')
        if db.execute("SELECT COUNT(*) FROM ocr_jobs WHERE status IN ('queued','processing')").fetchone()[0] >= 5:
            raise HTTPException(429, 'The OCR queue is full. Try again after a job finishes.')
        db.execute('INSERT INTO ocr_jobs(id,document_id,number,area) VALUES (?,?,?,?)', (job_id,doc_id,number,json.dumps(body.area) if body.area else None))
    return {'id': job_id, 'status': 'queued'}


@app.get('/api/ocr-jobs/{job_id}')
def ocr_job_status(job_id: str):
    with connect() as db:
        row = db.execute('SELECT id,document_id,number,status,error FROM ocr_jobs WHERE id=?', (job_id,)).fetchone()
    if not row:
        raise HTTPException(404, 'OCR request not found.')
    return dict(row)


@app.get("/api/lookup")
def dictionary_lookup(text: str = '', index: Optional[int] = None):
    if len(text) > 500:
        raise HTTPException(400, "Select at most 500 characters.")
    if index is not None and not 0 <= index < len(text):
        raise HTTPException(400, "Invalid character position.")
    return candidates(text,index) if index is not None else lookup(text.strip())


class Vocabulary(BaseModel):
    chinese: str = Field(min_length=1, max_length=100)
    pinyin: str = Field(min_length=1, max_length=200)
    definition: str = Field(min_length=1, max_length=2000)
    sentence: str = Field(default='', max_length=3000)
    document_id: Optional[str] = None
    source_title: str = Field(default='', max_length=160)
    page: Optional[int] = Field(default=None, ge=1)


def clean_entry(body):
    data = body.model_dump()
    for key in ('chinese','pinyin','definition','sentence','source_title'):
        data[key] = data[key].strip()
    if not all(data[k] for k in ('chinese','pinyin','definition')):
        raise HTTPException(400, "Chinese, pinyin, and definition are required.")
    if data['document_id']:
        doc = document(data['document_id'])
        data['source_title'] = doc['title']
        if data['page'] and data['page'] > doc['total_pages']:
            raise HTTPException(400, "Invalid source page.")
    return data


@app.get("/api/vocabulary")
def vocabulary(q: str = ''):
    with connect() as db:
        return [dict(r) for r in db.execute("SELECT * FROM vocabulary WHERE instr(lower(chinese || ' ' || pinyin || ' ' || definition || ' ' || sentence || ' ' || source_title), lower(?)) > 0 ORDER BY id DESC", (q,))]


@app.post("/api/vocabulary", status_code=201)
def save_vocabulary(body: Vocabulary):
    data = clean_entry(body)
    with connect() as db:
        existing = db.execute("SELECT id FROM vocabulary WHERE chinese=? AND pinyin=?", (data['chinese'], data['pinyin'])).fetchone()
        if existing:
            return JSONResponse({"detail": "This word and reading are already saved.", "id": existing['id']}, status_code=409)
        import sqlite3
        try:
            cursor = db.execute("INSERT INTO vocabulary(chinese,pinyin,definition,sentence,document_id,source_title,page) VALUES (:chinese,:pinyin,:definition,:sentence,:document_id,:source_title,:page)",data)
        except sqlite3.IntegrityError:
            raise HTTPException(409, "This word and reading are already saved.")
        return {"id": cursor.lastrowid, **data}


@app.put("/api/vocabulary/{entry_id}")
def edit_vocabulary(entry_id: int, body: Vocabulary):
    import sqlite3
    data = clean_entry(body)
    with connect() as db:
        try:
            cursor = db.execute("UPDATE vocabulary SET chinese=:chinese,pinyin=:pinyin,definition=:definition,sentence=:sentence,document_id=:document_id,source_title=:source_title,page=:page WHERE id=:id", {**data,'id':entry_id})
        except sqlite3.IntegrityError:
            raise HTTPException(409, "This word and reading are already saved.")
        if not cursor.rowcount:
            raise HTTPException(404, "Vocabulary entry not found.")
    return {"id":entry_id,**data}


@app.delete("/api/vocabulary/{entry_id}")
def remove_vocabulary(entry_id: int):
    with connect() as db:
        db.execute("DELETE FROM vocabulary WHERE id=?",(entry_id,))
    return {"ok":True}


class Export(BaseModel):
    ids: Optional[list[int]] = Field(default=None, max_length=10000)


@app.post("/api/export")
def export_vocabulary(body: Export):
    with connect() as db:
        if body.ids is None:
            rows = db.execute("SELECT * FROM vocabulary ORDER BY id").fetchall()
        elif not body.ids:
            rows = []
        else:
            ids = set(body.ids)
            rows = [r for r in db.execute("SELECT * FROM vocabulary ORDER BY id") if r['id'] in ids]
    if not rows:
        raise HTTPException(400, "No vocabulary selected for export.")
    output = io.StringIO(newline='')
    output.write("#separator:Tab\n#html:false\n#columns:Chinese\tPinyin\tEnglish\tExample\tSource\n")
    writer = csv.writer(output, delimiter='\t', lineterminator='\n')
    for row in rows:
        source = row['source_title'] + (f" · p. {row['page']}" if row['page'] else '')
        fields = [row['chinese'],row['pinyin'],row['definition'],row['sentence'],source]
        writer.writerow([' '.join(field.replace('\t',' ').splitlines()) for field in fields])
    return Response(output.getvalue(), media_type='text/tab-separated-values; charset=utf-8', headers={'Content-Disposition':'attachment; filename="panel-vocabulary.tsv"'})
