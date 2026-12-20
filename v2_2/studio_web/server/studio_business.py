"""Atomic Studio Manager commands. No database, network, files or raw-media access.
The HTTP adapter owns SQL/audit, identity isolation and random client invitations.
Only client_review (never an owner action) can accept a client signature/answers.
References: help.pixieset.com articles 24724197072397, 4405174014861,
4405650503821, 48413710107277, 4412104459661, 4415980653325, 24756455905037.
"""
from __future__ import annotations
import copy
import datetime as dt
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import json
import math
import re
import uuid
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import studio_quotes
import studio_attachments
import studio_branding
import studio_notifications
import studio_resources


class StudioError(ValueError):
    def __init__(self, message, status_code=400, **details):
        super().__init__(message)
        self.message, self.status_code, self.details = message, status_code, details


SUPPORTED = frozenset({
    'client.create', 'client.update', 'client.archive', 'client.restore', 'client.delete', 'client.import',
    'project.create', 'project.update', 'project.archive', 'project.restore', 'project.delete',
    'project.note.save', 'project.note.delete', 'project.link',
    'project.stage.create', 'project.stage.update', 'project.stage.delete', 'project.stage.reorder',
    'invoice.create', 'invoice.update', 'invoice.send', 'invoice.record_payment',
    'invoice.void', 'invoice.delete', 'invoice.duplicate', 'invoice.receipt.send',
    'contract.create', 'contract.update', 'contract.sign_business', 'contract.send', 'contract.cancel', 'contract.delete', 'contract.duplicate',
    'questionnaire.create', 'questionnaire.update', 'questionnaire.send', 'questionnaire.cancel', 'questionnaire.delete', 'questionnaire.duplicate',
    'event.save', 'event.delete', 'event.cancel', 'event.check_conflicts',
    'session_type.save', 'session_type.delete', 'message.send', 'message.link', 'message.read',
    'studio.template.save', 'studio.template.delete', 'studio.settings.update', 'studio.branding.delete',
}) | studio_quotes.ACTIONS | studio_notifications.SUPPORTED
STAGES = ['Enquiry', 'Booked', 'Planning', 'Photographed', 'Editing', 'Proofing', 'Album revision', 'Production', 'Delivered']
DOC_KINDS = {'contract', 'questionnaire'}
QUESTION_TYPES = {'short_text', 'long_text', 'choice', 'checkbox', 'date', 'email', 'explanation'}
CURRENCIES = {'USD', 'GBP', 'EUR', 'CAD', 'AUD', 'NZD'}
INVOICE_TEMPLATE_FIELDS = {'currency', 'scope', 'items', 'due_date', 'notes', 'terms', 'tax_rate', 'discount', 'payment_schedule', 'payment_methods'}
METHODS = {'bank_transfer', 'card', 'cash', 'cheque', 'other', 'manual'}


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def new_id(prefix):
    return prefix + '-' + uuid.uuid4().hex[:16]


def text(value, label='Value', required=False, limit=200, multiline=False):
    value = '' if value is None else value
    if not isinstance(value, str): raise StudioError(label + ' must be text')
    value = value.strip()
    if required and not value: raise StudioError(label + ' is required')
    if len(value) > limit: raise StudioError(label + ' is too long')
    if re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f]' if multiline else r'[\x00-\x1f]', value):
        raise StudioError(label + ' contains control characters')
    return value


def email(value, required=True):
    value = text(value, 'Email', required, 254).casefold()
    if value or required:
        if not re.fullmatch(r'[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+', value): raise StudioError('Enter a valid email address')
    return value


def number(value, label, minimum=0, maximum=10000000, integer=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise StudioError(label + ' must be a finite number')
    if not minimum <= value <= maximum or integer and int(value) != value:
        raise StudioError(label + ' is outside the permitted range')
    return int(value) if integer else Decimal(str(value))


def money(value):
    return Decimal(str(value)).quantize(Decimal('.01'), rounding=ROUND_HALF_UP)


def date(value, label='Date', required=False):
    value = text(value, label, required, 10)
    if value:
        try:
            if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value): raise ValueError()
            dt.date.fromisoformat(value)
        except ValueError: raise StudioError(label + ' must use a valid YYYY-MM-DD date')
    return value


def timestamp(value, default_timezone=dt.timezone.utc):
    try: result = dt.datetime.fromisoformat(text(value, 'Time', True, 40).replace('Z', '+00:00'))
    except ValueError: raise StudioError('Enter a valid event date and time')
    zone=ZoneInfo(default_timezone) if isinstance(default_timezone,str) else default_timezone
    return result.replace(tzinfo=zone) if result.tzinfo is None else result


def keys(payload, allowed):
    if not isinstance(payload, dict) or set(payload) - ({'type'} | set(allowed)): raise StudioError('Unsupported fields')


def patch(payload, identifier, allowed):
    if 'changes' in payload:
        keys(payload, {identifier, 'changes'}); values = payload['changes']
    else:
        keys(payload, {identifier} | set(allowed)); values = {k: v for k, v in payload.items() if k not in {'type', identifier}}
    if not isinstance(values, dict) or not values or set(values) - set(allowed): raise StudioError('Unsupported or empty changes')
    return values


def find(state, collection, identifier, include_deleted=False):
    if not isinstance(identifier, str) or not identifier: raise StudioError('A record identifier is required')
    row = next((x for x in state.get(collection, []) if x.get('id') == identifier), None)
    if row is None or row.get('deleted') and not include_deleted: raise StudioError('Record not found', 404)
    return row


def legacy_id(project):
    return project.get('client_id') or 'CL-legacy-' + hashlib.sha256((project.get('client_email', '').strip().casefold() or project['id']).encode()).hexdigest()[:12]


def contacts_view(state):
    rows = copy.deepcopy(state.get('clients', []))
    for project in state.get('projects', []):
        address, cid = project.get('client_email', '').strip(), legacy_id(project)
        if any(c['id'] == cid or address and c.get('email', '').casefold() == address.casefold() for c in rows): continue
        rows.append({'id': cid, 'name': project.get('client_name') or project.get('name', ''), 'email': address,
                     'phone': project.get('client_phone', ''), 'address': project.get('address', ''), 'type': 'client'})
    for contact in rows:
        contact.setdefault('type', 'client')
        contact['project_ids'] = [p['id'] for p in state.get('projects', []) if p.get('client_id') == contact['id'] or
            p.get('client_email') and p['client_email'].casefold() == contact.get('email', '').casefold()]
    return rows


def contact(state, cid, include_deleted=False):
    row = next((c for c in state.get('clients', []) if c['id'] == cid), None)
    if row is None:
        item = next((c for c in contacts_view(state) if c['id'] == cid), None)
        if item is None: raise StudioError('Contact not found', 404)
        row = {k: v for k, v in item.items() if k != 'project_ids'}
        state.setdefault('clients', []).append(row)
    if row.get('deleted') and not include_deleted: raise StudioError('Contact not found', 404)
    return row


def primary_id(state, project):
    if project.get('client_id'): return project['client_id']
    address = project.get('client_email', '').casefold()
    return next((c['id'] for c in contacts_view(state) if address and c.get('email', '').casefold() == address), legacy_id(project))


def assigned(state, values, current=None):
    cid, pid = values.get('client_id', (current or {}).get('client_id')), values.get('project_id', (current or {}).get('project_id'))
    project = find(state, 'projects', pid) if pid else None
    if not cid and project: cid = primary_id(state, project)
    if not cid: raise StudioError('Choose a contact')
    return contact(state, cid), project


def settings_view(state):
    result = {'business_name': state.get('workspace', {}).get('name', 'Photography Studio'), 'contact_email': '',
              'phone': '', 'address': '', 'website': '', 'social_links': [], 'currency': 'USD', 'timezone': 'America/Chicago',
              'invoice_prefix': 'INV', 'project_stages': list(STAGES), 'project_types': ['Wedding', 'Portrait', 'Family', 'Other'],
              'invoice_header_fields': [], 'manual_payment_methods': [], 'notification_preferences': {'client_messages':True,'documents':True,'sessions':True,'payments':True}, 'background_color':'#ffffff','accent_color':'#279b8c','font_theme':'serif','cover_focal_x':.5,'cover_focal_y':.5}
    result.update(copy.deepcopy(state.get('studio_settings', {})))
    for project in state.get('projects', []):
        if project.get('stage') and project['stage'] not in result['project_stages']: result['project_stages'].append(project['stage'])
    return result


