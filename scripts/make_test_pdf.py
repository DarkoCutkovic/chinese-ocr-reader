"""Generate labeled synthetic PDF fixtures for testing, not a sample manga library."""
from pathlib import Path
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from PIL import Image, ImageDraw, ImageFont

out = Path('/tmp/panel-reader-fixtures')
out.mkdir(exist_ok=True)
pdfmetrics.registerFont(UnicodeCIDFont('STSong-Light'))
c = canvas.Canvas(str(out / 'selectable.pdf'), pagesize=(600,800))
c.setFont('Helvetica',14)
c.drawString(40,760,'SYNTHETIC TEST DOCUMENT - NOT MANGA')
c.setFont('STSong-Light',26)
c.drawString(60,640,'你好！我们一起学习中文。')
c.drawString(60,560,'这是一个故事。')
c.showPage()
c.setFont('STSong-Light',26)
c.drawString(60,640,'朋友，你喜欢看漫画吗？')
c.save()
image=Image.new('RGB',(1000,1400),'white')
draw=ImageDraw.Draw(image)
font=ImageFont.truetype('/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf',54)
draw.text((80,200),'你好！我们一起学习中文。',font=font,fill='black')
draw.text((80,340),'这是一个故事。',font=font,fill='black')
for i,char in enumerate('朋友你好'):
    draw.text((800,550+i*75),char,font=font,fill='black')
image.save(out/'scanned.png')
image.save(out/'scanned.pdf','PDF',resolution=120)
print(out)
