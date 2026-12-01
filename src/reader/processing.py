"""Actual PDF rendering and OCR. No synthetic recognition results."""
import json
import gc
import logging
import math
import os
import shutil
import time
import sys
import tempfile
from pathlib import Path
import pypdfium2 as pdfium
from .db import DATA, connect, init
from .dictionary import HAN
from .resources import exclusive_lock, run_limited

log = logging.getLogger(__name__)
def recognize(path, width, height):
    """One bounded child per page. No Paddle engine survives in this process."""
    model_cache = Path(os.environ.get("PADDLE_PDX_CACHE_HOME", str(DATA / "models"))).resolve()
    env = os.environ.copy()
    env.update(PADDLE_PDX_CACHE_HOME=str(model_cache), PADDLE_HOME=str(DATA / "paddle"), XDG_CACHE_HOME=str(DATA / "cache"))
    for key in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS', 'NUMEXPR_NUM_THREADS'):
        env[key] = '1'
    memory_mb = max(256, min(2048, int(os.environ.get('READER_OCR_MEMORY_MB', '1536'))))
    timeout = max(10, min(600, int(os.environ.get('READER_OCR_TIMEOUT', '180'))))
    with exclusive_lock(model_cache / 'ocr.lock'), tempfile.TemporaryDirectory(prefix='panel-ocr-') as temporary:
        output = Path(temporary) / 'regions.json'
        metrics = run_limited([sys.executable, '-m', 'reader.ocr_job', str(path), str(output)], env=env,
                              log_file=Path(temporary)/'ocr.log', memory_mb=memory_mb, timeout=timeout)
        raw = json.loads(output.read_text(encoding='utf-8'))
    metrics.update(detector='PP-OCRv5_mobile_det', recognizer='PP-OCRv5_mobile_rec', max_input_edge=960, batch_size=1)
    Path(path).with_suffix('.ocr-metrics.json').write_text(json.dumps(metrics), encoding='utf-8')
    log.info('OCR memory and timing: %s', metrics)
    regions = []
    for result in raw:
        text, points = result['text'], result['polygon']
        if not HAN.search(text):
            continue
        xs, ys = zip(*points)
        vertical = (max(ys)-min(ys))*height > (max(xs)-min(xs))*width*1.25
        boxes = []
        n = len(text)
        for i in range(n):
            a, b = i/n, (i+1)/n
            p = points
            if vertical:
                box = [lerp(p[0],p[3],a), lerp(p[1],p[2],a), lerp(p[1],p[2],b), lerp(p[0],p[3],b)]
            else:
                box = [lerp(p[0],p[1],a), lerp(p[0],p[1],b), lerp(p[3],p[2],b), lerp(p[3],p[2],a)]
            boxes.append(box)
        regions.append(dict(text=text, boxes=boxes, polygon=points, confidence=result['confidence'], approximate=True))
    return regions


def lerp(a, b, t):
    return [a[0]+(b[0]-a[0])*t, a[1]+(b[1]-a[1])*t]


def embedded_regions(page):
    tp = page.get_textpage()
    regions, chars, boxes = [], [], []
    width, height = page.get_size()
    crop_left, crop_bottom, crop_right, crop_top = page.get_bbox()
    try:
        for i in range(tp.count_chars()):
            char = tp.get_text_range(i, 1)
            if char in ('\r', '\n'):
                if chars:
                    regions.append(dict(text="".join(chars), boxes=boxes, approximate=False))
                    chars, boxes = [], []
                continue
            left, bottom, right, top = tp.get_charbox(i)
            if not char or right <= left or top <= bottom:
                continue
            # PDFium character boxes are unrotated PDF coordinates. Transform page rotation explicitly.
            rotation = page.get_rotation()
            raw_w, raw_h = crop_right-crop_left, crop_top-crop_bottom
            def transform(x, y):
                u, v = (x-crop_left) / raw_w, 1-(y-crop_bottom) / raw_h
                return {0: [u,v], 90: [1-v,u], 180: [1-u,1-v], 270: [v,1-u]}[rotation]
            polygon = [transform(left, top), transform(right, top), transform(right, bottom), transform(left, bottom)]
            for c in char:
                chars.append(c)
                boxes.append(polygon)
        if chars:
            regions.append(dict(text="".join(chars), boxes=boxes, approximate=False))
        return [r for r in regions if HAN.search(r["text"])]
    finally:
        tp.close()


