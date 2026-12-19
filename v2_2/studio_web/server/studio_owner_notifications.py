"""Owner email outbox from explicit new Studio activity differences.

No I/O and no history discovery occur here. The adapter supplies the real pre- and
post-commit activity projections; initial/read-only loads never enqueue history.
Persist a claim before delivering it outside the workspace lock. An ambiguous
acknowledgement remains uncertain and is never automatically claimed again.
"""
from __future__ import annotations

import copy
import datetime as dt
import hashlib
import html
import json
import re
import secrets
from urllib.parse import quote, urlsplit

KEY = 'studio_owner_notification_outbox'
CATEGORIES = frozenset({'client_messages', 'documents', 'sessions', 'payments'})
NOTIFICATION_KIND = 'studio_owner_activity'


class OwnerNotificationError(ValueError):
    def __init__(self, message, status_code=400):
        super().__init__(message)
        self.status_code = status_code


def _time(value=None):
    if value is None:
        value = dt.datetime.now(dt.timezone.utc)
    if isinstance(value, str):
        try:
            value = dt.datetime.fromisoformat(value.replace('Z', '+00:00'))
        except ValueError as error:
            raise OwnerNotificationError('Use an aware notification timestamp') from error
    if not isinstance(value, dt.datetime) or value.tzinfo is None:
        raise OwnerNotificationError('Use an aware notification timestamp')
    return value.astimezone(dt.timezone.utc).isoformat()


def _rows(state):
    rows = state.get(KEY, [])
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise OwnerNotificationError('Owner notification outbox is invalid', 409)
    return copy.deepcopy(rows)


def _events(events):
    if not isinstance(events, list):
        raise OwnerNotificationError('Supply both actual activity projections')
    result = {}
    for event in events:
        if not isinstance(event, dict) or not isinstance(event.get('id'), str) or not event['id']:
            raise OwnerNotificationError('Activity identifiers are invalid')
        if event['id'] in result:
            raise OwnerNotificationError('Activity identifiers are ambiguous')
        result[event['id']] = copy.deepcopy(event)
    return result


def _email(value):
    if not isinstance(value, str) or not re.fullmatch(r'[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+', value.strip()):
        return None
    return value.strip().casefold()


def _origin(value):
    if not isinstance(value, str) or any(c.isspace() for c in value):
        return None
    try:
        parsed = urlsplit(value)
    except ValueError:
        return None
    if parsed.scheme not in {'http', 'https'} or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment or parsed.path not in {'', '/'}:
        return None
    return value.rstrip('/')


def _entity_url(origin, identity, target):
    if not origin or not isinstance(target, dict):
        return None
    page, sub, identifier = target.get('page'), target.get('sub', ''), target.get('id')
    if not isinstance(page, str) or not isinstance(sub, str):
        return None
    if page == 'inbox':
        parts = ['inbox']
    elif page == 'documents' and sub in {'contracts', 'questionnaires'}:
        parts = [page, sub]
    elif page == 'payments' and sub == 'invoices':
        parts = [page, sub]
    elif page == 'bookings' and sub == 'sessions':
        parts = [page, sub]
    else:
        return None
    if not isinstance(identifier, str) or not identifier:
        return None
    parts.append(quote(identifier, safe=''))
    return origin + '/?cookie=' + quote(identity, safe='') + '#/manager/' + '/'.join(parts)


def _text(value, limit):
    return ' '.join(value.split())[:limit] if isinstance(value, str) else ''


