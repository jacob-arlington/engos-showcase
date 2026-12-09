"""Local PDF rendering of saved data only; never fetch external resources."""
from io import BytesIO
from pathlib import Path
from threading import Lock
from xml.sax.saxutils import escape
import reportlab
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle

_font_lock = Lock()


def render_report_pdf(row):
    with _font_lock:
        if 'EngOSVera' not in pdfmetrics.getRegisteredFontNames():
            fonts = Path(reportlab.__file__).parent / 'fonts'
            pdfmetrics.registerFont(TTFont('EngOSVera', str(fonts / 'Vera.ttf')))
            pdfmetrics.registerFont(TTFont('EngOSVeraBold', str(fonts / 'VeraBd.ttf')))
            pdfmetrics.registerFontFamily('EngOSVera', normal='EngOSVera', bold='EngOSVeraBold', italic='EngOSVera', boldItalic='EngOSVeraBold')
    glyphs = pdfmetrics.getFont('EngOSVera').face.charToGlyph
    escaped_characters = set()

    def safe(value):
        value = str(value or '').replace('\u00b7', ' - ')
        result = []
        for char in value:
            if char in '\u2010\u2011\u2012\u2013\u2014\u2015':
                char = '-'
            if ord(char) not in glyphs and char not in '\n\t':
                escaped_characters.add(ord(char)); result.append(f'[U+{ord(char):04X}]')
            else:
                result.append(char)
        return escape(''.join(result)).replace('\n', '<br/>')

    body = ParagraphStyle('body', fontName='EngOSVera', fontSize=9, leading=13, textColor=colors.HexColor('#203047'), spaceAfter=7, splitLongWords=True)
    small = ParagraphStyle('small', parent=body, fontSize=8, leading=11, textColor=colors.HexColor('#536478'))
    heading = ParagraphStyle('heading', parent=body, fontName='EngOSVeraBold', fontSize=13, leading=17, spaceBefore=16, keepWithNext=True)
    title = ParagraphStyle('title', parent=heading, fontSize=22, leading=28, spaceBefore=0)
    data = row.snapshot
    output = BytesIO()
    document = SimpleDocTemplate(output, pagesize=A4, rightMargin=42, leftMargin=42, topMargin=42, bottomMargin=48,
        title=row.title, author='EngOS', subject='Private saved evidence snapshot')
    story = [Paragraph('ENGOS / EVIDENCE SUMMARY', small), Paragraph(safe(row.title), title),
        Paragraph(safe(data['scope_name']), heading),
        Paragraph(safe(f"Capture: {data['started_at']} to {data['captured_at']}"), small),
        Paragraph(safe(f"Prepared by: {data['created_by_name']}"), small),
        Paragraph(safe(f"Measured sections: {data['measured_sections']} of {data['total_sections']}. Unavailable sections are not treated as zero."), body),
        Paragraph(safe(data['measurement_limit']), body)]
    if data['note']:
        story.extend([Paragraph('Author note', heading), Paragraph(safe(data['note']), body)])
    for section in data['sections']:
        story.extend([Paragraph(safe(section['title']), heading),
            Paragraph('<b>' + safe(section['value']) + '</b> ' + safe(section['label']), body),
            Paragraph(safe(section['description']), body)])
        if section['reason']:
            story.append(Paragraph('Availability: ' + safe(section['reason']), body))
        if section['details']:
            rows = [[Paragraph(safe(item['label']), small), Paragraph(safe(item['value']), small)] for item in section['details']]
            table = Table(rows, colWidths=[140, A4[0]-84-140], hAlign='LEFT', splitInRow=1)
            table.setStyle(TableStyle([('VALIGN',(0,0),(-1,-1),'TOP'),('BACKGROUND',(0,0),(-1,-1),colors.HexColor('#F3F6F9')),
                ('LINEBELOW',(0,0),(-1,-1),0.3,colors.HexColor('#DCE3EC')),('LEFTPADDING',(0,0),(-1,-1),7),
                ('RIGHTPADDING',(0,0),(-1,-1),7),('TOPPADDING',(0,0),(-1,-1),5),('BOTTOMPADDING',(0,0),(-1,-1),5)]))
            story.extend([table, Spacer(1,7)])
        if section['additional_details']:
            story.append(Paragraph(safe(f"{section['additional_details']} additional source detail rows are not included in this bounded snapshot."), small))
        for key, value in section['provenance'].items():
            story.append(Paragraph(safe(key.replace('_',' ').title() + ': ' + str(value)), small))
    if escaped_characters:
        story.append(Paragraph('Some characters are shown as Unicode codes because the PDF font cannot display them. The saved report retains the original text.', body))
    story.extend([Paragraph('Snapshot integrity', heading), Paragraph(safe(row.fingerprint), small),
        Paragraph('Private report. Opening a saved link requires current workspace access. Exporting does not publish or email this document.', small)])

    def footer(canvas, doc):
        if doc.page > 100:
            raise ValueError('report_pdf_page_limit')
        canvas.saveState(); canvas.setFont('EngOSVera', 8); canvas.setFillColor(colors.HexColor('#536478'))
        canvas.drawString(42,26,f'EngOS report {row.id}')
        canvas.drawRightString(A4[0]-42,26,f'Page {doc.page}'); canvas.restoreState()
    document.build(story, onFirstPage=footer, onLaterPages=footer)
    return output.getvalue()
