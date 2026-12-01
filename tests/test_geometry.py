import io
import pypdfium2 as pdfium
import pytest
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reader.processing import embedded_regions


@pytest.mark.parametrize('rotation',[0,90,180,270])
@pytest.mark.parametrize('cropped',[False,True])
def test_text_boxes_match_rendered_glyphs(rotation,cropped):
    pdfmetrics.registerFont(UnicodeCIDFont('STSong-Light'))
    source=io.BytesIO()
    writer=canvas.Canvas(source,pagesize=(600,800))
    writer.setFont('STSong-Light',30)
    writer.drawString(150,550,'你好中文')
    writer.save()
    doc=pdfium.PdfDocument(source.getvalue())
    page=doc[0]
    try:
        if cropped:
            page.set_cropbox(50,80,550,750)
        page.set_rotation(rotation)
        image=page.render(scale=1).to_pil().convert('L')
        regions=embedded_regions(page)
        assert len(regions)==1
        assert regions[0]['text']=='你好中文'
        w,h=image.size
        for box in regions[0]['boxes']:
            xs,ys=zip(*box)
            pixels=image.crop((int(min(xs)*w),int(min(ys)*h),int(max(xs)*w)+1,int(max(ys)*h)+1))
            assert sum(pixels.histogram()[:128])>25, (rotation,cropped,box)
    finally:
        page.close()
        doc.close()