def documents_view(state):
    rows = copy.deepcopy(state.get('documents', []))
    for project in state.get('projects', []):
        for kind, prefix in [('contract', 'CON-legacy-'), ('questionnaire', 'QUE-legacy-')]:
            old = project.get(kind)
            identifier = prefix + project['id']
            if not isinstance(old, dict) or any(d['id'] == identifier for d in rows): continue
            status = 'submitted' if kind == 'questionnaire' and old.get('submitted_at') else old.get('status', 'draft')
            # Older project creation added empty placeholders; these are not documents.
            if status == 'draft' and not any(old.get(key) for key in ('title', 'number', 'body', 'terms', 'questions', 'fields', 'clauses', 'created_at', 'sent_at')):
                continue
            row = {**copy.deepcopy(old), 'id': identifier, 'kind': kind, 'project_id': project['id'],
                   'client_id': primary_id(state, project), 'title': old.get('title', 'Photography agreement' if kind == 'contract' else 'Client questionnaire'),
                   'status': status, 'legacy': True}
            if kind == 'contract': row.setdefault('body', old.get('terms', ''))
            else:
                row.setdefault('questions', [])
                row['legacy_fields'] = copy.deepcopy(old.get('fields', {}))
            rows.append(row)
    return rows


def document(state, identifier, kind=None, include_deleted=False):
    quote = next((d for d in state.get('quotes', []) if d['id'] == identifier), None)
    if quote is not None:
        if kind and kind != 'quote' or quote.get('deleted') and not include_deleted: raise StudioError('Document not found', 404)
        return quote
    row = next((d for d in state.get('documents', []) if d['id'] == identifier), None)
    if row is None:
        row = next((d for d in documents_view(state) if d['id'] == identifier), None)
        if row is None: raise StudioError('Document not found', 404)
        state.setdefault('documents', []).append(row)
    if kind and row['kind'] != kind or row.get('deleted') and not include_deleted: raise StudioError('Document not found', 404)
    return row


def sync_legacy(state, row):
    if not row.get('legacy') or not row.get('project_id'): return
    project = find(state, 'projects', row['project_id']); old = project.setdefault(row['kind'], {})
    for key in ['status', 'title', 'sent_at', 'signed_at', 'submitted_at', 'cancelled_at']:
        if key in row: old[key] = copy.deepcopy(row[key])
    if row['kind'] == 'contract': old['terms'] = row.get('body', '')
    if 'answers' in row: old['answers'] = copy.deepcopy(row['answers'])
    # Do not overwrite original legacy questionnaire fields or invent submission timestamps.


def events_view(state):
    """Project legacy public-booking type links without migrating saved events."""
    result = copy.deepcopy(state.get('events', []))
    requests = {}
    for request in state.get('booking_requests', []):
        requests.setdefault(request.get('event_id'), []).append(request)
    for event in result:
        linked = requests.get(event.get('id'), [])
        if 'session_type_id' not in event and len(linked) == 1 and linked[0].get('session_type_id'):
            event['session_type_id'] = linked[0]['session_type_id']
    return result


def workspace_view(state):
    projects, docs = copy.deepcopy(state.get('projects', [])), [d for d in documents_view(state) if not d.get('deleted')]
    quotes = copy.deepcopy([q for q in state.get('quotes', []) if not q.get('deleted')])
    docs += quotes
    for project in projects:
        project['primary_contact_id'] = primary_id(state, project)
        project.setdefault('client_id', project['primary_contact_id'])
        additional = {x['client_id'] for x in docs + state.get('invoices', []) + state.get('events', []) + state.get('messages', [])
                      if x.get('project_id') == project['id'] and x.get('client_id') and x['client_id'] != project['primary_contact_id'] and not x.get('deleted')}
        project['additional_contact_ids'] = sorted(additional)
    templates = copy.deepcopy([t for t in state.get('studio_templates', []) if not t.get('deleted')])
    for template in templates:
        if template.get('type') == 'invoice' and isinstance(template.get('content'), dict):
            template['content'] = {k:v for k,v in template['content'].items() if k in INVOICE_TEMPLATE_FIELDS}
    return {'clients': contacts_view(state), 'projects': projects, 'events': events_view(state), 'documents': docs, 'contact_forms':copy.deepcopy(state.get('contact_forms',[])), 'contact_form_submissions':copy.deepcopy(state.get('contact_form_submissions',[])),
            'contracts': [d for d in docs if d['kind'] == 'contract'], 'questionnaires': [d for d in docs if d['kind'] == 'questionnaire'], 'quotes': quotes,
            'studio_settings': settings_view(state), 'studio_templates': templates, 'templates': copy.deepcopy(templates),
            'studio_notifications':studio_notifications.notifications_view(state,documents=docs), 'studio_branding_assets':copy.deepcopy(state.get('studio_branding_assets',[])), 'studio_branding':studio_branding.settings(state), 'session_types': copy.deepcopy(state.get('session_types', [])), 'project_notes': copy.deepcopy(state.get('project_notes', []))}


def send(message, sender):
    if sender is None: raise StudioError('Email service is unavailable', 502)
    try: delivered = sender(copy.deepcopy(message))
    except StudioError: raise
    except Exception as exc: raise StudioError('Mail delivery is uncertain. Inspect MailHub before resending.', 502) from exc
    if not isinstance(delivered, dict) or delivered.get('error') or not isinstance(delivered.get('mail'), dict):
        raise StudioError('Mail service did not confirm delivery', 502)
    return delivered


def mail_values(payload, recipient, subject, body):
    return {'to': email(payload.get('to', recipient)), 'subject': text(payload.get('subject', subject), 'Subject', True, 200),
            'body': text(payload.get('body', body), 'Message', True, 20000, True)}


def website(value):
    value = text(value, 'Website', limit=1000)
    if value:
        parsed = urlsplit(value)
        if parsed.scheme not in {'http', 'https'} or not parsed.hostname or parsed.username or parsed.password or any(c.isspace() for c in value):
            raise StudioError('Use an HTTP or HTTPS website address')
    return value


def contact_values(values, current=None):
    if not isinstance(values, dict) or set(values) - {'name', 'email', 'phone', 'address', 'type', 'company', 'notes', 'website'}: raise StudioError('Unsupported contact field')
    v = {**(current or {}), **values}
    result = {'name': text(v.get('name'), 'Name', False, 160) or email(v.get('email')), 'email': email(v.get('email')), 'phone': text(v.get('phone'), 'Phone', limit=60),
              'address': text(v.get('address'), 'Address', limit=1000, multiline=True), 'company': text(v.get('company'), 'Company'),
              'notes': text(v.get('notes'), 'Notes', limit=10000, multiline=True), 'website': website(v.get('website')), 'type': v.get('type', 'client')}
    if result['type'] not in {'client', 'lead', 'other'}: raise StudioError('Choose client, lead or other')
    return result


def create_contact(state, values):
    values = contact_values(values)
    if any(c.get('email', '').casefold() == values['email'] for c in contacts_view(state)): raise StudioError('Contact with this email already exists', 409)
    row = {'id': new_id('CL'), **values, 'created_at': now()}; state.setdefault('clients', []).append(row)
    return row


def questions(values):
    if not isinstance(values, list) or len(values) > 100: raise StudioError('Use up to 100 questions')
    result = []
    for q in values:
        keys(q, {'id', 'type', 'label', 'required', 'options'})
        qtype, required = q.get('type', 'short_text'), q.get('required', False)
        if qtype not in QUESTION_TYPES or not isinstance(required, bool): raise StudioError('Choose a valid question type and required setting')
        item = {'id': text(q.get('id') or new_id('Q'), 'Question ID', True, 100), 'type': qtype,
                'label': text(q.get('label'), 'Question', True, 2000, True), 'required': required}
        if qtype in {'choice', 'checkbox'}:
            options = q.get('options', [])
            if not isinstance(options, list) or not 1 <= len(options) <= 50: raise StudioError('Add 1–50 choices')
            item['options'] = [text(x, 'Choice', True, 300) for x in options]
            if len(set(item['options'])) != len(item['options']): raise StudioError('Choices must be unique')
        result.append(item)
    if len({q['id'] for q in result}) != len(result): raise StudioError('Question IDs must be unique')
    return result