def process_document(doc_id):
    directory = DATA / "documents" / doc_id
    pdf = None
    try:
        pdf = pdfium.PdfDocument(directory / "original.pdf")
        total = len(pdf)
        if not 0 < total <= 1000:
            raise ValueError("Please upload a PDF containing 1–1,000 pages.")
        with connect() as db:
            db.execute("UPDATE documents SET total_pages=?, error=NULL WHERE id=?", (total, doc_id))
        for number in range(1, total+1):
            with connect() as db:
                if not db.execute("SELECT 1 FROM documents WHERE id=?", (doc_id,)).fetchone():
                    return
                if db.execute("SELECT 1 FROM pages WHERE document_id=? AND number=?", (doc_id, number)).fetchone():
                    continue
            page = pdf[number-1]
            try:
                w, h = page.get_size()
                if not math.isfinite(w+h) or min(w,h) <= 0:
                    raise ValueError(f"Invalid dimensions on page {number}.")
                bitmap = page.render(scale=min(2.5, 2000/max(w,h)))
                try:
                    bitmap_image = bitmap.to_pil()
                    try:
                        image = bitmap_image.convert("RGB")
                    finally:
                        bitmap_image.close()
                finally:
                    bitmap.close()
                width, height = image.size
                try:
                    image.save(directory / f"page-{number}.jpg", quality=90)
                    if number == 1:
                        with image.copy() as cover:
                            cover.thumbnail((420,600))
                            cover.save(directory / "cover.jpg", quality=85)
                finally:
                    image.close()
                    del image
                    gc.collect()
                regions = embedded_regions(page)
                method, warning = "embedded", None
                if not regions:
                    method = "ocr"
                    try:
                        regions = recognize(directory / f"page-{number}.jpg", width, height)
                        if not regions:
                            warning = "OCR found no Chinese text on this page. You can still read it and add vocabulary manually."
                    except Exception as exc:
                        log.exception("OCR failed on page %s", number)
                        method = "unavailable"
                        warning = f"OCR failed: {type(exc).__name__}: {str(exc)[:240]}. Page is readable; lookup requires manual text."
                with connect() as db:
                    if not db.execute("SELECT 1 FROM documents WHERE id=?", (doc_id,)).fetchone():
                        return
                    db.execute("INSERT OR REPLACE INTO pages VALUES (?,?,?,?,?,?,?)", (doc_id, number, width, height, json.dumps(regions, ensure_ascii=False), method, warning))
                    db.execute("UPDATE documents SET processed_pages=(SELECT COUNT(*) FROM pages WHERE document_id=?), updated_at=CURRENT_TIMESTAMP WHERE id=?", (doc_id,doc_id))
            finally:
                page.close()
                gc.collect()
        with connect() as db:
            count = db.execute("SELECT COUNT(*) FROM pages WHERE document_id=? AND warning IS NOT NULL", (doc_id,)).fetchone()[0]
            db.execute("UPDATE documents SET status=?, error=?, updated_at=CURRENT_TIMESTAMP WHERE id=?", ("warning" if count else "ready", f"{count} page(s) need attention. Open the reader for details." if count else None, doc_id))
    except Exception as exc:
        log.exception("PDF processing failed")
        with connect() as db:
            db.execute("UPDATE documents SET status='error', error=? WHERE id=?", (f"{type(exc).__name__}: {str(exc)[:400]}", doc_id))
    finally:
        if pdf is not None:
            pdf.close()
        with connect() as db:
            exists = db.execute("SELECT 1 FROM documents WHERE id=?", (doc_id,)).fetchone()
        if not exists:
            shutil.rmtree(directory, ignore_errors=True)


def worker_loop():
    logging.basicConfig(level=logging.INFO)
    init()
    # Exactly one worker process. Resume interrupted jobs after a restart.
    with connect() as db:
        db.execute("UPDATE documents SET status='queued' WHERE status='processing'")
    while True:
        with connect() as db:
            row = db.execute("SELECT id FROM documents WHERE status='queued' ORDER BY created_at LIMIT 1").fetchone()
            if row:
                db.execute("UPDATE documents SET status='processing' WHERE id=?", (row['id'],))
        if row:
            process_document(row['id'])
        else:
            time.sleep(1)


def main():
    # File locking also prevents accidentally starting a second development worker.
    with exclusive_lock(DATA / 'worker.lock'):
        worker_loop()


if __name__ == '__main__':
    main()
