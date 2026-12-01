"""One image, one low-memory OCR process. Exit releases all native model memory."""
import json
import os
import sys
import tempfile
from pathlib import Path

# Set before importing NumPy, OpenCV, Paddle, or any of their dependencies.
for key in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS', 'NUMEXPR_NUM_THREADS'):
    os.environ[key] = '1'
os.environ['FLAGS_cpu_deterministic'] = 'true'


def main():
    from PIL import Image
    from paddleocr import PaddleOCR
    import cv2
    cv2.setNumThreads(1)
    source, destination = map(Path, sys.argv[1:3])
    # Never load the memory-heavy server models via language/version defaults.
    engine = PaddleOCR(
        text_detection_model_name='PP-OCRv5_mobile_det',
        text_recognition_model_name='PP-OCRv5_mobile_rec',
        device='cpu', cpu_threads=1, enable_mkldnn=False,
        use_doc_orientation_classify=False, use_doc_unwarping=False,
        use_textline_orientation=True, textline_orientation_batch_size=1,
        text_recognition_batch_size=1,
        text_det_limit_side_len=960, text_det_limit_type='max',
    )
    regions = []
    with tempfile.TemporaryDirectory(prefix='panel-ocr-page-') as temporary:
        small = Path(temporary)/'input.jpg'
        with Image.open(source) as original:
            image = original.convert('RGB')
        try:
            image.thumbnail((960, 960), Image.Resampling.LANCZOS)
            width, height = image.size
            image.save(small, quality=92)
        finally:
            image.close()
        for result in engine.predict(str(small)):
            for polygon, text, score in zip(result['rec_polys'], result['rec_texts'], result['rec_scores']):
                regions.append({'text': str(text), 'polygon': [[float(x)/width, float(y)/height] for x,y in polygon], 'confidence': float(score)})
    destination.write_text(json.dumps(regions, ensure_ascii=False), encoding='utf-8')


if __name__ == '__main__':
    main()