def document_values(kind, incoming, current=None):
    v = {**(current or {}), **incoming}
    result = {'title': text(v.get('title'), 'Title', True), 'expires_at': date(v.get('expires_at'), 'Expiry')}
    if kind == 'questionnaire':
        result.update(introduction=text(v.get('introduction'), 'Introduction', limit=10000, multiline=True), questions=questions(v.get('questions', [])))
        return result
    result['body'] = text(v.get('body'), 'Agreement', limit=100000, multiline=True)
    clauses = v.get('clauses', [])
    if not isinstance(clauses, list) or len(clauses) > 100: raise StudioError('Use up to 100 clauses')
    result['clauses'] = []
    for clause in clauses:
        keys(clause, {'title', 'body'}); result['clauses'].append({'title': text(clause.get('title'), 'Clause title'), 'body': text(clause.get('body'), 'Clause', True, 10000, True)})
    fields = v.get('fields', [])
    if not isinstance(fields, list) or len(fields) > 100: raise StudioError('Use up to 100 client fields')
    result['fields'] = []
    for field in fields:
        keys(field, {'id', 'name', 'value', 'required'}); required = field.get('required', True)
        if not isinstance(required, bool): raise StudioError('Required must be true or false')
        result['fields'].append({'id': text(field.get('id') or new_id('F'), 'Field ID', True, 100), 'name': text(field.get('name'), 'Field name', True),
                                 'value': text(field.get('value'), 'Field value', limit=4000, multiline=True), 'required': required})
    if len({f['id'] for f in result['fields']}) != len(result['fields']): raise StudioError('Field IDs must be unique')
    return result


def invoice_values(incoming, current=None):
    v = {**(current or {}), **incoming}; currency = text(v.get('currency', 'USD'), 'Currency', True, 3).upper()
    if currency not in CURRENCIES: raise StudioError('Unsupported currency')
    lines = v.get('items')
    if not isinstance(lines, list) or not 1 <= len(lines) <= 50: raise StudioError('Add 1–50 items')
    items, subtotal, taxable_subtotal = [], Decimal('0'), Decimal('0')
    for line in lines:
        keys(line, {'description', 'details', 'quantity', 'unit_price', 'amount', 'total', 'taxable'})
        qty = number(line.get('quantity', 1), 'Quantity', 1, 10000, True)
        price = money(number(line.get('unit_price', line.get('amount')), 'Unit price', 0, 1000000)); amount = money(qty * price)
        taxable = line.get('taxable', True)
        if not isinstance(taxable, bool): raise StudioError('Taxable must be true or false')
        if taxable: taxable_subtotal += amount
        items.append({'taxable': taxable, 'description': text(line.get('description'), 'Item', True, 500), 'details': text(line.get('details'), 'Details', limit=1000, multiline=True),
                      'quantity': qty, 'unit_price': float(price), 'amount': float(amount), 'total': float(amount)})
        subtotal += amount
    discount = v.get('discount') or {'type': 'amount', 'value': 0}; keys(discount, {'type', 'value'})
    if discount.get('type') not in {'amount', 'percent'}: raise StudioError('Choose amount or percent discount')
    discount_value = number(discount.get('value', 0), 'Discount', 0, 100 if discount['type'] == 'percent' else float(subtotal))
    discount_amount = money(subtotal * discount_value / 100) if discount['type'] == 'percent' else money(discount_value)
    tax_rate = number(v.get('tax_rate', 0), 'Tax rate', 0, 100); tax = money((taxable_subtotal * (subtotal - discount_amount) / subtotal if subtotal else Decimal('0')) * tax_rate / 100)
    total = money(subtotal - discount_amount + tax)
    if not 0 < total <= 10000000: raise StudioError('Invoice total must be positive and at most 10,000,000')
    methods = v.get('payment_methods', ['bank_transfer', 'card', 'cash'])
    if not isinstance(methods, list) or not methods or any(x not in METHODS for x in methods) or len(set(methods)) != len(methods): raise StudioError('Choose distinct valid payment methods')
    schedule = v.get('payment_schedule') or []
    if not isinstance(schedule, list) or len(schedule) > 24: raise StudioError('Use up to 24 installments')
    installments = []
    for part in schedule:
        keys(part, {'id', 'title', 'amount', 'due_date'})
        installments.append({'id': text(part.get('id') or new_id('INST'), 'Installment ID', True, 100), 'title': text(part.get('title'), 'Installment title'),
                             'amount': float(money(number(part.get('amount'), 'Installment', .01))), 'due_date': date(part.get('due_date'), 'Due date', True)})
    if installments and sum((money(p['amount']) for p in installments), Decimal('0')) != total: raise StudioError('Installments must add up to the invoice total')
    if len({p['id'] for p in installments}) != len(installments): raise StudioError('Installment IDs must be unique')
    scope = v.get('scope', 'photography')
    if scope not in {'photography', 'album', 'prints', 'add_on', 'additional_retouched_photos'}: raise StudioError('Unsupported account')
    return {'currency': currency, 'scope': scope, 'items': items, 'subtotal': float(subtotal), 'discount': {'type': discount['type'], 'value': float(discount_value)},
            'discount_amount': float(discount_amount), 'tax_rate': float(tax_rate), 'tax_amount': float(tax), 'total': float(total),
            'due_date': date(v.get('due_date'), 'Due date'), 'payment_schedule': installments, 'payment_methods': methods,
            'notes': text(v.get('notes'), 'Notes', limit=4000, multiline=True), 'terms': text(v.get('terms'), 'Terms', limit=10000, multiline=True)}


def event_resources(state, values, old=None):
    """Resolve declared people and venues without guessing unknown aliases."""
    old = old or {}
    registry = studio_resources.build_registry(state)
    person = text(values.get('person_id'), 'Team member', limit=100)
    venue = text(values.get('venue_id'), 'Venue', limit=1000)
    location = text(values.get('location'), 'Location', limit=1000)
    try:
        canonical_person = registry.resolve_person(person) if person else ''
        if person and canonical_person is None:
            # A pre-existing external assignment can remain when its event is
            # edited. It never registers a new directory alias.
            if 'staff_members' in state and person != old.get('person_id'):
                raise StudioError('Choose a team member from the studio directory')
            canonical_person = person
        canonical_venue = registry.resolve_venue(venue, location)
    except studio_resources.ResourceError as exc:
        raise StudioError(str(exc)) from exc
    return {'person_id': canonical_person or '', 'venue_id': canonical_venue or '', 'location': location}


def event_conflicts(state, candidate):
    zone = ZoneInfo(settings_view(state)['timezone'])
    requests = {row.get('event_id'): row for row in state.get('booking_requests', [])}
    types = {row.get('id'): row for row in state.get('session_types', [])}
    registry = studio_resources.build_registry(state)

    def interval(event):
        start, end = (timestamp(event.get(key), zone).astimezone(dt.timezone.utc) for key in ['start', 'end'])
        if end <= start:
            raise StudioError('Event end must follow its start')
        request = requests.get(event.get('id'), {})
        session = types.get(event.get('session_type_id') or request.get('session_type_id'), {})
        before = event.get('booking_buffer_before', request.get('buffer_before', session.get('buffer_before', 0)))
        after = event.get('booking_buffer_after', request.get('buffer_after', session.get('buffer_after', 0)))
        return (start - dt.timedelta(minutes=number(before, 'Buffer', 0, 1440, True)),
                end + dt.timedelta(minutes=number(after, 'Buffer', 0, 1440, True)))

    def global_block(event):
        return (event.get('type') == 'blocked' and not studio_resources.normalized(event.get('person_id'))
                and not studio_resources.normalized(event.get('venue_id'))
                and not registry.venue_candidates(event))

    start, end = interval(candidate)
    result = []
    for row in state.get('events', []):
        if row.get('id') == candidate.get('id') or row.get('deleted') or row.get('status') in {'cancelled', 'awaiting_client'}:
            continue
        same_person, same_venue = registry.conflicts(candidate, row)
        legacy_unscoped = (not registry.person_ids and not registry.venue_ids
                           and not any(event.get(key) for event in [row, candidate] for key in ['person_id', 'venue_id', 'location']))
        if not (same_person or same_venue or global_block(row) or global_block(candidate) or legacy_unscoped):
            continue
        busy_start, busy_end = interval(row)
        if start < busy_end and end > busy_start:
            result.append({k: row.get(k) for k in ['id', 'title', 'start', 'end', 'person_id', 'venue_id', 'location']})
    return result


