"""Map recognizer token positions to text without inventing equal-width boxes."""

def aligned_characters(text, tokens, token_boxes):
    boxes = [None] * len(text)
    cursor = 0
    for token, box in zip(tokens, token_boxes):
        start = text.find(token, cursor)
        if start < 0:
            continue
        # Chinese tokens are individual characters. Non-Chinese words may share
        # a model word box; the reader only creates character targets for Han.
        for index in range(start, start+len(token)):
            boxes[index] = box
        cursor = start+len(token)
    return boxes


def bounds(polygon):
    xs, ys = zip(*polygon)
    return min(xs), min(ys), max(xs), max(ys)


def replace_area(existing, replacement, area):
    """Keep old character runs outside a crop; replace only targets inside it."""
    left, top, right, bottom = area
    kept = []
    for region in existing:
        text, boxes = region['text'], region['boxes']
        run_text, run_boxes = [], []
        def flush():
            if run_text:
                kept.append({**region, 'text': ''.join(run_text), 'boxes': list(run_boxes)})
                run_text.clear()
                run_boxes.clear()
        for char, box in zip(text, boxes):
            inside = False
            if box:
                x0,y0,x1,y1 = bounds(box)
                inside = left <= (x0+x1)/2 <= right and top <= (y0+y1)/2 <= bottom
            if inside:
                flush()
            else:
                run_text.append(char)
                run_boxes.append(box)
        flush()
    return kept + replacement


def map_crop(regions, area):
    left, top, right, bottom = area
    def transform(poly):
        return [[left+x*(right-left), top+y*(bottom-top)] for x,y in poly]
    return [{**r, 'polygon': transform(r['polygon']), 'boxes': [transform(b) if b else None for b in r['boxes']]} for r in regions]
