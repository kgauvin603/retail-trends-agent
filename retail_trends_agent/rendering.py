"""Recipient-safe HTML/PDF rendering from the strict generated-output DTO only."""
from html import escape
from pathlib import Path
import re
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import SimpleDocTemplate, Paragraph, Table, TableStyle, KeepTogether
from .tools import validate_email_output

NAVY='#17324D'; TEAL='#008C95'; INK='#243746'; MUTED='#5F6B75'
_URL=re.compile(r'(?<!["\'>])(https?://[^\s<>()]+)')
_MD_LINK=re.compile(r'\[([^\]]+)\]\((https?://[^\s<>()]+)\)')
_BOLD=re.compile(r'\*\*(.+?)\*\*'); _ITALIC=re.compile(r'(?<!\*)\*([^*]+)\*(?!\*)')
def _lines(markdown): return [x.rstrip() for x in markdown.splitlines()]
def _url(url): return url if re.fullmatch(r'https?://[^\s<>"\']+',url) else None
def _inline(text,pdf=False):
 value=escape(text); value=_BOLD.sub(lambda m:'<b>'+m.group(1)+'</b>',value); value=_ITALIC.sub(lambda m:'<i>'+m.group(1)+'</i>',value)
 def link(m):
  url=_url(m.group(1)); label=escape(url) if url else m.group(1)
  return (f'<link href="{url}" color="{TEAL}">{label}</link>' if pdf else f'<a href="{url}" style="color:{TEAL};text-decoration:underline">{label}</a>') if url else label
 value=_MD_LINK.sub(lambda m:(f'<link href="{m.group(2)}" color="{TEAL}">{m.group(1)}</link>' if pdf else f'<a href="{m.group(2)}" style="color:{TEAL};text-decoration:underline">{m.group(1)}</a>') if _url(m.group(2)) else m.group(1),value)
 return _URL.sub(link,value)
def _is_table(lines,i): return i+1<len(lines) and '|' in lines[i] and re.fullmatch(r'\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)+\|?\s*',lines[i+1]) is not None
def _table_rows(lines,i):
 rows=[[x.strip() for x in lines[i].strip().strip('|').split('|')]]; i+=2
 while i<len(lines) and '|' in lines[i] and lines[i].strip(): rows.append([x.strip() for x in lines[i].strip().strip('|').split('|')]); i+=1
 return rows,i
def _blocks(markdown):
 """Small safe Markdown subset, with exact source block ordering."""
 lines=_lines(markdown); i=0; out=[]
 while i<len(lines):
  line=lines[i]
  if not line: i+=1; continue
  if _is_table(lines,i): rows,i=_table_rows(lines,i); out.append(('table',rows)); continue
  if line.startswith('### '): out.append(('h3',line[4:])); i+=1; continue
  if line.startswith('## '): out.append(('h2',line[3:])); i+=1; continue
  if line.startswith('# '): out.append(('h1',line[2:])); i+=1; continue
  if line.startswith('- '):
   items=[]
   while i<len(lines) and lines[i].startswith('- '): items.append(lines[i][2:]); i+=1
   out.append(('list',items)); continue
  para=[line]; i+=1
  while i<len(lines) and lines[i] and not lines[i].startswith(('# ','## ','### ','- ')) and not _is_table(lines,i): para.append(lines[i]); i+=1
  out.append(('p',' '.join(para)))
 return out
def plain_text(dto):
 validate_email_output(dto); v=dto['validation']; label='APPROVED' if v['approved'] else 'PRELIMINARY — NOT APPROVED'
 return label+'\n\n'+dto['report_markdown']+'\n\nValidation\n'+'\n'.join(f"{k.title()}: {v[k]['status'].upper()} — {'; '.join(v[k]['reasons']) or 'No issues recorded.'}" for k in ('accuracy','completeness','quality'))+'\n'
def _html_report(markdown):
 out=[]
 for kind,value in _blocks(markdown):
  if kind=='h1': out.append(f'<h1 style="color:{NAVY};font-size:24px;line-height:1.2;margin:8px 0 14px">{_inline(value)}</h1>')
  elif kind=='h2': out.append(f'<h2 style="color:{NAVY};font-size:18px;line-height:1.3;margin:25px 0 8px">{_inline(value)}</h2>')
  elif kind=='h3': out.append(f'<h3 style="color:{TEAL};font-size:15px;line-height:1.3;margin:17px 0 6px">{_inline(value)}</h3>')
  elif kind=='p': out.append(f'<p style="margin:0 0 10px">{_inline(value)}</p>')
  elif kind=='list': out.append('<ul style="margin:0 0 12px;padding-left:20px">'+''.join(f'<li style="margin:0 0 5px">{_inline(x)}</li>' for x in value)+'</ul>')
  elif kind=='table':
   out.append('<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse;margin:8px 0 14px;font-size:13px"><tr>'+''.join(f'<th align="left" style="background:{NAVY};color:#fff;padding:8px;border:1px solid #d9e3e7">{_inline(x)}</th>' for x in value[0])+'</tr>'+''.join('<tr>'+''.join(f'<td style="vertical-align:top;padding:8px;border:1px solid #d9e3e7">{_inline(x)}</td>' for x in row)+'</tr>' for row in value[1:])+'</table>')
 return ''.join(out)