def public_document(state, document_id, client_id):
    """HTTP adapter MUST first verify an identity-scoped, cryptographically random client invitation."""
    row = document(copy.deepcopy(state), document_id)
    if row['kind'] == 'quote': return studio_quotes.public_view(state, document_id, client_id)
    if row['client_id'] != client_id: raise StudioError('Invitation belongs to another contact', 403)
    if row['status'] == 'draft' and row.get('delivery_status') not in {'sending','unknown'}: raise StudioError('Document has not been sent', 404)
    allowed = {'id', 'kind', 'title', 'body', 'clauses', 'fields', 'introduction', 'questions', 'status', 'expires_at', 'legacy', 'client_signature', 'business_signature', 'completed_fields', 'answers', 'signed_at', 'submitted_at', 'created_at', 'sent_at', 'viewed_at'}
    result = {k: copy.deepcopy(row[k]) for k in allowed if k in row}
    if row['status'] in {'draft','sent','viewed'} and row.get('delivery_status') in {'sending','unknown','delivered_conflict'}:result['status']=row['delivery_status']
    if row.get('draft_answers') and row['status'] == 'viewed': result['answers'] = copy.deepcopy(row['draft_answers'])
    result['expired'] = bool(row.get('expires_at') and dt.date.fromisoformat(row['expires_at']) < dt.datetime.now(dt.timezone.utc).date())
    return result


def client_review(state, document_id, client_id, payload):
    """Trusted invited-client helper; never included in owner SUPPORTED commands."""
    work = copy.deepcopy(state); row = document(work, document_id)
    if row.get('delivery_status') in {'sending','unknown','delivered_conflict'}:raise StudioError('Document delivery is unresolved; this invitation is read-only',409)
    if row['kind'] == 'quote': return studio_quotes.client_review(state, document_id, client_id, payload)
    if row['client_id'] != client_id: raise StudioError('Invitation belongs to another contact', 403)
    if row['status'] not in {'sent', 'viewed'}: raise StudioError('Document cannot be completed in this state', 409)
    if row.get('expires_at') and dt.date.fromisoformat(row['expires_at']) < dt.datetime.now(dt.timezone.utc).date(): raise StudioError('Document has expired', 409)
    if row['kind'] == 'contract':
        keys(payload, {'signature', 'fields'}); signature = text(payload.get('signature'), 'Your signature', True)
        fields = payload.get('fields', {})
        if not isinstance(fields, dict) or set(fields) - {f['id'] for f in row.get('fields', [])}: raise StudioError('Unknown client field')
        completed = {f['id']: text(fields.get(f['id'], f.get('value')), f['name'], f.get('required', True), 4000, True) for f in row.get('fields', [])}
        row.update(client_signature={'name': signature, 'client_id': client_id, 'at': now()}, completed_fields=completed, signed_at=now(), status='signed')
    else:
        keys(payload, {'answers', 'submit'}); answers = payload.get('answers', {}); submit = payload.get('submit', True)
        if not isinstance(submit, bool): raise StudioError('Submit must be true or false')
        if not isinstance(answers, dict) or set(answers) - {q['id'] for q in row.get('questions', []) if q['type'] != 'explanation'}: raise StudioError('Unknown question')
        checked = {}
        for q in row.get('questions', []):
            if q['type'] == 'explanation': continue
            value = answers.get(q['id'], row.get('draft_answers', {}).get(q['id'], [] if q['type'] == 'checkbox' else '')); required = submit and q.get('required')
            if q['type'] == 'checkbox':
                if not isinstance(value, list) or any(x not in q['options'] for x in value) or len(set(value)) != len(value) or required and not value: raise StudioError('Choose valid answers for ' + q['label'])
            elif q['type'] == 'choice':
                if value not in q['options'] and (value or required): raise StudioError('Choose an answer for ' + q['label'])
            elif q['type'] == 'date': value = date(value, q['label'], bool(required))
            elif q['type'] == 'email': value = email(value, bool(required))
            else: value = text(value, q['label'], bool(required), 10000, True)
            checked[q['id']] = value
        if submit:
            row.update(answers=checked, submitted_at=now(), status='submitted'); row.pop('draft_answers', None)
        else: row.update(draft_answers=checked, status='viewed')
    sync_legacy(work, row); state.clear(); state.update(work)
    return {'document': public_document(state, document_id, client_id)}


