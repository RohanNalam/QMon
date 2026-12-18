"""Typeset the editable study markdown, rejecting overflow. Render every page for QA."""
from pathlib import Path
import re
import html
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.colors import HexColor
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph
from PIL import Image
from pypdf import PdfReader
import pymupdf

OUT=Path('output/pdf')
TEMP=Path('tmp/pdfs')
FILE=OUT/'QMon-research.pdf'
for name,fn in [('Book','georgia'),('BookBold','georgiab'),('UI','segoeui'),('Em','segoeuib')]:
    pdfmetrics.registerFont(TTFont(name,'C:/Windows/Fonts/'+fn+'.ttf'))

ink='#112C41'
teal='#096F70'
muted='#4A6274'
rule='#C4D3D9'
W,H=612,792
L=53
RIGHT=W-L
CONTENT=RIGHT-L


def inline(text):
    return re.sub(r'\[([^\]]+)\]\((https?://[^\s]+?)\)(?=\s|$|[.,])',
                  r'<link href="\2" color="#006E70"><u>\1</u></link>',html.escape(text))


def generate():
    OUT.mkdir(parents=True,exist_ok=True)
    TEMP.mkdir(parents=True,exist_ok=True)
    pages=Path('QMon-paper.md').read_text(encoding='utf8').split('\n---\n')
    c=Canvas(str(FILE),pagesize=(W,H))
    c.setTitle('Do related Pokémon cards help forecast one another’s prices?')
    c.setAuthor('Rarity Labs')
    for index,page in enumerate(pages,1):
        c.setFillColor(HexColor(teal))
        c.setFont('Em',9.5)
        c.drawString(L,H-37,'RARITY LABS     /     QMON')
        c.setFillColor(HexColor(muted))
        c.setFont('UI',9.5)
        c.drawRightString(RIGHT,H-37,'Collectible markets     /     December 2026')
        c.setStrokeColor(HexColor(rule))
        c.line(L,H-48,RIGHT,H-48)
        c.line(L,45,RIGHT,45)
        c.setFont('UI',9)
        c.drawString(L,29,'Pokémon card price forecasting     /     Research manuscript')
        c.drawRightString(RIGHT,29,f'{index}   /   {len(pages)}')
        y=H-59
        for block in re.split(r'\n\s*\n',page.strip()):
            if block.startswith('|'):
                rows=[[cell.strip() for cell in line.strip('|').split('|')] for line in block.splitlines()]
                widths=[max(pdfmetrics.stringWidth(row[j],'Em' if i==0 else 'UI',9.6)
                            for i,row in enumerate(rows) if i!=1)+16 for j in range(len(rows[0]))]
                slack=CONTENT-sum(widths)
                if slack<0:
                    raise ValueError((block[:50],widths))
                widths[0]+=slack*.5
                for j in range(1,len(widths)):
                    widths[j]+=slack*.5/(len(widths)-1)
                for i,row in enumerate(rows):
                    if i==1:
                        continue
                    y-=19
                    c.setFillColor(HexColor(ink if i==0 else '#EFF5F6' if i%2==0 else '#FFFFFF'))
                    c.rect(L,y,CONTENT,19,fill=1,stroke=0)
                    c.setFillColor(HexColor('#FFFFFF' if not i else ink))
                    c.setFont('Em' if i==0 else 'UI',9.6)
                    x=L
                    for j,cell in enumerate(row):
                        if j==0:
                            c.drawString(x+7,y+5.5,cell)
                        else:
                            c.drawRightString(x+widths[j]-7,y+5.5,cell)
                        x+=widths[j]
                y-=10
                continue
            if block.startswith('!['):
                src=block.split('](')[1][:-1]
                with Image.open(src) as im:
                    height=CONTENT*im.height/im.width
                y-=height
                c.drawImage(src,L,y,width=CONTENT,height=height)
                y-=5
                continue
            font,size,lead,color,top,gap='Book',10.5,15.3,ink,0,9
            for tag,settings in [('# ',('BookBold',23.5,30,ink,6,14)),
                                  ('## ',('BookBold',17,22,ink,6,12)),
                                  ('### ',('Em',12.2,16,teal,3,5)),
                                  ('> ',('UI',9.4,13,muted,0,9)),
                                  ('- ',('UI',10.1,14,ink,0,6))]:
                if block.startswith(tag):
                    block=block[len(tag):]
                    font,size,lead,color,top,gap=settings
                    break
            para=Paragraph(inline(block.replace('\n',' ')),ParagraphStyle('text',fontName=font,
                   fontSize=size,leading=lead,textColor=HexColor(color),splitLongWords=True))
            _,height=para.wrap(CONTENT,H)
            y-=height+top
            para.drawOn(c,L,y)
            y-=gap
        print('Page',index,'remaining depth',round(y-45,1))
        if y<43:
            raise ValueError('Overflow page '+str(index))
        c.showPage()
    c.save()
    book=PdfReader(FILE)
    assert len(book.pages)==len(pages)
    assert 'Pokémon' in book.pages[0].extract_text()
    with pymupdf.open(str(FILE)) as pdf:
        contact=Image.new('RGB',(3*415,((len(pages)+2)//3)*538),'#d0d7df')
        for i,p in enumerate(pdf):
            pix=p.get_pixmap(matrix=pymupdf.Matrix(1.4,1.4))
            pix.save(str(TEMP/f'page-{i+1}.png'))
            with Image.open(TEMP/f'page-{i+1}.png') as im:
                im.thumbnail((408,528))
                contact.paste(im,((i%3)*415,(i//3)*538))
        contact.save(TEMP/'overview.png')
    print(FILE,FILE.stat().st_size)


if __name__=='__main__':
    generate()