def email_html(dto,live_test=False):
 validate_email_output(dto); v=dto['validation']; label='APPROVED' if v['approved'] else 'PRELIMINARY RESEARCH — NOT APPROVED'
 verdict=''.join(f'<tr><td style="padding:8px 12px;border-top:1px solid #d9e3e7;color:{MUTED};width:34%">{name.title()}</td><td style="padding:8px 12px;border-top:1px solid #d9e3e7"><strong>{v[name]["status"].upper()}</strong><br>{escape("; ".join(v[name]["reasons"]) or "No issues recorded.")}</td></tr>' for name in ('accuracy','completeness','quality'))
 banner=f'<div style="background:{"#FCEFEF" if not v["approved"] else "#EAF7F4"};color:{NAVY};padding:12px 18px;font-weight:700;font-size:13px;letter-spacing:.4px">{escape(label)}</div>'
 return f'''<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"></head><body style="margin:0;background:#f4f7f8;color:{INK};font-family:Arial,Helvetica,sans-serif"><table role="presentation" width="100%" cellspacing="0" cellpadding="0"><tr><td align="center" style="padding:28px 12px"><table role="presentation" width="640" cellspacing="0" cellpadding="0" style="width:100%;max-width:640px;background:#fff;border:1px solid #dce6e9"><tr><td style="background:{NAVY};padding:24px 28px;color:#fff"><div style="font-size:12px;letter-spacing:1.4px;color:#9FE1DF">RETAIL TRENDS</div><div style="font-size:25px;font-weight:700;margin-top:5px">Weekly briefing</div></td></tr><tr><td>{banner}</td></tr><tr><td style="padding:12px 28px 4px;font-size:15px;line-height:1.55">{_html_report(dto['report_markdown'])}<h2 style="color:{NAVY};font-size:18px;margin-top:28px">Validation verdict</h2><table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="border:1px solid #d9e3e7;border-collapse:collapse;font-size:14px">{verdict}</table><p style="color:{MUTED};font-size:12px;margin-top:24px">Search interest, sales-rank movement, and category context are not interchangeable sales evidence.</p></td></tr><tr><td style="padding:18px 28px;background:#f7fafb;color:{MUTED};font-size:11px">Retail Trends briefing</td></tr></table></td></tr></table></body></html>'''
def _font():
 regular='/usr/share/fonts/dejavu-sans-fonts/DejaVuSans.ttf'; bold='/usr/share/fonts/dejavu-sans-fonts/DejaVuSans-Bold.ttf'
 if Path(regular).exists() and Path(bold).exists(): pdfmetrics.registerFont(TTFont('BriefingSans',regular)); pdfmetrics.registerFont(TTFont('BriefingSansBold',bold)); return 'BriefingSans','BriefingSansBold'
 return 'Helvetica','Helvetica-Bold'
def _footer(canvas,doc):
 canvas.saveState(); canvas.setStrokeColor(colors.HexColor(TEAL)); canvas.line(doc.leftMargin,.55*inch,letter[0]-doc.rightMargin,.55*inch); canvas.setFillColor(colors.HexColor(MUTED)); canvas.setFont('BriefingSans' if 'BriefingSans' in pdfmetrics.getRegisteredFontNames() else 'Helvetica',8); canvas.drawString(doc.leftMargin,.38*inch,'Retail Trends briefing'); canvas.drawRightString(letter[0]-doc.rightMargin,.38*inch,f'Page {doc.page}'); canvas.restoreState()