def enqueue_new(state, before_events, after_events, *, owner_email=None, origin, identity, at):
    """Queue only new IDs in a real before/after difference, once per identity.

    Disabled/blocked decisions are remembered so enabling email later cannot
    replay an old event. The existing bell read/dismiss state is not consulted.
    The recipient is resolved from the native account at claim time. The legacy
    owner_email argument is deliberately ignored; client Contact Email is not
    authority for the account owner mailbox.
    """
    if not isinstance(identity, str) or not identity.strip():
        raise OwnerNotificationError('Workspace identity is required')
    now = _time(at)
    before, after = _events(before_events), _events(after_events)
    rows = _rows(state)
    seen = {(row.get('identity'), row.get('event_id')) for row in rows}
    settings = state.get('studio_settings') or {}
    preferences = settings.get('notification_preferences') or {}
    if not isinstance(preferences, dict):
        raise OwnerNotificationError('Owner email preferences are invalid')
    trusted_origin = _origin(origin)
    result = {'queued': 0, 'skipped': 0, 'blocked': 0, 'event_ids': []}
    for event_id, event in after.items():
        if event_id in before or (identity, event_id) in seen:
            continue
        category = event.get('category')
        row = {'event_id': event_id, 'identity': identity, 'category': category,
               'created_at': now, 'event_timestamp': event.get('timestamp'),
               'notification_kind': NOTIFICATION_KIND,
               'idempotency_key': 'studio-owner-' + hashlib.sha256((identity + '|' + event_id).encode()).hexdigest(),
               'target': copy.deepcopy(event.get('target')), 'attempts': []}
        loop = event.get('notification_kind') == NOTIFICATION_KIND or event.get('source_notification_kind') == NOTIFICATION_KIND
        if loop or not isinstance(category, str) or category not in CATEGORIES:
            row.update(status='ignored', reason='Notification messages and unsupported events do not generate owner email.')
            result['skipped'] += 1
        elif preferences.get(category, True) is False:
            row.update(status='disabled', reason='Owner email category was disabled when this event committed.')
            result['skipped'] += 1
        else:
            url = _entity_url(trusted_origin, identity, event.get('target'))
            title, body = _text(event.get('title'), 160), _text(event.get('body'), 3000)
            if not url or not title:
                row.update(status='blocked', reason='A trusted activity link and title are required.')
                result['blocked'] += 1
            else:
                parts = [html.escape(part) for part in (title, body) if part]
                parts.append('<a href="%s">View in Studio Manager</a>' % html.escape(url, quote=True))
                message = {'to': [], 'subject': 'Studio Manager: ' + title, 'bodyFormat': 'html',
                           'body': ''.join('<p>%s</p>' % part for part in parts)}
                row.update(status='pending_recipient', entity_url=url, message=message)
                result['queued'] += 1
        rows.append(row)
        seen.add((identity, event_id))
        result['event_ids'].append(event_id)
    if result['event_ids']:
        state[KEY] = rows
    return result


def claim(state, *, owner_email, identity=None, at=None):
    """Freeze the verified native account recipient, then persist before I/O."""
    address = _email(owner_email)
    if not address:
        return None
    rows = _rows(state)
    row = next((row for row in rows if row.get('status') in {'pending_recipient', 'pending'} and (identity is None or row.get('identity') == identity)), None)
    if row is None:
        return None
    token, now = secrets.token_hex(24), _time(at)
    row.update(status='sending', claim_token=token, claimed_at=now, owner_email=address)
    row['message']['to'] = [{'email': address}]
    row.setdefault('attempts', []).append({'claimed_at': now, 'claim_token': token})
    state[KEY] = rows
    return {key: copy.deepcopy(row[key]) for key in ('event_id', 'identity', 'category', 'claim_token', 'idempotency_key', 'notification_kind', 'owner_email', 'entity_url', 'message')}


def _confirmed(row, receipt):
    if not isinstance(receipt, dict) or receipt.get('email_id') != row['idempotency_key']:
        return None
    return {'id': receipt['email_id'], 'timestamp': receipt.get('timestamp')}


def complete(state, event_id, claim_token, receipt=None, error=None, *, at=None):
    rows = _rows(state)
    row = next((row for row in rows if row.get('event_id') == event_id and row.get('claim_token') == claim_token), None)
    if row is None:
        raise OwnerNotificationError('Owner notification claim was not found', 409)
    try:
        signature = hashlib.sha256(json.dumps({'receipt': receipt, 'error': error}, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()).hexdigest()
    except (TypeError, ValueError) as exc:
        raise OwnerNotificationError('Notification acknowledgement is invalid') from exc
    if row.get('completion_sha256'):
        if row['completion_sha256'] != signature:
            raise OwnerNotificationError('Owner notification already has a different outcome', 409)
        return copy.deepcopy(row)
    if row.get('status') != 'sending':
        raise OwnerNotificationError('Owner notification is not sending', 409)
    confirmation = _confirmed(row, receipt)
    if confirmation and any(other is not row and other.get('identity') == row['identity'] and other.get('native_mail_id') == confirmation['id'] for other in rows):
        confirmation = None
    if confirmation:
        row.update(status='sent', native_mail_id=confirmation['id'], native_timestamp=confirmation['timestamp'])
    elif isinstance(error, dict) and error.get('status') == 'failed':
        row.update(status='failed', reason='Native service explicitly rejected this notification; no automatic retry.')
    else:
        row.update(status='uncertain', reason='Delivery is uncertain. Inspect the owner Inbox before taking any manual action.')
    row.update(completed_at=_time(at), completion_sha256=signature)
    state[KEY] = rows
    return copy.deepcopy(row)


def delivery_status(state):
    """Safe status metadata; claim secrets/message bodies remain in the outbox."""
    fields = {'event_id', 'identity', 'category', 'status', 'reason', 'created_at', 'claimed_at', 'completed_at', 'native_mail_id', 'owner_email'}
    return [{key: copy.deepcopy(value) for key, value in row.items() if key in fields} for row in _rows(state)]
