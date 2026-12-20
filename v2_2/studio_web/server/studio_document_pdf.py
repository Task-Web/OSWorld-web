"""Read-only Contract PDF rendering from an already-authorized document DTO.

The adapter owns workspace/client capability checks and fetches the immutable
snapshot. This module never signs, edits, sends, resolves URLs or reads media.
Only Contract PDF parity is confirmed by the official public contract demo.
Questionnaire/Quote PDF entry points remain unverified and are not added here.
"""
from __future__ import annotations

import datetime as dt
from io import BytesIO
import json
from pathlib import Path
from collections.abc import Mapping
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, HRFlowable, KeepTogether


class DocumentPdfError(ValueError):
    status_code = 400


def _string(value):
    if value is None:
        return ''
    if isinstance(value, str):
        return value
    if isinstance(value, bool):
        return 'Yes' if value else 'No'
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, (tuple, list)):
        return ', '.join(_string(item) for item in value)
    if isinstance(value, Mapping):
        return json.dumps(dict(value), ensure_ascii=False, sort_keys=True)
    return str(value)


def _text(value):
    # ReportLab's paragraph parser must never interpret customer input as markup.
    text = _string(value).replace('\r\n', '\n').replace('\r', '\n')
    for dash in ['\u2010', '\u2011', '\u2012', '\u2013', '\u2014', '\u2212']:
        text = text.replace(dash, '-')
    return ''.join(c for c in text if c in '\n\t' or ord(c) >= 32)


def _markup(value):
    return escape(_text(value)).replace('\n', '<br/>')


def _font_names():
    paths = {'StudioContract': '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
             'StudioContractBold': '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'}
    if all(Path(path).is_file() for path in paths.values()):
        for name, path in paths.items():
            if name not in pdfmetrics.getRegisteredFontNames():
                pdfmetrics.registerFont(TTFont(name, path))
        return 'StudioContract', 'StudioContractBold'
    return 'Helvetica', 'Helvetica-Bold'


def _human_time(value):
    if not isinstance(value, str) or not value.strip():
        return ''
    try:
        parsed = dt.datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        return ''
    label = parsed.strftime('%d %b %Y, %H:%M')
    if parsed.tzinfo:
        offset = parsed.strftime('%z')
        label += ' UTC' if offset == '+0000' else ' UTC' + offset[:3] + ':' + offset[3:]
    return label


def _field_values(document):
    result = []
    definitions = document.get('fields') or []
    if isinstance(definitions, Mapping):
        definitions = [{'id': key, 'name': key.replace('_', ' '), 'value': value}
                       for key, value in definitions.items()]
    sources = [document.get(key) for key in ['completed_fields', 'client_fields', 'field_values']]
    for field in definitions:
        if not isinstance(field, Mapping):
            continue
        identifier = field.get('id')
        found = False
        value = None
        for source in sources:
            if isinstance(source, Mapping) and identifier in source:
                value, found = source[identifier], True
                break
        if not found and 'value' in field:
            value, found = field['value'], True
        result.append((field.get('name') or field.get('label') or identifier or 'Field',
                       _string(value) if found and value is not None else 'Not provided'))
    return result


def _signature_record(document, kind):
    value = document.get(kind + '_signature')
    if isinstance(value, str):
        name = value.strip()
        at = document.get('signed_at') if kind == 'client' else document.get('business_signed_at')
        business_name = ''
    elif isinstance(value, Mapping):
        if value.get('role') not in {None, kind}:
            return None
        name = _string(value.get('name') or value.get('signature')).strip()
        at = value.get('at') or value.get('signed_at')
        if kind == 'client':
            at = at or document.get('signed_at')
        business_name = value.get('business_name') or ''
    else:
        return None
    timestamp = _human_time(at)
    # A customer name, status label, or today's date is never used as a signature.
    if not name or not timestamp:
        return None
    return {'name': name, 'at': timestamp, 'business_name': business_name}