def render_pdf(dto,path):
 validate_email_output(dto); path=Path(path); path.parent.mkdir(parents=True,exist_ok=True); regular,bold=_font(); styles=getSampleStyleSheet()
 styles.add(ParagraphStyle('TitleNavy',parent=styles['Title'],fontName=bold,fontSize=22,leading=27,textColor=colors.HexColor(NAVY),spaceAfter=8,keepWithNext=True)); styles.add(ParagraphStyle('H2Navy',parent=styles['Heading2'],fontName=bold,fontSize=14,leading=18,textColor=colors.HexColor(NAVY),spaceBefore=15,spaceAfter=6,keepWithNext=True)); styles.add(ParagraphStyle('H3Teal',parent=styles['Heading3'],fontName=bold,fontSize=11,leading=14,textColor=colors.HexColor(TEAL),spaceBefore=10,spaceAfter=4,keepWithNext=True)); styles.add(ParagraphStyle('BodyClean',parent=styles['BodyText'],fontName=regular,fontSize=9.4,leading=14,textColor=colors.HexColor(INK),spaceAfter=5)); styles.add(ParagraphStyle('Small',parent=styles['BodyText'],fontName=regular,fontSize=8.5,leading=12,textColor=colors.HexColor(MUTED),spaceAfter=4)); styles.add(ParagraphStyle('HeaderWhite',parent=styles['BodyText'],fontName=bold,fontSize=9.2,leading=12,textColor=colors.white))
 story=[Paragraph('RETAIL TRENDS',styles['Small']),Paragraph('Weekly briefing',styles['TitleNavy']),Paragraph('APPROVED' if dto['validation']['approved'] else 'PRELIMINARY RESEARCH — NOT APPROVED',styles['H2Navy'])]
 blocks=_blocks(dto['report_markdown'])
 for block_index,(kind,value) in enumerate(blocks):
  if kind=='h1': continue
  if kind=='h2': story.append(Paragraph(_inline(value,True),styles['H2Navy']))
  elif kind=='h3': story.append(Paragraph(_inline(value,True),styles['H3Teal']))
  elif kind=='p':
   paragraph=Paragraph(_inline(value,True),styles['BodyClean'])
   paragraph.keepWithNext=block_index+1<len(blocks) and blocks[block_index+1][0]=='table'
   story.append(paragraph)
  elif kind=='list': story.extend(Paragraph('• '+_inline(x,True),styles['BodyClean']) for x in value)
  elif kind=='table':
   rows=[[Paragraph(_inline(x,True),styles['HeaderWhite'] if n==0 else styles['BodyClean']) for x in row] for n,row in enumerate(value)]; count=max(1,len(value[0]))
   header=value[0]
   fractions=([.10,.90] if header==['Rank','Product'] else [.07,.60,.33] if header[0]=='#' else [.60,.20,.20] if header[0]=='Product' and count==3 else [.42,.14,.20,.12,.12] if count==5 else [.28,.72] if header[0]=='Source' else [1/count]*count)
   table=Table(rows,colWidths=[7.2*inch*f for f in fractions],repeatRows=1,hAlign='LEFT'); table.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor(NAVY)),('BACKGROUND',(0,1),(-1,-1),colors.HexColor('#F7FAFB')),('GRID',(0,0),(-1,-1),.35,colors.HexColor('#D9E3E7')),('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(0,0),(-1,-1),7),('RIGHTPADDING',(0,0),(-1,-1),7),('TOPPADDING',(0,0),(-1,-1),6),('BOTTOMPADDING',(0,0),(-1,-1),6)])); story.append(table)
 v=dto['validation']; story.append(Paragraph('Validation verdict',styles['H2Navy'])); rows=[[Paragraph('Dimension',styles['HeaderWhite']),Paragraph('Result and reasons',styles['HeaderWhite'])]]
 for name in ('accuracy','completeness','quality'): rows.append([Paragraph(name.title(),styles['BodyClean']),Paragraph('<b>'+escape(v[name]['status'].upper())+'</b><br/>'+escape('; '.join(v[name]['reasons']) or 'No issues recorded.'),styles['BodyClean'])])
 table=Table(rows,colWidths=[1.35*inch,5.25*inch],repeatRows=1); table.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor(NAVY)),('BACKGROUND',(0,1),(-1,-1),colors.HexColor('#F7FAFB')),('GRID',(0,0),(-1,-1),.35,colors.HexColor('#D9E3E7')),('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(0,0),(-1,-1),8),('RIGHTPADDING',(0,0),(-1,-1),8),('TOPPADDING',(0,0),(-1,-1),7),('BOTTOMPADDING',(0,0),(-1,-1),7)])); story.append(table)
 doc=SimpleDocTemplate(str(path),pagesize=letter,rightMargin=.65*inch,leftMargin=.65*inch,topMargin=.65*inch,bottomMargin=.75*inch,title='Retail Trends briefing'); doc.build(story,onFirstPage=_footer,onLaterPages=_footer); return path
