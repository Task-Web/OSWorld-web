"""Derived Studio notifications; no fabricated lifecycle events or external I/O.

The adapter owns workspace isolation. Only notification read/dismiss metadata is
mutated here; source messages, signatures, payments and sessions stay untouched.
Existing historical records can be displayed, but an event start date alone is
not evidence that a new booking notification happened.
"""
from __future__ import annotations

import copy
import datetime as dt
import hashlib
import html
from html.parser import HTMLParser
import math


SUPPORTED = frozenset({
    'studio.notification.read', 'studio.notification.dismiss',
    'studio.notification.read_all',
})


class NotificationError(ValueError):
    def __init__(self, message, status_code=400):
        super().__init__(message)
        self.message, self.status_code = message, status_code


class _PlainText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)


def _plain(value, limit=240):
    if not isinstance(value, str):
        return ''
    parser = _PlainText()
    parser.feed(value)
    return ' '.join(html.unescape(' '.join(parser.parts)).split())[:limit]


def _timestamp(value):
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = dt.datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return parsed.astimezone(dt.timezone.utc).isoformat()


def _rows(state, key):
    value = state.get(key, [])
    return [r for r in value if isinstance(r, dict)] if isinstance(value, list) else []


def _active(record):
    return not record.get('deleted')


def _document_rows(state):
    rows = copy.deepcopy(_rows(state, 'documents'))
    ids = {r.get('id') for r in rows}
    for project in _rows(state, 'projects'):
        for kind, prefix in [('contract', 'CON-legacy-'), ('questionnaire', 'QUE-legacy-')]:
            record = project.get(kind)
            identifier = prefix + str(project.get('id', ''))
            if isinstance(record, dict) and identifier not in ids:
                rows.append({**record, 'id': identifier, 'kind': kind,
                             'project_id': project.get('id')})
                ids.add(identifier)
    return rows


def activity_events(state, *, documents=None):
    """Derive real business activities, independent of email and bell preferences.

    The transaction adapter compares this projection before and after a commit;
    displaying historical activities never schedules email delivery.
    """
    projects = {p.get('id'): p for p in _rows(state, 'projects')}
    derived = {}

    def add(kind, identity, at, title, body, target, category, *, read=False):
        timestamp = _timestamp(at)
        if not identity or not timestamp:
            return
        digest = hashlib.sha256((kind + '|' + str(identity)).encode()).hexdigest()[:24]
        identifier = 'SN-' + digest
        derived[identifier] = {
            'id': identifier, 'type': kind, 'title': _plain(title, 180),
            'body': _plain(body), 'timestamp': timestamp,
            'read': read is True, 'target': target, 'category': category,
        }

    for message in _rows(state, 'messages'):
        if not _active(message) or message.get('kind') != 'incoming' or message.get('studio_owner_notification') is True or message.get('studio_source') == 'studio_owner_activity':
            continue
        mid = message.get('id')
        add('message', mid, message.get('created_at') or message.get('received_at'),
            message.get('subject') or 'New client message',
            (message.get('sender') or message.get('sender_email') or 'Client') + ': ' + _plain(message.get('body', '')),
            {'page': 'inbox', 'sub': '', 'id': message.get('thread_id') or mid},
            'client_messages', read=message.get('read') is True)

    docs = documents if isinstance(documents, list) else _document_rows(state)
    for document in docs:
        if not isinstance(document, dict) or not _active(document):
            continue
        kind, status = document.get('kind'), document.get('status')
        if kind == 'contract' and status == 'signed' and document.get('signed_at'):
            at, label, event_type, sub = document['signed_at'], 'Contract signed', 'contract_signed', 'contracts'
        elif kind == 'questionnaire' and (status in {'submitted', 'completed', 'complete'} or document.get('submitted_at')) and document.get('submitted_at'):
            at, label, event_type, sub = document['submitted_at'], 'Questionnaire submitted', 'questionnaire_submitted', 'questionnaires'
        else:
            continue
        did = document.get('id')
        project = projects.get(document.get('project_id'), {})
        add(event_type, str(did) + '|' + str(at) if did else None, at,
            label, document.get('title') or project.get('name') or label,
            {'page': 'documents', 'sub': sub, 'id': did}, 'documents')

    for invoice in _rows(state, 'invoices'):
        if not _active(invoice):
            continue
        for payment in invoice.get('payments') or []:
            if not isinstance(payment, dict) or payment.get('status') not in {'recorded', 'cleared', 'succeeded', 'paid'}:
                continue
            amount = payment.get('amount')
            if isinstance(amount, bool) or not isinstance(amount, (int, float)) or not math.isfinite(amount) or amount <= 0:
                continue
            iid, pid = invoice.get('id'), payment.get('id')
            if not iid or not pid:
                continue
            at = payment.get('recorded_at') or payment.get('at') or payment.get('created_at')
            currency = invoice.get('currency') or 'USD'
            add('payment_received', str(iid) + '|' + str(pid), at,
                'Payment recorded', f"{currency} {amount:.2f} · {invoice.get('number') or iid}",
                {'page': 'payments', 'sub': 'invoices', 'id': iid}, 'payments')

    for event in _rows(state, 'events'):
        if not _active(event) or not event.get('id'):
            continue
        eid, status = event['id'], event.get('status')
        if status in {'awaiting_client', 'tentative'}:
            continue  # Proposals and manual holds are not confirmed booking notifications.
        if status == 'cancelled' and event.get('cancelled_at'):
            event_type, at, label = 'session_cancelled', event['cancelled_at'], 'Session cancelled'
        elif event.get('updated_at') and event.get('updated_at') != event.get('created_at'):
            event_type, at, label = 'session_updated', event['updated_at'], 'Session updated'
        elif event.get('created_at'):
            event_type, at, label = 'session_created', event['created_at'], 'Session booked' if status in {'confirmed', 'scheduled'} else 'Session created'
        else:
            continue
        add(event_type, str(eid) + '|' + str(at), at, label,
            event.get('title') or 'Photography session',
            {'page': 'bookings', 'sub': 'sessions', 'id': eid}, 'sessions')

    return sorted(derived.values(), key=lambda row: (row['timestamp'], row['id']), reverse=True)