def _handle(state, kind, payload, sender):
    if kind in studio_quotes.ACTIONS: return studio_quotes.owner_handle(state, kind, payload, sender)
    if kind in studio_notifications.SUPPORTED:
        try:return studio_notifications.handle(state,kind,payload,documents=documents_view(state)+state.get('quotes',[]))
        except studio_notifications.NotificationError as error:raise StudioError(str(error),error.status_code) from error
    if kind.startswith('client.'):
        if kind == 'client.import':
            keys(payload, {'contacts'}); rows = payload.get('contacts')
            if not isinstance(rows, list) or not 1 <= len(rows) <= 1000: raise StudioError('Import 1–1000 contacts')
            validated = [contact_values(c) for c in rows]
            existing = {str(c.get('email', '')).casefold() for c in contacts_view(state)}
            imported, skipped, in_file = [], [], set()
            for values in validated:
                address = values['email']
                if address in existing or address in in_file:
                    skipped.append({'email': address, 'reason': 'existing_contact' if address in existing else 'duplicate_in_file'})
                    continue
                imported.append(create_contact(state, values)); in_file.add(address)
            return {'clients': imported, 'imported_count': len(imported), 'skipped_count': len(skipped), 'skipped': skipped}
        if kind == 'client.create':
            keys(payload, {'name', 'email', 'phone', 'address', 'contact_type', 'company', 'notes', 'website'})
            values = {k: v for k, v in payload.items() if k not in {'type', 'contact_type'}}
            if 'contact_type' in payload: values['type'] = payload['contact_type']
            return {'client': create_contact(state, values)}
        row = contact(state, payload.get('client_id'), kind == 'client.restore')
        if kind == 'client.update':
            values = contact_values(patch(payload, 'client_id', {'name', 'email', 'phone', 'address', 'type', 'company', 'notes', 'website'}), row)
            if any(c['id'] != row['id'] and c.get('email', '').casefold() == values['email'] for c in contacts_view(state)): raise StudioError('Contact with this email already exists', 409)
            old_email = row.get('email', '').casefold()
            for project in state.get('projects', []):
                if project.get('client_id') == row['id'] or old_email and project.get('client_email', '').casefold() == old_email:
                    project.update(client_id=row['id'], client_name=values['name'], client_email=values['email'], client_phone=values['phone'], address=values['address'])
            row.update(values, updated_at=now())
        else:
            keys(payload, {'client_id'})
            if kind == 'client.restore':
                row.update(deleted=False, archived=False, restored_at=now())
                row.pop('deleted_at', None)
            elif kind == 'client.archive': row.update(archived=True, archived_at=now())
            else:
                row.update(deleted=True, deleted_at=now())
                for project in state.get('projects', []):
                    if primary_id(state, project) == row['id']: project.update(archived=True, archived_at=now(), archived_reason='primary_contact_deleted')
        return {'client': row}

    if kind.startswith('project.stage.'):
        settings = settings_view(state); stages = settings['project_stages']; command = kind.rsplit('.', 1)[1]
        if command == 'create':
            keys(payload, {'name'}); name = text(payload.get('name'), 'Stage', True, 80)
            if any(s.casefold() == name.casefold() for s in stages): raise StudioError('Stage already exists', 409)
            stages.append(name)
        elif command == 'reorder':
            keys(payload, {'stages'}); incoming = payload.get('stages')
            if not isinstance(incoming, list) or any(not isinstance(s, str) for s in incoming) or len(incoming) != len(stages) or set(incoming) != set(stages): raise StudioError('Include each existing stage exactly once')
            stages[:] = incoming
        else:
            keys(payload, {'stage', 'name', 'replacement_stage'}); old = payload.get('stage')
            if old not in stages: raise StudioError('Stage not found', 404)
            replacement = payload.get('replacement_stage') if command == 'delete' else text(payload.get('name'), 'Stage', True, 80)
            if command == 'delete':
                if len(stages) == 1: raise StudioError('Keep at least one stage', 409)
                if any(p.get('stage') == old for p in state.get('projects', [])) and (replacement not in stages or replacement == old): raise StudioError('Choose a replacement stage for existing projects', 409)
                stages.remove(old)
            else:
                if any(s != old and s.casefold() == replacement.casefold() for s in stages): raise StudioError('Stage already exists', 409)
                stages[stages.index(old)] = replacement
            for project in state.get('projects', []):
                if project.get('stage') == old: project['stage'] = replacement
        state['studio_settings'] = settings
        return {'studio_settings': settings}

    if kind.startswith('project.'):
        if kind == 'project.create':
            keys(payload, {'name', 'client_id', 'client', 'date', 'stage', 'package', 'notes', 'venue_ids', 'project_type'})
            venues = payload.get('venue_ids', [])
            if not isinstance(venues, list) or len(venues) > 10 or any(not isinstance(v, str) for v in venues) or len(set(venues)) != len(venues):
                raise StudioError('Choose up to ten distinct venues')
            if bool(payload.get('client_id')) == bool(payload.get('client')): raise StudioError('Choose one existing contact or create one new contact')
            owner = create_contact(state, payload['client']) if payload.get('client') else contact(state, payload['client_id'])
            row = {'id': new_id('P'), 'client_id': owner['id'], 'client_name': owner['name'], 'client_email': owner['email'],
                   'client_phone': owner.get('phone', ''), 'address': owner.get('address', ''), 'status': 'active', 'created_at': now()}
            state.setdefault('projects', []).append(row)
            values = {k: v for k, v in payload.items() if k not in {'type', 'client', 'client_id'}}
            values.setdefault('stage', settings_view(state)['project_stages'][0])
        else:
            row = find(state, 'projects', payload.get('project_id'), kind == 'project.restore')
            if kind in {'project.archive', 'project.restore', 'project.delete'}:
                keys(payload, {'project_id'})
                if kind == 'project.restore': row.update(archived=False, deleted=False, restored_at=now())
                else:
                    row.update(archived=True, archived_at=now())
                    if kind == 'project.delete': row.update(deleted=True, deleted_at=now())
                return {'project': row}
            if kind.startswith('project.note.'):
                keys(payload, {'project_id', 'note_id', 'body'}); notes = state.setdefault('project_notes', [])
                note = next((n for n in notes if n['id'] == payload.get('note_id') and n.get('project_id') == row['id']), None)
                if kind.endswith('delete'):
                    if note is None: raise StudioError('Note not found', 404)
                    notes.remove(note); return {'deleted_note_id': note['id']}
                body = text(payload.get('body'), 'Note', True, 10000, True)
                if payload.get('note_id') and note is None: raise StudioError('Note not found', 404)
                if note: note.update(body=body, updated_at=now())
                else:
                    note = {'id': new_id('NOTE'), 'project_id': row['id'], 'body': body, 'created_at': now()}; notes.append(note)
                return {'note': note}
            if kind == 'project.link':
                keys(payload, {'project_id', 'item_type', 'item_id'})
                if row.get('archived'): raise StudioError('Restore this project before linking new work', 409)
                item_type = payload.get('item_type'); collections = {'invoice': 'invoices', 'event': 'events', 'message': 'messages', 'gallery': 'galleries'}
                if item_type not in DOC_KINDS | set(collections): raise StudioError('Choose a supported project item')
                target = document(state, payload.get('item_id'), item_type) if item_type in DOC_KINDS else find(state, collections[item_type], payload.get('item_id'))
                target['project_id'] = row['id']; return {'linked_item': target}
            values = patch(payload, 'project_id', {'name', 'date', 'stage', 'package', 'notes', 'venue_ids', 'project_type'})
        validated = {}
        for key, value in values.items():
            if key == 'date': validated[key] = date(value)
            elif key == 'stage':
                if not isinstance(value, str) or value not in settings_view(state)['project_stages']: raise StudioError('Unknown workflow stage')
                validated[key] = value
            elif key == 'venue_ids':
                if not isinstance(value, list) or len(value) > 10 or any(not isinstance(v, str) for v in value) or len(set(value)) != len(value): raise StudioError('Choose up to ten distinct venues')
                for vid in value: find(state, 'venues', vid)
                validated[key] = value
            elif key == 'project_type':
                if value not in settings_view(state)['project_types']: raise StudioError('Unknown project type')
                validated[key] = value
            else: validated[key] = text(value, key, key == 'name', 10000 if key == 'notes' else 300, key == 'notes')
        row.update(validated, updated_at=now()); return {'project': row}

    if kind.startswith('invoice.'):
        allowed = {'client_id', 'project_id', 'number', 'currency', 'scope', 'items', 'due_date', 'notes', 'terms', 'tax_rate', 'discount', 'payment_schedule', 'payment_methods'}
        if kind == 'invoice.create':
            keys(payload, allowed | {'template_id'})
            template = find(state, 'studio_templates', payload['template_id']) if payload.get('template_id') else None
            if template and template['type'] != 'invoice': raise StudioError('Choose an invoice template')
            incoming = {**(template.get('content', {}) if template else {}), **{k: v for k, v in payload.items() if k != 'type'}}
            owner, project = assigned(state, incoming); values = invoice_values(incoming)
            invoice_number = text(incoming.get('number') or settings_view(state)['invoice_prefix'] + '-' + dt.datetime.now().strftime('%Y%m') + '-' + uuid.uuid4().hex[:6].upper(), 'Invoice number', True, 80)
            if any(i.get('number', '').casefold() == invoice_number.casefold() for i in state.get('invoices', [])): raise StudioError('Invoice number already in use', 409)
            row = {'id': new_id('I'), 'number': invoice_number, 'client_id': owner['id'], 'project_id': project['id'] if project else None,
                   **values, 'status': 'draft', 'paid': 0, 'payments': [], 'created_at': now(), 'issued_at': now()}
            row['invoice_header_fields']=copy.deepcopy(settings_view(state).get('invoice_header_fields',[]))
            state.setdefault('invoices', []).append(row)
        else:
            row = find(state, 'invoices', payload.get('invoice_id'))
            if kind == 'invoice.update':
                if row.get('status') != 'draft' or row.get('paid') or row.get('payments'): raise StudioError('Only an unpaid draft can be edited', 409)
                values = patch(payload, 'invoice_id', allowed - {'number'}); owner, project = assigned(state, values, row)
                row.update(invoice_values(values, row), client_id=owner['id'], project_id=project['id'] if project else None, updated_at=now())
            elif kind == 'invoice.delete':
                keys(payload, {'invoice_id'})
                if row.get('status') != 'draft' or row.get('paid') or row.get('payments'): raise StudioError('Only an unpaid draft can be deleted; cancel sent invoices', 409)
                row.update(deleted=True, deleted_at=now())
            elif kind == 'invoice.duplicate':
                keys(payload, {'invoice_id'}); duplicate = copy.deepcopy(row)
                for key in ['sent_at', 'cancelled_at', 'deleted_at', 'shares', 'delivery_status', 'delivery_pending_id']: duplicate.pop(key, None)
                duplicate.update(id=new_id('I'), number=settings_view(state)['invoice_prefix'] + '-' + uuid.uuid4().hex[:8].upper(), status='draft', paid=0, payments=[], deleted=False, created_at=now())
                state['invoices'].append(duplicate); row = duplicate
            elif kind == 'invoice.void':
                keys(payload, {'invoice_id', 'notify'})
                if row.get('status') in {'cancelled', 'void'} or money(row.get('paid', 0)) >= money(row['total']): raise StudioError('A cancelled or fully paid invoice cannot be cancelled', 409)
                if 'notify' in payload and not isinstance(payload['notify'], bool): raise StudioError('Notify must be true or false')
                if payload.get('notify'):
                    owner, _ = assigned(state, {}, row)
                    send({'to': email(owner['email']), 'subject': 'Invoice cancelled: ' + row['number'], 'body': 'Invoice ' + row['number'] + ' has been cancelled. Previous payments are unchanged.'}, sender)
                row.update(status='cancelled', cancelled_at=now())
            elif kind == 'invoice.record_payment':
                keys(payload, {'invoice_id', 'amount', 'method', 'reference', 'date'})
                if row.get('status') in {'draft', 'cancelled', 'void', 'paid'}: raise StudioError('Only a sent unpaid invoice can receive a payment', 409)
                amount = money(number(payload.get('amount'), 'Payment', .01))
                if amount > money(row['total']) - money(row.get('paid', 0)): raise StudioError('Payment exceeds the outstanding balance')
                reference = text(payload.get('reference'), 'Payment reference', True, 300)
                if any(p.get('reference') == reference for p in row.get('payments', [])): raise StudioError('Payment reference already recorded', 409)
                method = payload.get('method', 'bank_transfer')
                if method not in METHODS: raise StudioError('Choose a valid payment method')
                recorded_at = now()
                received_date = date(payload.get('date', recorded_at[:10]), 'Payment date', True)
                row.setdefault('payments', []).append({'id': new_id('PAY'), 'amount': float(amount), 'method': method, 'reference': reference, 'date': received_date, 'at': recorded_at, 'recorded_at': recorded_at, 'recorded_by': 'studio', 'status': 'recorded'})
                row['paid'] = float(money(row.get('paid', 0)) + amount); row['status'] = 'paid' if money(row['paid']) == money(row['total']) else 'partial'
                owner, _ = assigned(state, {}, row); owner['type'] = 'client'
            elif kind == 'invoice.receipt.send':
                keys(payload, {'invoice_id', 'payment_id', 'to', 'subject', 'body'})
                payment = next((p for p in row.get('payments', []) if p['id'] == payload.get('payment_id')), None)
                if payment is None: raise StudioError('Payment not found', 404)
                owner, _ = assigned(state, {}, row)
                details='Payment receipt\nInvoice: '+row['number']+' ('+row['id']+')\nAmount received: '+row['currency']+' '+format(money(payment['amount']),'.2f')+'\nPayment date: '+str(payment.get('date') or payment.get('at','')[:10])+'\nMethod: '+str(payment.get('method','')).replace('_',' ')+'\nReference: '+payment.get('reference','')
                message=mail_values(payload,owner['email'],'Receipt: '+row['number'],'Thank you for your payment.')
                message['body']+='\n\n'+details+'\n\nView invoice and payment history: /client/invoices/'+row['id']
                send(message,sender)
                payment['receipt_sent_at'] = now()
            else:
                keys(payload, {'invoice_id', 'mode', 'to', 'subject', 'body'})
                if row.get('status') in {'cancelled', 'void', 'paid'}: raise StudioError('This invoice cannot be sent', 409)
                mode = payload.get('mode', 'link')
                if mode not in {'link', 'email'}: raise StudioError('Choose email or link')
                date(row.get('due_date'), 'Due date', True)
                url = '/client/invoices/' + row['id']
                if mode == 'email':
                    owner, _ = assigned(state, {}, row); send(mail_values(payload, owner['email'], 'Invoice: ' + row['number'], 'View your invoice: ' + url), sender)
                row.update(status='partial' if row.get('paid') else 'sent', sent_at=now())
                return {'invoice': row, 'client_url': url, 'mail_sent': mode == 'email'}
        return {'invoice': row}

    if kind.split('.')[0] in DOC_KINDS:
        doc_kind, command = kind.split('.'); identifier = doc_kind + '_id'
        content_fields = {'title', 'body', 'clauses', 'fields', 'expires_at'} if doc_kind == 'contract' else {'title', 'introduction', 'questions', 'expires_at'}
        allowed = content_fields | {'client_id', 'project_id'}
        if command == 'create':
            keys(payload, allowed | {'template_id'}); template = find(state, 'studio_templates', payload['template_id']) if payload.get('template_id') else None
            if template and template['type'] != doc_kind: raise StudioError('Choose a matching document template')
            incoming = {**(template.get('content', {}) if template else {}), **{k: v for k, v in payload.items() if k != 'type'}}
            owner, project = assigned(state, incoming)
            row = {'id': new_id('CON' if doc_kind == 'contract' else 'QUE'), 'kind': doc_kind, 'client_id': owner['id'],
                   'project_id': project['id'] if project else None, **document_values(doc_kind, incoming), 'status': 'draft', 'created_at': now()}
            state.setdefault('documents', []).append(row)
        else:
            legacy_prefix = 'CON-legacy-' if doc_kind == 'contract' else 'QUE-legacy-'
            row = document(state, payload.get(identifier) or legacy_prefix + str(payload.get('project_id', '')), doc_kind)
            if command == 'sign_business':
                if doc_kind != 'contract': raise StudioError('Only contracts support a business signature')
                keys(payload, {identifier, 'signature', 'consent'})
                if payload.get('consent') is not True: raise StudioError('Confirm that you are signing for your own business')
                if row['status'] == 'cancelled': raise StudioError('Cancelled contracts cannot be signed', 409)
                if not row.get('body') and not row.get('clauses'): raise StudioError('Add agreement content before signing')
                signature = text(payload.get('signature'), 'Your business signature', True, 200)
                if row.get('business_signature'):
                    if row['business_signature'].get('name') != signature: raise StudioError('This business signature is already recorded; duplicate the contract to replace it', 409)
                else:
                    content = {key: row.get(key) for key in ('title', 'body', 'clauses', 'fields', 'client_id', 'project_id')}
                    row['business_signature'] = {'name': signature, 'business_name': settings_view(state)['business_name'], 'at': now(), 'role': 'business',
                        'document_sha256': hashlib.sha256(json.dumps(content, sort_keys=True, ensure_ascii=False).encode()).hexdigest()}
                    row['updated_at'] = now()
            elif command == 'update':
                if row['status'] != 'draft': raise StudioError('Only a draft can be edited; duplicate completed documents', 409)
                incoming = patch(payload, identifier, allowed); owner, project = assigned(state, incoming, row)
                row.update(document_values(doc_kind, incoming, row), client_id=owner['id'], project_id=project['id'] if project else None, updated_at=now())
                row.pop('business_signature', None)  # A changed draft requires the business to sign its new content again.
            elif command == 'delete':
                keys(payload, {identifier})
                if row['status'] not in {'draft', 'cancelled'}: raise StudioError('Cancel or duplicate this document instead', 409)
                row.update(deleted=True, deleted_at=now())
            elif command == 'duplicate':
                keys(payload, {identifier}); duplicate = {k: copy.deepcopy(v) for k, v in row.items() if k in allowed | {'kind'}}
                duplicate.update(id=new_id('CON' if doc_kind == 'contract' else 'QUE'), title=row['title'] + ' (copy)', status='draft', created_at=now())
                state['documents'].append(duplicate); row = duplicate
            elif command == 'cancel':
                keys(payload, {identifier})
                if row['status'] in {'signed', 'submitted', 'cancelled'}: raise StudioError('This document cannot be cancelled', 409)
                row.update(status='cancelled', cancelled_at=now())
            elif command == 'send':
                keys(payload, {identifier, 'project_id', 'mode', 'to', 'subject', 'body'})
                if row['status'] in {'signed', 'submitted', 'cancelled'}: raise StudioError('This document cannot be sent', 409)
                if doc_kind == 'contract' and not row.get('body') and not row.get('clauses'): raise StudioError('Add agreement content before sending')
                if doc_kind == 'questionnaire' and not row.get('questions'): raise StudioError('Add questions before sending')
                mode = payload.get('mode', 'link')
                if mode not in {'email', 'link'}: raise StudioError('Choose email or link')
                url = '/client/documents/' + row['id']
                if mode == 'email':
                    owner = contact(state, row['client_id']); message = mail_values(payload, owner['email'], row['title'], 'Please review: ' + url)
                    if message['to'] != email(owner['email']): raise StudioError('Send this document to its assigned contact')
                    send(message, sender)
                row.update(status='sent', sent_at=now()); sync_legacy(state, row)
                return {'document': row, doc_kind: row, 'client_url': url, 'mail_sent': mode == 'email'}
        sync_legacy(state, row); return {'document': row, doc_kind: row}

    if kind.startswith('event.'):
        if kind in {'event.delete', 'event.cancel'}:
            keys(payload, {'event_id'}); row = find(state, 'events', payload.get('event_id'))
            if kind == 'event.delete': row.update(deleted=True, deleted_at=now())
            else: row.update(status='cancelled', cancelled_at=now())
            return {'event': row}
        allowed = {'event_id', 'project_id', 'client_id', 'title', 'start', 'end', 'venue_id', 'location', 'notes', 'person_id', 'event_type', 'status', 'session_type_id'}
        keys(payload, allowed); old = find(state, 'events', payload['event_id']) if payload.get('event_id') else {}
        if old.get('project_id') and 'project_id' in payload and payload['project_id'] != old['project_id']:
            raise StudioError('Appointment belongs to another project; use the explicit project linking action to reassign it')
        values = {**old, **{k: v for k, v in payload.items() if k not in {'type', 'event_id'}}}
        binding = {}
        if 'session_type_id' in payload:
            selected = payload['session_type_id']
            if selected is not None and not isinstance(selected, str):
                raise StudioError('Choose a valid session type')
            selected = (selected or '').strip()
            projected = next((event for event in events_view(state) if event.get('id') == old.get('id')), old)
            previous_type = projected.get('session_type_id') or ''
            if selected:
                session_type = next((kind for kind in state.get('session_types', []) if kind.get('id') == selected), None)
                if session_type is None or (session_type.get('deleted') and selected != previous_type):
                    raise StudioError('Session type not found in this workspace', 404)
            else:
                session_type = None
            if not old or selected != previous_type:
                # Only an explicit new selection takes a new server-side buffer
                # snapshot. An unchanged or omitted type retains booked buffers,
                # even after the reusable type is edited or archived.
                binding = {'session_type_id': selected,
                    'booking_buffer_before': number((session_type or {}).get('buffer_before', 0), 'Buffer', 0, 1440, True),
                    'booking_buffer_after': number((session_type or {}).get('buffer_after', 0), 'Buffer', 0, 1440, True)}
        event_zone=ZoneInfo(settings_view(state)['timezone'])
        event_start=timestamp(values.get('start'),event_zone);event_end=timestamp(values.get('end'),event_zone)
        if event_end.astimezone(dt.timezone.utc) <= event_start.astimezone(dt.timezone.utc): raise StudioError('Event end must follow its start')
        if values.get('project_id'): find(state, 'projects', values['project_id'])
        if values.get('client_id'): contact(state, values['client_id'])
        resources = event_resources(state, values, old)
        if resources['venue_id']: find(state, 'venues', resources['venue_id'])
        status, event_type = values.get('status', 'confirmed'), values.get('event_type', old.get('type', 'session'))
        if status not in {'confirmed', 'tentative', 'awaiting_client', 'cancelled'} or event_type not in {'session', 'blocked', 'shoot', 'other'}: raise StudioError('Choose a valid event status/type')
        saved_at = now()
        row = {**old, **binding, **({'created_at': saved_at} if not old else {}), 'id': old.get('id') or new_id('EV'), 'project_id': values.get('project_id'), 'client_id': values.get('client_id'),
               'title': text(values.get('title'), 'Appointment', kind != 'event.check_conflicts'), 'start': event_start.astimezone(event_zone).isoformat(), 'end': event_end.astimezone(event_zone).isoformat(),
               'venue_id': resources['venue_id'], 'location': resources['location'],
               'notes': text(values.get('notes'), 'Notes', limit=10000, multiline=True), 'person_id': resources['person_id'],
               'type': event_type, 'status': status, 'updated_at': saved_at}
        conflicts = event_conflicts(state, row)
        if kind == 'event.check_conflicts': return {'conflicts': conflicts, 'read_only': True}
        if old: old.update(row)
        else: state.setdefault('events', []).append(row)
        return {'event': row, 'conflicts': conflicts, 'warnings': ['This appointment overlaps another event.'] if conflicts else []}

    if kind.startswith('session_type.'):
        if kind == 'session_type.delete':
            keys(payload, {'id'}); row = find(state, 'session_types', payload.get('id')); row.update(deleted=True, deleted_at=now()); return {'deleted_session_type_id': row['id']}
        keys(payload, {'id', 'name', 'description', 'duration_minutes', 'price', 'currency', 'location', 'buffer_before', 'buffer_after', 'minimum_notice_hours', 'availability', 'questionnaire_template_id'})
        old = find(state, 'session_types', payload['id']) if payload.get('id') else {}
        template_id = payload.get('questionnaire_template_id', old.get('questionnaire_template_id', ''))
        if template_id:
            intake = find(state, 'studio_templates', template_id)
            if intake.get('type') != 'questionnaire': raise StudioError('Choose a questionnaire template for intake')
            if not intake.get('content', {}).get('questions'): raise StudioError('The intake template needs questions')
        values = {**old, **{k: v for k, v in payload.items() if k != 'type'}}
        currency = values.get('currency', settings_view(state)['currency'])
        if currency not in CURRENCIES: raise StudioError('Unsupported currency')
        availability = values.get('availability', {})
        if not isinstance(availability, dict) or set(availability) - {'mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'}: raise StudioError('Use weekday availability')
        clean = {}
        for weekday, windows in availability.items():
            if not isinstance(windows, list) or len(windows) > 12: raise StudioError('Use up to twelve windows per day')
            intervals = []
            for window in windows:
                keys(window, {'start', 'end'}); start, end = window.get('start'), window.get('end')
                if any(not isinstance(x, str) or not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d', x) for x in [start, end]) or end <= start: raise StudioError('Enter increasing HH:MM windows')
                intervals.append({'start': start, 'end': end})
            intervals.sort(key=lambda x: x['start'])
            if any(a['end'] > b['start'] for a, b in zip(intervals, intervals[1:])): raise StudioError('Availability windows overlap')
            clean[weekday] = intervals
        row = {**old, 'id': old.get('id') or new_id('ST'), 'name': text(values.get('name'), 'Session type name', True),
               'description': text(values.get('description'), 'Description', limit=4000, multiline=True),
               'duration_minutes': number(values.get('duration_minutes', 60), 'Duration', 5, 1440, True),
               'price': float(money(number(values.get('price', 0), 'Price', 0, 1000000))), 'currency': currency,
               'location': text(values.get('location'), 'Location', limit=1000),
               'buffer_before': number(values.get('buffer_before', 0), 'Buffer', 0, 1440, True), 'buffer_after': number(values.get('buffer_after', 0), 'Buffer', 0, 1440, True),
               'minimum_notice_hours': float(number(values.get('minimum_notice_hours', 0), 'Notice', 0, 8760)), 'availability': clean, 'questionnaire_template_id': template_id or None, 'updated_at': now()}
        if old: old.update(row)
        else: state.setdefault('session_types', []).append(row)
        return {'session_type': row}

    if kind.startswith('message.'):
        if kind in {'message.link', 'message.read'}:
            keys(payload, {'message_id', 'project_id'} if kind == 'message.link' else {'message_id', 'read'})
            row = find(state, 'messages', payload.get('message_id'))
            if kind == 'message.link':
                if payload.get('project_id'): find(state, 'projects', payload['project_id'])
                row['project_id'] = payload.get('project_id')
            else:
                if not isinstance(payload.get('read'), bool): raise StudioError('Read must be true or false')
                row['read'] = payload['read']
            return {'message': row}
        keys(payload, {'project_id', 'client_id', 'to', 'subject', 'body', 'template_id', 'reply_to_id', 'attachments'})
        template = find(state, 'studio_templates', payload['template_id']) if payload.get('template_id') else None
        if template and template['type'] != 'email': raise StudioError('Choose an email template')
        incoming = {**(template.get('content', {}) if template else {}), **payload}
        reply = find(state, 'messages', payload['reply_to_id']) if payload.get('reply_to_id') else None
        if reply:
            if incoming.get('project_id') != reply.get('project_id'): raise StudioError('Reply must remain linked to its original project')
            project=find(state,'projects',reply['project_id']) if reply.get('project_id') else None
            outgoing=reply.get('kind') in {'outgoing','sent'} or reply.get('folder')=='sent'
            address=reply.get('to') if outgoing else reply.get('reply_to_email') or reply.get('reply_to') or reply.get('sender_email') or reply.get('from')
            if isinstance(address,list):address=address[0] if len(address)==1 else None
            if isinstance(address,dict):address=address.get('email')
            original_contact=next((c for c in contacts_view(state) if c['id']==reply.get('client_id')),None)
            if not address and original_contact:address=original_contact['email']
            recipient=email(address)
            owner=next((c for c in contacts_view(state) if c.get('email','').casefold()==recipient and not c.get('deleted')),None)
            if incoming.get('client_id') and (not owner or incoming['client_id']!=owner['id']):raise StudioError('Reply contact must match the original sender')
        elif incoming.get('client_id') or incoming.get('project_id'):
            owner, project = assigned(state, incoming); recipient = owner['email']
        else:
            recipient = incoming.get('to'); owner = next((c for c in contacts_view(state) if c.get('email', '').casefold() == str(recipient).casefold() and not c.get('deleted')), None); project = None
        if reply:
            original_subject = str(reply.get('subject') or '(no subject)')
            incoming['subject'] = original_subject if re.match(r'^re:', original_subject, re.I) else 'Re: ' + original_subject
        message = mail_values(incoming, recipient, '', '')
        if not reply and owner and email(owner['email'])!=message['to']:
            owner=next((c for c in contacts_view(state) if c.get('email','').casefold()==message['to'] and not c.get('deleted')),None)
        try: attachments=studio_attachments.values(state,payload.get('attachments',[]))
        except studio_attachments.AttachmentError as error: raise StudioError(str(error),error.status_code) from error
        if attachments:message['attachments']=attachments
        if reply:
            if message['to'] != recipient: raise StudioError('Reply recipient must match the original sender')
            thread = reply.get('thread_id') or reply.get('threadId')
            if not thread: raise StudioError('Open the original message in MailHub to reply in its conversation', 409)
            message['threadId'] = thread
            if reply.get('source_email_id'):message['reply_to_native_id']=reply['source_email_id']
        delivered = send(message, sender)
        row = {'id': new_id('MSG'), 'project_id': project['id'] if project else None, 'client_id': owner['id'] if owner else None,
               **message, 'sender': state.get('workspace', {}).get('name', 'Studio'), 'kind': 'outgoing', 'created_at': now()}
        actual = delivered.get('sent_message')
        if isinstance(actual, dict):
            # Store exactly what the native mail server committed, including generated links.
            for key in ('subject', 'body', 'attachments'):
                if key in actual: row[key] = copy.deepcopy(actual[key])
            if actual.get('id'): row['source_email_id'] = actual['id']
            if actual.get('threadId'): row['thread_id'] = actual['threadId']
            if actual.get('timestamp'): row['created_at'] = actual['timestamp']
        if reply:row.update(thread_id=message['threadId'],reply_to_id=reply['id'])
        state.setdefault('messages', []).append(row); return {'message': row, 'mail_sent': True}

    if kind.startswith('studio.template.'):
        if kind.endswith('delete'):
            keys(payload, {'id'}); row = find(state, 'studio_templates', payload.get('id'))
            if any(s.get('questionnaire_template_id') == row['id'] and not s.get('deleted') for s in state.get('session_types', [])): raise StudioError('Remove this template from its Session Type before deleting it', 409)
            row.update(deleted=True, deleted_at=now()); return {'deleted_template_id': row['id']}
        keys(payload, {'id', 'template_type', 'name', 'content'}); template_type = payload.get('template_type'); content = payload.get('content')
        if template_type not in DOC_KINDS | {'invoice', 'email', 'quote'} or not isinstance(content, dict): raise StudioError('Choose a template type and content')
        if template_type in DOC_KINDS:
            allowed = {'title', 'body', 'clauses', 'fields', 'expires_at'} if template_type == 'contract' else {'title', 'introduction', 'questions', 'expires_at'}
            keys(content, allowed); content = document_values(template_type, content)
        elif template_type == 'quote':
            keys(content, studio_quotes.FIELDS - {'client_id', 'project_id'})
            content = studio_quotes.values(content)
        elif template_type == 'invoice':
            keys(content, INVOICE_TEMPLATE_FIELDS); content = {k:v for k,v in invoice_values(content).items() if k in INVOICE_TEMPLATE_FIELDS}
        else:
            keys(content, {'subject', 'body'}); content = {'subject': text(content.get('subject'), 'Subject', True), 'body': text(content.get('body'), 'Message', True, 20000, True)}
        row = find(state, 'studio_templates', payload['id']) if payload.get('id') else {'id': new_id('TPL'), 'created_at': now()}
        if payload.get('id') and row['type'] != template_type: raise StudioError('Template type cannot change')
        row.update(type=template_type, name=text(payload.get('name'), 'Template name', True), content=content, updated_at=now())
        if not payload.get('id'): state.setdefault('studio_templates', []).append(row)
        return {'template': row}

    if kind == 'studio.branding.delete':
        keys(payload,{'asset_id'});row=find(state,'studio_branding_assets',payload.get('asset_id'))
        row.update(deleted=True,deleted_at=now())
        for role in studio_branding.ROLES:
            if state.get('studio_settings',{}).get(role+'_asset_id')==row['id']:state['studio_settings'][role+'_asset_id']=''
        return {'studio_branding':studio_branding.settings(state)}

    if kind == 'studio.settings.update':
        keys(payload, {'changes'}); changes = payload.get('changes')
        allowed = {'business_name', 'contact_email', 'phone', 'address', 'website', 'social_links', 'currency', 'timezone', 'invoice_prefix', 'project_stages', 'project_types', 'invoice_header_fields', 'manual_payment_methods', 'notification_preferences','background_color','accent_color','font_theme','cover_focal_x','cover_focal_y','logo_asset_id','cover_logo_asset_id','cover_asset_id'}
        if not isinstance(changes, dict) or not changes or set(changes) - allowed: raise StudioError('Unsupported settings')
        settings = settings_view(state)
        for key, value in changes.items():
            if key in {'project_stages', 'project_types'}:
                if not isinstance(value, list) or not 1 <= len(value) <= 50: raise StudioError('Use 1–50 names')
                clean = [text(x, key, True, 80) for x in value]
                if len({x.casefold() for x in clean}) != len(clean): raise StudioError('Names must be unique')
                if key == 'project_stages' and any(p.get('stage') and p['stage'] not in clean for p in state.get('projects', [])): raise StudioError('Move projects before removing their stage', 409)
                settings[key] = clean
            elif key in {'logo_asset_id','cover_logo_asset_id','cover_asset_id'}:
                role=key.removesuffix('_asset_id')
                if value and not any(x['id']==value and x['role']==role and not x.get('deleted') for x in state.get('studio_branding_assets',[])):raise StudioError('Choose an uploaded Studio branding image')
                settings[key]=text(value,key,limit=100)
            elif key in {'background_color','accent_color'}:
                if not isinstance(value,str) or not re.fullmatch(r'#[0-9a-fA-F]{6}',value):raise StudioError('Use a six-digit hex color')
                settings[key]=value.lower()
            elif key=='font_theme':
                if value not in {'serif','sans_serif'}:raise StudioError('Choose serif or sans serif')
                settings[key]=value
            elif key in {'cover_focal_x','cover_focal_y'}:settings[key]=float(number(value,'Focal point',0,1))
            elif key=='notification_preferences':
                keys(value,{'client_messages','documents','sessions','payments'})
                if any(not isinstance(v,bool) for v in value.values()):raise StudioError('Notifications must be true or false')
                settings[key]={**settings.get(key,{}),**value}
            elif key=='social_links':
                if not isinstance(value,list) or len(value)>10:raise StudioError('Use up to ten social links')
                clean=[]
                for link in value:
                    keys(link,{'label','url'})
                    url=website(link.get('url'))
                    if not url:raise StudioError('Social link URL is required')
                    clean.append({'label':text(link.get('label'),'Social link label',True,80),'url':url})
                settings[key]=clean
            elif key=='invoice_header_fields':
                if not isinstance(value,list) or len(value)>10:raise StudioError('Use up to ten invoice header fields')
                clean=[]
                for field in value:
                    keys(field,{'name','value'});clean.append({'name':text(field.get('name'),'Field name',True,80),'value':text(field.get('value'),'Field value',True,200)})
                settings[key]=clean
            elif key=='manual_payment_methods':
                if not isinstance(value,list) or len(value)>10:raise StudioError('Use up to ten manual payment methods')
                clean=[]
                for method in value:
                    keys(method,{'id','name','instructions','enabled'});enabled=method.get('enabled',True)
                    if not isinstance(enabled,bool):raise StudioError('Enabled must be true or false')
                    clean.append({'id':text(method.get('id') or new_id('MP'),'Method ID',True,100),'name':text(method.get('name'),'Payment name',True,100),'instructions':text(method.get('instructions'),'Instructions',True,4000,True),'enabled':enabled})
                if len({x['id'] for x in clean})!=len(clean):raise StudioError('Payment method IDs must be unique')
                settings[key]=clean
            elif key == 'currency':
                if value not in CURRENCIES: raise StudioError('Unsupported currency')
                settings[key] = value
            elif key == 'timezone':
                try: ZoneInfo(value)
                except (TypeError, ValueError, ZoneInfoNotFoundError): raise StudioError('Choose a valid timezone')
                settings[key] = value
            elif key == 'contact_email': settings[key] = email(value, False)
            elif key == 'website': settings[key] = website(value)
            else: settings[key] = text(value, key, key in {'business_name', 'invoice_prefix'}, 1000, key == 'address')
        state['studio_settings'] = settings; return {'studio_settings': settings}
    raise StudioError('Unknown Studio Manager action')


def handle(state, kind, payload, *, send_mail=None):
    """Deep-copy, validate, then commit. Failed validation/transport never changes state."""
    if kind not in SUPPORTED or not isinstance(payload, dict): raise StudioError('Unknown Studio Manager action')
    work = copy.deepcopy(state)
    try: result = _handle(work, kind, copy.deepcopy(payload), send_mail)
    except StudioError: raise
    except (TypeError, ValueError, KeyError, OverflowError) as exc: raise StudioError('Invalid Studio Manager fields') from exc
    if not result.get('read_only'): state.clear(); state.update(work)
    return copy.deepcopy(result)
