"""One image, one low-memory OCR process. Exit releases all native model memory."""
import json
import os
import sys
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
    # Keep detection lightweight; the stronger recognizer sees one text crop at a time.
    engine = PaddleOCR(
        text_detection_model_name='PP-OCRv5_mobile_det',
        text_recognition_model_name='PP-OCRv5_server_rec',
        device='cpu', cpu_threads=1, enable_mkldnn=False,
        use_doc_orientation_classify=False, use_doc_unwarping=False,
        use_textline_orientation=True, textline_orientation_batch_size=1,
        text_recognition_batch_size=1,
        text_det_limit_side_len=960, text_det_limit_type='max',
    )
    regions = []
    # Detection is resized internally to 960px; recognition crops come from the
    # original image. Do not thumbnail the entire source before this pipeline.
    with Image.open(source) as image:
        width, height = image.size
    for result in engine.predict(str(source), return_word_box=True):
        for i, (polygon, text, score) in enumerate(zip(result['rec_polys'], result['rec_texts'], result['rec_scores'])):
            regions.append({
                'text': str(text),
                'polygon': [[float(x)/width, float(y)/height] for x,y in polygon],
                'confidence': float(score),
                'tokens': result['text_word'][i],
                'token_boxes': [[[float(x)/width, float(y)/height] for x,y in box] for box in result['text_word_region'][i]],
            })
    destination.write_text(json.dumps(regions, ensure_ascii=False), encoding='utf-8')


if __name__ == '__main__':
    main()
