"""Pure owner-selected delivery snapshots, independent of client download gates.

Adapters supply trusted filesystem snapshots/capability URLs and persist create
and claim before external mock-mail work. This module never reads files, sends
mail, opens services, or rolls back a delivery because its notification failed.
"""
from __future__ import annotations

import copy
import datetime as dt
import hashlib
import html
import json
import re
import secrets
from urllib.parse import urlsplit
import uuid

SUPPORTED = frozenset({'gallery.delivery.create', 'gallery.delivery.update'})


class DeliveryError(ValueError):
    def __init__(self, message, status_code=400):
        super().__init__(message)
        self.status_code = status_code


def _now(value=None):
    value = value or dt.datetime.now(dt.timezone.utc)
    if not isinstance(value, dt.datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise DeliveryError('Use an aware current time')
    return value.astimezone(dt.timezone.utc).isoformat().replace('+00:00', 'Z')


def _text(value, label, *, required=False, maximum=20000):
    if not isinstance(value, str) or len(value) > maximum or (required and not value.strip()):
        raise DeliveryError('Invalid '+label)
    return value.strip()


def _recipients(value):
    if value in (None, ''):
        return []
    rows = value.split(',') if isinstance(value, str) else value
    if not isinstance(rows, list) or len(rows) > 20:
        raise DeliveryError('Use at most twenty recipients')
    result = []
    for row in rows:
        address = _text(row, 'recipient', required=True, maximum=254).casefold()
        if not re.fullmatch(r'[^@\s,<>]+@[^@\s,<>]+\.[^@\s,<>]+', address):
            raise DeliveryError('Enter a valid recipient email')
        if address not in result:
            result.append(address)
    return result


def _one(rows, identifier, label):
    hits = [row for row in rows if isinstance(row, dict) and row.get('id') == identifier]
    if len(hits) != 1:
        raise DeliveryError(label+' not found or ambiguous', 404)
    return hits[0]


def _delivery(state, delivery_id):
    return _one(state.get('gallery_deliveries', []), delivery_id, 'Delivery')


def _snapshot(selected, callback):
    rows = callback(copy.deepcopy(selected))
    if not isinstance(rows, list) or len(rows) != len(selected):
        raise DeliveryError('Trusted snapshot is incomplete', 409)
    indexed = {}
    for item in rows:
        if not isinstance(item, dict) or item.get('asset_id') in indexed:
            raise DeliveryError('Trusted snapshot is ambiguous', 409)
        aid = item.get('asset_id')
        path, filename, digest = item.get('path'), item.get('filename'), item.get('sha256')
        if not isinstance(aid, str) or not isinstance(path, str) or not path or len(path) > 4096:
            raise DeliveryError('Trusted snapshot path is missing', 409)
        if (not isinstance(filename, str) or not filename or filename in {'.', '..'}
                or '/' in filename or '\\' in filename or '\x00' in filename):
            raise DeliveryError('Trusted snapshot filename is unsafe', 409)
        if not isinstance(digest, str) or not re.fullmatch(r'[a-fA-F0-9]{64}', digest):
            raise DeliveryError('Trusted snapshot SHA256 is missing', 409)
        for key in ('width', 'height'):
            if not isinstance(item.get(key), int) or isinstance(item[key], bool) or item[key] <= 0:
                raise DeliveryError('Trusted snapshot dimensions are invalid', 409)
        indexed[aid] = {key: copy.deepcopy(item.get(key)) for key in
                        ('asset_id', 'path', 'filename', 'sha256', 'width', 'height', 'set_id')}
        indexed[aid]['sha256'] = digest.lower()
        if 'watermark_snapshot' in item:
            watermark = item['watermark_snapshot']
            if watermark is not None and not isinstance(watermark, dict):
                raise DeliveryError('Trusted watermark snapshot must be an object', 409)
            try:
                json.dumps(watermark, allow_nan=False)
            except (TypeError, ValueError) as exc:
                raise DeliveryError('Trusted watermark snapshot is not serializable', 409) from exc
            indexed[aid]['watermark_snapshot'] = copy.deepcopy(watermark)
        if item.get('format') is not None:
            indexed[aid]['format'] = _text(item['format'], 'trusted format', required=True, maximum=20)
    if set(indexed) != {row['id'] for row in selected}:
        raise DeliveryError('Trusted snapshot belongs to another selection', 409)
    result = []
    for asset in selected:
        item = indexed[asset['id']]
        if item['set_id'] != asset.get('set_id'):
            raise DeliveryError('Trusted snapshot set does not match the source', 409)
        result.append(item)
    return result


def create_delivery(state, payload, *, snapshot_assets, download_url, now=None):
    if not isinstance(payload, dict) or set(payload)-{'type', 'gallery_id', 'list_id', 'asset_ids', 'name', 'to', 'subject', 'body', 'size', 'delivery_type', 'download_enabled'}:
        raise DeliveryError('Unsupported delivery fields')
    if 'gallery_deliveries' in state and not isinstance(state['gallery_deliveries'], list):
        raise DeliveryError('Delivery store is invalid', 409)
    gallery = _one(state.get('galleries', []), payload.get('gallery_id'), 'Collection')
    if gallery.get('deleted') or gallery.get('deleted_at'):
        raise DeliveryError('Collection is deleted', 404)
    list_id, ids = payload.get('list_id'), payload.get('asset_ids')
    if (list_id is not None) == (ids is not None):
        raise DeliveryError('Choose a favorite list or selected photographs')
    if list_id is not None:
        lists = [x for x in state.get('gallery_favorite_lists', []) if x.get('gallery_id') == gallery['id']]
        favorite = _one(lists, list_id, 'Favorite list')
        ids = favorite.get('asset_ids')
    if not isinstance(ids, list) or not ids or any(not isinstance(a, str) or not a for a in ids):
        raise DeliveryError('Choose at least one photograph')
    ids = list(dict.fromkeys(ids))
    selected = []
    for aid in ids:
        asset = _one(state.get('assets', []), aid, 'Photograph')
        if asset.get('gallery_id') != gallery['id'] or asset.get('deleted') or asset.get('deleted_at'):
            raise DeliveryError('Photograph is not a current upload in this collection', 409)
        selected.append(asset)
    recipients = _recipients(payload.get('to'))
    name = _text(payload.get('name', (gallery.get('title') or gallery.get('name') or 'Selected photographs')), 'delivery name', required=True, maximum=200)
    subject = _text(payload.get('subject', 'Your selected photographs'), 'subject', required=True, maximum=300)
    if '\r' in subject or '\n' in subject:
        raise DeliveryError('Subject must be a single line')
    body = _text(payload.get('body', 'Your selected photographs are ready.'), 'message')
    delivery_type = payload.get('delivery_type', 'download')
    if not isinstance(delivery_type, str) or delivery_type not in {'download', 'quick_share'}:
        raise DeliveryError('Choose a delivery type')
    enabled = payload.get('download_enabled', delivery_type == 'download')
    if not isinstance(enabled, bool) or (delivery_type == 'download' and not enabled):
        raise DeliveryError('Download deliveries require downloads enabled')
    size = payload.get('size', 'original')
    if not isinstance(size, str) or size not in {'original', '3600', '2048', '1024', '640'}:
        raise DeliveryError('Choose an available download size')
    frozen = _snapshot(selected, snapshot_assets)
    row = {'id': 'DLV-'+uuid.uuid4().hex, 'gallery_id': gallery['id'],
           'project_id': gallery.get('project_id'), 'list_id': list_id, 'name': name,
           'status': 'ready', 'created_at': _now(now), 'assets': frozen, 'size': size,
           'delivery_type': delivery_type, 'download_enabled': enabled, 'revoked': False,
           'to': recipients, 'subject': subject, 'body': body,
           'send_status': 'pending' if recipients else 'not_requested', 'send_attempts': []}
    url = download_url(copy.deepcopy(row))
    if not isinstance(url, str) or '\r' in url or '\n' in url:
        raise DeliveryError('Trusted download URL is invalid', 409)
    parsed = urlsplit(url)
    if parsed.scheme not in {'http', 'https'} or not parsed.netloc or parsed.username or parsed.password:
        raise DeliveryError('Trusted download URL must be absolute', 409)
    row['client_url'] = url
    if url not in body:
        row['body'] = body+'\n\n'+url
    state.setdefault('gallery_deliveries', []).append(row)
    return {'delivery': copy.deepcopy(row)}


def handle(state, kind, payload, *, snapshot_assets, download_url, now=None):
    if kind not in SUPPORTED:
        raise DeliveryError('Unsupported delivery action')
    if kind == 'gallery.delivery.update':
        return update_delivery(state, payload, now=now)
    return create_delivery(state, payload, snapshot_assets=snapshot_assets, download_url=download_url, now=now)


def update_delivery(state, payload, *, now=None):
    if not isinstance(payload, dict) or set(payload)-{'type', 'delivery_id', 'changes'}:
        raise DeliveryError('Unsupported delivery update fields')
    row = _delivery(state, payload.get('delivery_id'))
    if row.get('delivery_type', 'download') != 'quick_share':
        raise DeliveryError('Only quick-share links support these settings', 409)
    changes = payload.get('changes')
    if not isinstance(changes, dict) or not changes or set(changes)-{'download_enabled', 'revoked'} or any(not isinstance(v, bool) for v in changes.values()):
        raise DeliveryError('Use boolean quick-share download/revoke settings')
    if row.get('revoked'):
        if changes == {'revoked': True}:
            return {'delivery': copy.deepcopy(row)}
        raise DeliveryError('A revoked link cannot be restored or changed', 409)
    at = _now(now)
    if 'download_enabled' in changes:
        row['download_enabled'] = changes['download_enabled']
    if changes.get('revoked'):
        row.update(revoked=True, revoked_at=at, status='revoked')
        if row.get('send_status') == 'pending':
            row['send_status'] = 'cancelled'
    row['updated_at'] = at
    return {'delivery': copy.deepcopy(row)}


def claim_delivery_send(state, delivery_id, now=None):
    row = _delivery(state, delivery_id)
    if row.get('revoked'):
        raise DeliveryError('A revoked delivery cannot be sent', 409)
    if row.get('send_status') != 'pending' or not row.get('to'):
        raise DeliveryError('Delivery notification cannot be automatically retried', 409)
    token = secrets.token_urlsafe(24)
    at = _now(now)
    row.update(send_status='sending', send_claim_token=token)
    row.setdefault('send_attempts', []).append({'claim_token': token, 'claimed_at': at, 'status': 'sending'})
    return {'delivery_id': row['id'], 'claim_token': token, 'to': copy.deepcopy(row['to']),
            'subject': row['subject'], 'body': row['body'], 'client_url': row['client_url']}


def _mail_ok(mail, recipient, delivery):
    if not isinstance(mail, dict) or not isinstance(mail.get('id'), str) or not mail['id'] or mail.get('folder') != 'sent':
        return False
    def addresses(value):
        value = value if isinstance(value, list) else [value] if value else []
        return [str(x.get('email', '') if isinstance(x, dict) else x).strip().casefold() for x in value]
    return (addresses(mail.get('to')) == [recipient] and not addresses(mail.get('cc'))
            and not addresses(mail.get('bcc')) and mail.get('subject') == delivery['subject']
            and delivery['client_url'] in html.unescape(str(mail.get('body', ''))))


def complete_delivery_send(state, delivery_id, recipient_results, *, claim_token, now=None):
    row = _delivery(state, delivery_id)
    if row.get('send_claim_token') != claim_token:
        raise DeliveryError('Delivery claim does not match', 409)
    try:
        digest = hashlib.sha256(json.dumps(recipient_results, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode()).hexdigest()
    except (TypeError, ValueError) as exc:
        raise DeliveryError('Invalid native receipt results') from exc
    if row.get('completion_sha256'):
        if row['completion_sha256'] == digest:
            return {'delivery': copy.deepcopy(row)}
        raise DeliveryError('Completed delivery notification cannot be overwritten', 409)
    if row.get('send_status') != 'sending':
        raise DeliveryError('Delivery notification is not sending', 409)
    rows = recipient_results if isinstance(recipient_results, list) else []
    unexpected = [r for r in rows if not isinstance(r, dict) or str(r.get('to', '')).strip().casefold() not in row['to']]
    receipts, seen_ids = [], set()
    for address in row['to']:
        matches = [r for r in rows if isinstance(r, dict) and str(r.get('to', '')).strip().casefold() == address]
        item = {'to': address, 'status': 'uncertain', 'error': 'No unique confirmed native receipt'}
        if len(matches) == 1:
            result = matches[0]
            mail = result.get('mail')
            if _mail_ok(mail, address, row) and mail['id'] not in seen_ids:
                seen_ids.add(mail['id'])
                item = {'to': address, 'status': 'sent', 'mail_id': mail['id']}
            elif result.get('status') == 'failed' and mail is None:
                item = {'to': address, 'status': 'failed', 'error': str(result.get('error', 'Native send rejected'))[:1000]}
            elif result.get('error'):
                item['error'] = str(result['error'])[:1000]
        receipts.append(item)
    sent = sum(x['status'] == 'sent' for x in receipts)
    uncertain = sum(x['status'] == 'uncertain' for x in receipts)
    status = 'uncertain' if unexpected else 'sent' if sent == len(receipts) else 'uncertain' if uncertain else 'partial' if sent else 'failed'
    completed = _now(now)
    row.update(send_status=status, recipient_results=receipts, sent_count=sent,
               failed_count=sum(x['status'] == 'failed' for x in receipts), uncertain_count=uncertain,
               unexpected_result_count=len(unexpected),
               notification_completed_at=completed, completion_sha256=digest)
    row['send_attempts'][-1].update(status=status, completed_at=completed, recipient_results=copy.deepcopy(receipts))
    return {'delivery': copy.deepcopy(row)}