def notifications_view(state, *, documents=None):
    """Return the in-app activity feed; email opt-outs do not hide activities."""
    entries = (state.get('studio_notification_state') or {}).get('entries') or {}
    visible = []
    for activity in activity_events(state, documents=documents):
        saved = entries.get(activity['id']) or {}
        if saved.get('dismissed') is True:
            continue
        activity['read'] = saved.get('read', activity['read']) is True
        visible.append(activity)
    return visible


workspace_notifications = notifications_view


def handle(state, kind, payload, *, documents=None):
    """Validate first and atomically change only notification state metadata."""
    if kind not in SUPPORTED:
        raise NotificationError('Unsupported notification action')
    if not isinstance(payload, dict):
        raise NotificationError('Invalid notification action')
    allowed = {'type'} if kind.endswith('read_all') else {'type', 'notification_id', 'read'} if kind.endswith('.read') else {'type', 'notification_id'}
    if set(payload) - allowed or payload.get('type', kind) != kind:
        raise NotificationError('Unsupported notification fields')
    visible = notifications_view(state, documents=documents)
    if kind.endswith('read_all'):
        ids, read = [r['id'] for r in visible], True
    else:
        identifier = payload.get('notification_id')
        if not isinstance(identifier, str) or not any(r['id'] == identifier for r in visible):
            raise NotificationError('Notification not found', 404)
        ids, read = [identifier], payload.get('read', True)
        if not isinstance(read, bool):
            raise NotificationError('Read must be true or false')
    pending = copy.deepcopy(state.get('studio_notification_state') or {})
    entries = pending.setdefault('entries', {})
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    for identifier in ids:
        row = entries.setdefault(identifier, {})
        if kind.endswith('.dismiss'):
            row.update(dismissed=True, dismissed_at=now)
        else:
            row.update(read=read, read_at=now if read else None)
    if ids:
        state['studio_notification_state'] = pending
    result = notifications_view(state, documents=documents)
    return {'notifications': result, 'unread_count': sum(not r['read'] for r in result)}
