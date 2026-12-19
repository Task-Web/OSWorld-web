"""Owner-managed public enquiry forms; atomic CRM + confirmed native inbox delivery.

The HTTP adapter owns public-id lookup across workspaces and trusted notification
recipient selection. This module never accepts an email destination from answers.
"""
import copy
import datetime as dt
import hashlib
import json
import re
import secrets
import uuid
from urllib.parse import urlsplit


class ContactFormError(ValueError):
    def __init__(self, message, status_code=400, **details):
        super().__init__(message)
        self.message, self.status_code, self.details = message, status_code, details


SUPPORTED = frozenset('contact_form.' + action for action in
                      ['create', 'update', 'delete', 'publish', 'unpublish'])
FIELD_TYPES = frozenset(['first_name', 'last_name', 'email', 'company', 'address',
                         'phone', 'short_text', 'long_text', 'choice', 'checkbox',
                         'date', 'explanation'])
DEFAULT_FIELDS = [
    {'id': 'first_name', 'type': 'first_name', 'label': 'First Name', 'required': True},
    {'id': 'last_name', 'type': 'last_name', 'label': 'Last Name', 'required': True},
    {'id': 'email', 'type': 'email', 'label': 'Email', 'required': True},
    {'id': 'message', 'type': 'long_text', 'label': 'Message', 'required': False},
]
DEFAULT_SETTINGS = {'new_contact_type': 'lead', 'button_label': 'Send Message',
                    'after_submit': {'type': 'message', 'message': 'Thank you. Your message has been sent.'}}


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def _text(value, label, *, required=False, limit=1000, multiline=False):
    if not isinstance(value, str):
        raise ContactFormError(label + ' must be text')
    value = value.strip()
    if (required and not value) or len(value) > limit or '\x00' in value or (not multiline and any(c in value for c in '\r\n')):
        raise ContactFormError('Enter a valid ' + label)
    return value


def _email(value):
    value = _text(value, 'email', required=True, limit=254).casefold()
    if not re.fullmatch(r'[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+', value):
        raise ContactFormError('Enter a valid email address')
    return value


def _keys(value, allowed, label):
    if not isinstance(value, dict) or set(value) - set(allowed):
        raise ContactFormError('Unsupported ' + label)