def render_document_pdf(document, customer=None, studio=None):
    """Return real PDF bytes without mutating the three provided mappings.

    Only ``kind='contract'`` is currently supported. ``customer`` accepts name,
    email, address; ``studio`` accepts business_name/name, contact_email/email,
    address. Extra keys (capabilities, internal notes, tokens) are never printed.
    Client fields are matched by fields[].id, with completed_fields precedence.
    Business signature and client signature are independent recorded events.
    """
    if not isinstance(document, Mapping):
        raise DocumentPdfError('A contract document is required')
    if document.get('kind', 'contract') != 'contract':
        raise DocumentPdfError('PDF rendering is currently supported for contracts only')
    if customer is not None and not isinstance(customer, Mapping):
        raise DocumentPdfError('Customer must be a mapping')
    if studio is not None and not isinstance(studio, Mapping):
        raise DocumentPdfError('Studio must be a mapping')
    customer, studio = customer or {}, studio or {}
    normal, bold = _font_names()
    styles = {
        'title': ParagraphStyle('Title', fontName=bold, fontSize=21, leading=28, spaceAfter=18),
        'heading': ParagraphStyle('Heading', fontName=bold, fontSize=12, leading=17, spaceBefore=15, spaceAfter=7, keepWithNext=True),
        'body': ParagraphStyle('Body', fontName=normal, fontSize=10, leading=15, spaceAfter=9, splitLongWords=True),
        'small': ParagraphStyle('Small', fontName=normal, fontSize=8.5, leading=12, textColor=colors.Color(.3,.3,.3), spaceAfter=4),
        'label': ParagraphStyle('Label', fontName=bold, fontSize=9, leading=13, spaceAfter=4, keepWithNext=True),
        'signature': ParagraphStyle('Signature', fontName=bold, fontSize=15, leading=20, spaceAfter=5),
    }
    story = []
    title = document.get('title') or 'Photography agreement'
    business = studio.get('business_name') or studio.get('name') or 'Photography Studio'
    client = customer.get('name') or document.get('client_name') or ''
    status = _text(document.get('status') or 'draft')
    issue = document.get('issued_at') or document.get('created_at') or document.get('sent_at')
    def paragraph(value, style='body'):
        return Paragraph(_markup(value) or ' ', styles[style])
    def section(text):
        story.append(paragraph(text, 'heading'))
    def blocks(value):
        # Each paragraph can independently split across pages without oversized tables.
        for part in _text(value).split('\n\n'):
            if part.strip(): story.append(paragraph(part))
    story.append(paragraph(title, 'title'))
    story.append(paragraph('Contract', 'small'))
    if client: story.append(paragraph('Prepared for ' + _text(client), 'label'))
    if document.get('number'): story.append(paragraph('Contract number: ' + _text(document['number']), 'small'))
    story.append(paragraph('Status: ' + status.replace('_', ' ').capitalize(), 'small'))
    if issue:
        date_label = _human_time(issue)
        if date_label: story.append(paragraph('Issued: ' + date_label, 'small'))
    story += [Spacer(1, 10), HRFlowable(width='100%', thickness=.6, color=colors.Color(.7,.7,.7)), Spacer(1, 12)]
    section('Parties')
    story.append(paragraph('From', 'label'))
    for text in [business, studio.get('contact_email') or studio.get('email'), studio.get('address')]:
        if text: story.append(paragraph(text, 'small'))
    story.append(Spacer(1, 8))
    story.append(paragraph('To', 'label'))
    for text in [client, customer.get('email') or document.get('client_email'), customer.get('address')]:
        if text: story.append(paragraph(text, 'small'))
    section('Agreement')
    body = document.get('body') if document.get('body') is not None else document.get('terms')
    if body: blocks(body)
    clauses = document.get('clauses') or []
    for index, clause in enumerate(clauses):
        if isinstance(clause, Mapping):
            if clause.get('title'): section(clause['title'])
            blocks(clause.get('body') or clause.get('text') or '')
        elif isinstance(clause, str):
            blocks(clause)
    if not body and not clauses:
        story.append(paragraph('No agreement text is recorded.'))
    fields = _field_values(document)
    if fields:
        section('Contract fields')
        for label, value in fields:
            story.append(paragraph(label, 'label'))
            blocks(value or 'Not provided')
    section('Signatures')
    is_historical = status in {'cancelled','canceled','void'}
    for kind, label in [('business','Business'), ('client','Client')]:
        signature = _signature_record(document, kind)
        items = [paragraph(('Historical ' if is_historical and signature else '') + label + ' signature', 'label')]
        if signature:
            items.append(paragraph(signature['name'], 'signature'))
            if signature['business_name']:
                items.append(paragraph(signature['business_name'], 'small'))
            items.append(paragraph('Recorded: ' + signature['at'], 'small'))
        elif document.get('legacy') is True and status == 'signed' and document.get('signed_at'):
            items.append(paragraph('Signed agreement on file', 'small'))
            items.append(paragraph('Recorded: ' + _text(document['signed_at']), 'small'))
        else:
            items.append(paragraph('No signature recorded.' if is_historical else 'Awaiting signature.', 'small'))
        items += [Spacer(1, 10), HRFlowable(width='65%', thickness=.5, color=colors.Color(.7,.7,.7), hAlign='LEFT'), Spacer(1, 14)]
        story.append(KeepTogether(items))
    stream = BytesIO()
    pdf = SimpleDocTemplate(stream, pagesize=letter, rightMargin=52, leftMargin=52,
                           topMargin=64, bottomMargin=51, title=_text(title), author=_text(business),
                           subject='Contract', pageCompression=1, allowSplitting=1)
    def page(canvas_obj, doc):
        canvas_obj.saveState()
        canvas_obj.setFillGray(.3)
        canvas_obj.setFont(normal, 8)
        short_business = _text(business)
        if len(short_business) > 80: short_business = short_business[:77] + '...'
        canvas_obj.drawString(52, letter[1]-36, short_business)
        canvas_obj.setStrokeGray(.8)
        canvas_obj.line(52, 37, letter[0]-52, 37)
        canvas_obj.setFont(normal, 7.5)
        canvas_obj.drawString(52, 23, 'Contract | ' + status.replace('_', ' ').capitalize())
        canvas_obj.drawRightString(letter[0]-52, 23, 'Page ' + str(doc.page))
        canvas_obj.restoreState()
    def invariant_canvas(*args, **kwargs):
        kwargs['invariant'] = 1
        return canvas.Canvas(*args, **kwargs)
    pdf.build(story, onFirstPage=page, onLaterPages=page, canvasmaker=invariant_canvas)
    return stream.getvalue()


render_contract_pdf = render_document_pdf