def _fields(value, *, publishing=False):
    if not isinstance(value, list) or not 3 <= len(value) <= 50:
        raise ContactFormError('Use between three and fifty form fields')
    result, ids = [], set()
    for field in value:
        _keys(field, ['id', 'type', 'label', 'required', 'options', 'text', 'include_time'], 'form field')
        fid = field.get('id')
        if not isinstance(fid, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', fid) or fid in ids:
            raise ContactFormError('Form field identifiers must be unique')
        ids.add(fid)
        kind = field.get('type')
        if kind not in FIELD_TYPES:
            raise ContactFormError('Choose a supported field type')
        required = field.get('required', False)
        if not isinstance(required, bool):
            raise ContactFormError('Required must be a boolean')
        row = {'id': fid, 'type': kind,
               'label': _text(field.get('label', ''), 'field label', required=publishing and kind != 'explanation', limit=200),
               'required': required}
        if kind in ['first_name', 'last_name', 'email'] and not required:
            raise ContactFormError('First Name, Last Name and Email must remain required')
        if kind in ['choice', 'checkbox']:
            options = field.get('options', [])
            if not isinstance(options, list) or len(options) > 50 or publishing and not options:
                raise ContactFormError('Provide options for each choice field')
            options = [_text(v, 'choice option', required=True, limit=200) for v in options]
            if len(set(options)) != len(options):
                raise ContactFormError('Choice options must be distinct')
            row['options'] = options
        if kind == 'explanation':
            row['required'] = False
            row['text'] = _text(field.get('text', ''), 'explanation', required=publishing, limit=4000, multiline=True)
        if kind == 'date':
            if not isinstance(field.get('include_time', False), bool):
                raise ContactFormError('Include time must be a boolean')
            row['include_time'] = field.get('include_time', False)
        result.append(row)
    for kind in ['first_name', 'last_name', 'email']:
        if sum(f['type'] == kind for f in result) != 1:
            raise ContactFormError('Retain exactly one First Name, Last Name and Email field')
    return result


def _settings(value, current=None):
    _keys(value, ['new_contact_type', 'button_label', 'after_submit'], 'form settings')
    result = copy.deepcopy(current or DEFAULT_SETTINGS)
    if 'new_contact_type' in value:
        if value['new_contact_type'] not in ['lead', 'client', 'other']:
            raise ContactFormError('Choose Lead, Client or Other')
        result['new_contact_type'] = value['new_contact_type']
    if 'button_label' in value:
        result['button_label'] = _text(value['button_label'], 'button label', required=True, limit=80)
    if 'after_submit' in value:
        after = value['after_submit']
        _keys(after, ['type', 'message', 'url'], 'after-submission setting')
        if after.get('type') == 'message':
            result['after_submit'] = {'type': 'message', 'message': _text(after.get('message', ''), 'success message', required=True, limit=2000, multiline=True)}
        elif after.get('type') == 'redirect':
            url = _text(after.get('url', ''), 'redirect URL', required=True, limit=1500)
            parsed = urlsplit(url)
            if parsed.scheme not in ['http', 'https'] or not parsed.hostname or parsed.username or parsed.password or any(c.isspace() for c in url):
                raise ContactFormError('Use an HTTP or HTTPS redirect URL')
            result['after_submit'] = {'type': 'redirect', 'url': url}
        else:
            raise ContactFormError('Choose a success message or redirect')
    return result


def _find(state, identifier):
    row = next((f for f in state.get('contact_forms', []) if identifier in [f.get('id'), f.get('public_id')] and not f.get('deleted')), None)
    if row is None:
        raise ContactFormError('Contact form unavailable', 404)
    return row


def handle(state, kind, payload, *, send_mail=None):
    if kind not in SUPPORTED:
        raise ContactFormError('Unsupported contact form action')
    _keys(payload, ['type', 'form_id', 'name', 'title', 'fields', 'settings', 'changes'], 'contact form action')
    work = copy.deepcopy(state)
    if kind == 'contact_form.create':
        if any(k in payload for k in ['form_id', 'changes']):
            raise ContactFormError('A new form cannot select an existing form')
        form = {'id': 'FORM-' + uuid.uuid4().hex[:16],
                'name': _text(payload.get('name', ''), 'form name', required=True, limit=160),
                'title': _text(payload.get('title', 'Contact Us'), 'form title', limit=200),
                'fields': _fields(payload.get('fields', copy.deepcopy(DEFAULT_FIELDS))),
                'settings': _settings(payload.get('settings', {})), 'status': 'draft',
                'public_id': secrets.token_urlsafe(24), 'revision': 1,
                'created_at': now(), 'updated_at': now()}
        work.setdefault('contact_forms', []).append(form)
    else:
        form = _find(work, payload.get('form_id'))
        if kind == 'contact_form.update':
            values = payload.get('changes', {k: payload[k] for k in ['name', 'title', 'fields', 'settings'] if k in payload})
            _keys(values, ['name', 'title', 'fields', 'settings'], 'contact form changes')
            if not values:
                raise ContactFormError('No form changes were supplied')
            if 'name' in values: form['name'] = _text(values['name'], 'form name', required=True, limit=160)
            if 'title' in values: form['title'] = _text(values['title'], 'form title', limit=200)
            if 'fields' in values: form['fields'] = _fields(values['fields'], publishing=form['status'] == 'published')
            if 'settings' in values: form['settings'] = _settings(values['settings'], form['settings'])
        elif kind == 'contact_form.publish':
            form['fields'] = _fields(form['fields'], publishing=True)
            form['status'] = 'published'
        elif kind == 'contact_form.unpublish':
            form['status'] = 'draft'
        else:
            form.update(deleted=True, status='deleted', deleted_at=now())
        form['revision'] += 1
        form['updated_at'] = now()
    state.clear(); state.update(work)
    return {'form': copy.deepcopy(form)}


def safe_view(state, identifier):
    form = _find(state, identifier)
    if form['status'] != 'published':
        raise ContactFormError('Contact form unavailable', 404)
    return {'id': form['public_id'], 'title': form['title'],
            'fields': copy.deepcopy(form['fields']), 'button_label': form['settings']['button_label']}


public_view = safe_view


def _answer(field, value):
    kind = field['type']
    if kind == 'checkbox':
        if not isinstance(value, list) or any(not isinstance(v, str) or v not in field['options'] for v in value) or len(set(value)) != len(value):
            raise ContactFormError('Choose valid options for ' + field['label'])
        if field['required'] and not value: raise ContactFormError(field['label'] + ' is required')
        return value
    if value in ['', None]:
        if field['required']: raise ContactFormError(field['label'] + ' is required')
        return ''
    if kind == 'email': return _email(value)
    value = _text(value, field['label'], required=field['required'], limit=10000 if kind == 'long_text' else 1500, multiline=kind in ['long_text', 'address'])
    if kind == 'choice' and value not in field['options']: raise ContactFormError('Choose a valid option for ' + field['label'])
    if kind == 'date':
        try:
            if field.get('include_time'):
                if 'T' not in value: raise ValueError('Time is required')
                dt.datetime.fromisoformat(value)
            else: dt.date.fromisoformat(value)
        except ValueError as exc: raise ContactFormError('Enter a valid ' + field['label']) from exc
    return value


def _existing_contact(state, address):
    for contact in state.get('clients', []):
        if contact.get('email', '').strip().casefold() == address:
            return contact
    # Match Studio's legacy read-model identity without materialising or editing it.
    for project in state.get('projects', []):
        if project.get('client_email', '').strip().casefold() == address:
            cid = project.get('client_id') or 'CL-legacy-' + hashlib.sha256(address.encode()).hexdigest()[:12]
            return {'id': cid, 'email': address}
    return None


def submit(state, identifier, payload, *, send_mail=None, recipient=None):
    _keys(payload, ['answers', 'request_id'], 'public form submission')
    form = _find(state, identifier)
    safe_view(state, identifier)
    fields = _fields(form['fields'], publishing=True)
    incoming = payload.get('answers')
    editable = {f['id']: f for f in fields if f['type'] != 'explanation'}
    if not isinstance(incoming, dict) or set(incoming) - set(editable):
        raise ContactFormError('Answers contain unknown form fields')
    answers = {fid: _answer(field, incoming.get(fid, [] if field['type'] == 'checkbox' else '')) for fid, field in editable.items()}
    request_id = payload.get('request_id')
    if request_id is not None and (not isinstance(request_id, str) or not re.fullmatch(r'[A-Za-z0-9_-]{8,100}', request_id)):
        raise ContactFormError('Use a valid submission request identifier')
    digest = hashlib.sha256(json.dumps(answers, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    previous = next((s for s in state.get('contact_form_submissions', []) if request_id and s['form_id'] == form['id'] and s.get('request_id') == request_id), None)
    if previous:
        if previous['answers_sha256'] != digest:
            raise ContactFormError('This request identifier was already used for different answers', 409)
        return copy.deepcopy(previous['public_result'])
    try: destination = _email(recipient)  # trusted adapter argument; never public answers/settings
    except ContactFormError as exc: raise ContactFormError('Studio notification address is unavailable', 502) from exc
    work = copy.deepcopy(state)
    by_type = {f['type']: answers[f['id']] for f in fields if f['type'] in ['first_name', 'last_name', 'email', 'company', 'address', 'phone']}
    name = _text(by_type['first_name'] + ' ' + by_type['last_name'], 'contact name', required=True, limit=160)
    address = by_type['email']
    contact = _existing_contact(work, address)
    if not contact:
        contact = {'id': 'CL-' + uuid.uuid4().hex[:16], 'name': name, 'email': address,
                   'type': form['settings']['new_contact_type'], 'created_at': now(),
                   **{k: by_type.get(k, '') for k in ['company', 'address', 'phone']}}
        work.setdefault('clients', []).append(contact)
    stamp = now()
    submission_id = 'SUB-' + (hashlib.sha256((form['id'] + '|' + request_id).encode()).hexdigest()[:24] if request_id else uuid.uuid4().hex[:24])
    lines = [f"{f['label']}: " + (', '.join(answers[f['id']]) if isinstance(answers[f['id']], list) else str(answers[f['id']])) for f in fields if f['type'] != 'explanation']
    body = '\n'.join(lines); subject = 'Contact Information submission: ' + form['name']
    notification = {'id': 'form-incoming-' + submission_id, 'subject': subject, 'body': body,
                    'from': {'name': 'Contact form visitor', 'email': address}}
    if send_mail is None: raise ContactFormError('Email service is unavailable', 502)
    try: delivered = send_mail(copy.deepcopy(notification))
    except Exception as exc: raise ContactFormError('Your message could not be delivered. Please try again.', 502) from exc
    if not isinstance(delivered, dict) or delivered.get('email_id') != notification['id'] or not isinstance(delivered.get('thread_id'), str) or not delivered['thread_id'].strip():
        raise ContactFormError('Email service did not confirm delivery', 502)
    message = {'id': 'MSG-' + uuid.uuid4().hex[:16], 'kind': 'incoming', 'folder': 'inbox',
               'sender': name, 'sender_email': address, 'client_id': contact['id'],
               'project_id': None, 'subject': subject, 'body': body, 'created_at': stamp,
               'read': False, 'thread_id': delivered['thread_id'],
               'source_email_id': delivered['email_id'], 'contact_form_submission_id': submission_id,
               'to': [{'email': destination}]}
    work.setdefault('messages', []).append(message)
    result = {'accepted': True, 'submission_id': submission_id,
              'after_submit': copy.deepcopy(form['settings']['after_submit'])}
    work.setdefault('contact_form_submissions', []).append({
        'id': submission_id, 'form_id': form['id'], 'form_revision': form['revision'],
        'client_id': contact['id'], 'message_id': message['id'], 'answers': answers,
        'answers_sha256': digest, 'created_at': stamp, 'request_id': request_id,
        'public_result': result, 'native_mail_id': delivered['email_id']})
    state.clear(); state.update(work)
    return copy.deepcopy(result)
