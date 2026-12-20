"""Pure Client Gallery helpers. Adapter verifies gallery password and signed visitor cookie.
An email registration is not email verification. Lists belong to random visitor_id,
never to an email lookup. Adapter alone grants client_exclusive after client password.
Source: help.pixieset.com 115003594152, 115002974792, 115003008091.
"""
from __future__ import annotations
import copy
import datetime as dt
from pathlib import Path
import re
import secrets
import uuid


class ClientGalleryError(ValueError):
    def __init__(self, message, status_code=400, **details):
        super().__init__(message)
        self.message, self.status_code, self.details = message, status_code, details


SUPPORTED = frozenset({'favorite.list.create', 'favorite.toggle', 'favorite.note', 'favorite.submit', 'photo.privacy', 'comment.create'})
SIZE_WIDTHS = {'original': None, 'high_resolution': 3600, 'web_size': 2048, '3600': 3600, '2048': 2048, '1024': 1024, '640': 640}


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def text(value, label='Value', required=False, limit=2000):
    if not isinstance(value, str): raise ClientGalleryError(label + ' must be text')
    value = value.strip()
    if required and not value: raise ClientGalleryError(label + ' is required')
    if len(value) > limit or re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f]', value): raise ClientGalleryError(label + ' is invalid')
    return value


def email(value):
    value = text(value, 'Email', True, 254).casefold()
    if not re.fullmatch(r'[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+', value): raise ClientGalleryError('Enter a valid email address')
    return value


def valid_visitor_id(value):
    return isinstance(value, str) and bool(re.fullmatch(r'[A-Za-z0-9_-]{24,160}', value))


def gallery(state, gid):
    row = next((g for g in state.get('galleries', []) if g.get('id') == gid), None)
    if row is None or row.get('deleted') or row.get('status') != 'published': raise ClientGalleryError('Collection is not published', 404)
    return row


def visitor(state, gid, visitor_id):
    if not valid_visitor_id(visitor_id): return None
    return next((v for v in state.get('gallery_visitors', []) if v.get('id') == visitor_id and v.get('gallery_id') == gid), None)


def exclusive(g, capability):
    return bool(capability and g.get('client_exclusive_enabled'))


def registration_required(state, gid, visitor_id):
    g = gallery(state, gid)
    return bool(g.get('email_registration') and not visitor(state, gid, visitor_id))


def _visible(state, g, visitor_id, capability):
    if g.get('email_registration') and not visitor(state, g['id'], visitor_id): return []
    is_exclusive = exclusive(g, capability)
    private_sets = set(g.get('client_only_set_ids', g.get('client_only_sets', [])))
    private_sets.update(s['id'] for s in g.get('sets', []) if s.get('client_only'))
    return [copy.deepcopy(a) for a in state.get('assets', []) if a.get('gallery_id') == g['id'] and
            not a.get('deleted') and not a.get('deleted_at') and not a.get('private') and
            (is_exclusive or not a.get('client_private') and a.get('set_id') not in private_sets)]


def visible_assets(state, gallery_id, *, visitor_id=None, client_exclusive=False):
    """Internal source records ONLY for adapter rendering; never jsonify this result directly."""
    return _visible(state, gallery(state, gallery_id), visitor_id, client_exclusive)


def download_policy(g):
    saved = g.get('download_settings') or {}
    result = {'gallery_enabled': bool(g.get('download_enabled')), 'single_enabled': bool(g.get('download_enabled')),
              'single_pin_required': bool(g.get('download_pin')), 'email_tracking': False,
              'single_size': None, 'limit': 0, 'favorites_only': bool(g.get('download_favorites_only', False))}
    result.update({k: copy.deepcopy(v) for k, v in saved.items() if k in result})
    if 'limit' not in saved and g.get('download_limit'): result['limit'] = g['download_limit']
    if result['limit']:
        result['gallery_enabled'] = False
    # Retained advanced settings never override the owner master switch.
    if not g.get('download_enabled'):
        result['gallery_enabled'] = False
        result['single_enabled'] = False
    return result


def _safe_lists(state, gid, visitor_id, visible_ids):
    output = []
    for row in state.get('gallery_favorite_lists', []):
        if row.get('gallery_id') != gid or row.get('visitor_id') != visitor_id: continue
        item = {k: copy.deepcopy(row[k]) for k in ['id', 'name', 'submitted_at', 'limit', 'preset_id', 'required'] if k in row}
        item['asset_ids'] = [a for a in row.get('asset_ids', []) if a in visible_ids]
        item['notes'] = {aid: note for aid, note in row.get('notes', {}).items() if aid in item['asset_ids']}
        output.append(item)
    return output


def safe_gallery(state, gallery_id, *, visitor_id=None, client_exclusive=False):
    """Customer DTO allowlists: no passwords, owner/source paths, invoices or other visitors."""
    g = gallery(state, gallery_id); person = visitor(state, gallery_id, visitor_id)
    is_exclusive = exclusive(g, client_exclusive)
    photos = _visible(state, g, visitor_id, is_exclusive); ids = {a['id'] for a in photos}
    lists = _safe_lists(state, gallery_id, visitor_id, ids) if person else []
    favorites = {aid for row in lists for aid in row['asset_ids']}
    result = {k: copy.deepcopy(g[k]) for k in ['id', 'title', 'description', 'cover_asset_id', 'date', 'design', 'favorite_enabled'] if k in g}
    result.setdefault('favorite_enabled', True)
    if result.get('cover_asset_id') not in ids: result['cover_asset_id'] = photos[0]['id'] if photos else None
    result['studio_name'] = state.get('gallery_settings', {}).get('studio_name') or state.get('workspace', {}).get('name', 'Photography Studio')
    private_sets = set(g.get('client_only_set_ids', g.get('client_only_sets', [])))
    result['sets'] = [{k: copy.deepcopy(s[k]) for k in ['id', 'name', 'description'] if k in s} for s in g.get('sets', []) if is_exclusive or not s.get('client_only') and s.get('id') not in private_sets]
    result['assets'] = []
    for a in photos:
        item = {k: a.get(k) for k in ['id', 'filename', 'width', 'height', 'set_id', 'sort_order']}
        route = '/api/client/galleries/' + gallery_id + '/photos/' + a['id'] + '/preview'
        item.update(url=route, thumbnail=route, favorite=a['id'] in favorites,
                    client_private=bool(a.get('client_private')) if is_exclusive else False)
        # Owner notes and arbitrary incoming comments never become public by accident.
        visitor_address=str((person or {}).get('email','')).casefold()
        item['comments'] = [{k: c.get(k) for k in ['id', 'author', 'body', 'at', 'reply_to_id']} for c in a.get('comments', [])
            if c.get('visibility') == 'public' or c.get('visibility') == 'client' and
            (is_exclusive or visitor_id and c.get('visitor_id')==visitor_id)]
        result['assets'].append(item)
    result['favorite_notes_enabled'] = bool(g.get('favorite_notes_enabled', True))
    result['preset_favorite_lists'] = [{k: copy.deepcopy(x[k]) for k in ['id', 'name', 'limit', 'required'] if k in x} for x in g.get('preset_favorite_lists', [])]
    result['favorite_lists'] = lists
    result['visitor'] = {'email': person.get('email', '') if person else '', 'registered': bool(person), 'client_exclusive': is_exclusive}
    result['email_registration'] = bool(g.get('email_registration'))
    result['registration_required'] = bool(g.get('email_registration') and not person)
    result['client_exclusive_enabled'] = bool(g.get('client_exclusive_enabled'))
    result['allow_client_private'] = bool(g.get('allow_client_private'))
    result['comments_enabled'] = g.get('comments_enabled', True) is not False
    result['download_settings'] = download_policy(g)
    used = {x['asset_id'] for x in state.get('gallery_download_history', []) if x.get('gallery_id') == gallery_id}
    limit = result['download_settings'].get('limit')
    result['download_settings']['remaining'] = max(0, limit - len(used)) if isinstance(limit, int) and not isinstance(limit, bool) and limit > 0 else None
    result['download_sizes'] = copy.deepcopy(g.get('download_sizes', ['original', '2048']))
    result['download_pin_required'] = bool(g.get('download_pin'))
    # Invite the PIN/email flow; check_download still authorizes every request.
    # Limited collections can permit singles while forbidding the collection ZIP.
    available = result['download_settings']['remaining'] != 0
    result['single_download_allowed'] = bool(result['download_settings']['single_enabled'] and available)
    result['gallery_download_allowed'] = bool(result['download_settings']['gallery_enabled'] and available)
    result['download_allowed'] = result['single_download_allowed'] or result['gallery_download_allowed']
    result['blocked_reason'] = '' if result['download_allowed'] else ('Photo download limit reached.' if not available else 'Photo downloads are not enabled.')
    return result


def register_visitor(state, gallery_id, email_address, *, visitor_id, client_exclusive=False, marketing_opt_in=False):
    """Root generates the random ID; email registration does not authenticate an existing email."""
    g = gallery(state, gallery_id)
    if not valid_visitor_id(visitor_id): raise ClientGalleryError('A signed visitor session is required', 403)
    if not isinstance(marketing_opt_in, bool) or not isinstance(client_exclusive, bool): raise ClientGalleryError('Invalid session options')
    if not email_address:
        # An exclusive-password-only session lives solely in the signed HTTP cookie.
        return {'visitor': {'email': '', 'registered': False, 'client_exclusive': exclusive(g, client_exclusive)}}
    address = email(email_address); work = copy.deepcopy(state)
    row = visitor(work, gallery_id, visitor_id)
    if row is None:
        row = {'id': visitor_id, 'gallery_id': gallery_id, 'email': address, 'registered_at': now(), 'marketing_opt_in': marketing_opt_in}
        work.setdefault('gallery_visitors', []).append(row)
    else:
        row.update(email=address, marketing_opt_in=marketing_opt_in, updated_at=now())
    # Never look up or inherit a different visitor's lists just because emails match.
    for preset in g.get('preset_favorite_lists', []):
        if any(x.get('gallery_id') == gallery_id and x.get('visitor_id') == visitor_id and x.get('preset_id') == preset.get('id') for x in work.get('gallery_favorite_lists', [])): continue
        limit = preset.get('limit')
        if limit is not None and (isinstance(limit, bool) or not isinstance(limit, int) or limit < 1): raise ClientGalleryError('Invalid preset selection limit')
        work.setdefault('gallery_favorite_lists', []).append({'id': uuid.uuid4().hex, 'gallery_id': gallery_id, 'visitor_id': visitor_id,
            'preset_id': preset['id'], 'name': preset['name'], 'limit': limit, 'required': bool(preset.get('required')),
            'asset_ids': [], 'notes': {}, 'created_at': now()})
    state.clear(); state.update(work)
    return {'visitor': {'email': address, 'registered': True, 'client_exclusive': exclusive(g, client_exclusive)}}


def _owned_list(state, gid, visitor_id, list_id):
    row = next((x for x in state.get('gallery_favorite_lists', []) if x.get('id') == list_id and x.get('gallery_id') == gid and x.get('visitor_id') == visitor_id), None)
    if row is None: raise ClientGalleryError('Favorite list not found', 404)
    return row


def _deliver(message, sender):
    try: result = sender(copy.deepcopy(message))
    except Exception as exc: raise ClientGalleryError('The selection notification could not be sent', 502) from exc
    if not isinstance(result, dict) or result.get('error') or not isinstance(result.get('mail'), dict):
        raise ClientGalleryError('The mail service did not confirm the selection notification', 502)


def _handle(state, gallery_id, kind, payload, *, visitor_id, client_exclusive=False, send_mail=None, owner_email=None):
    if kind not in SUPPORTED or not isinstance(payload, dict): raise ClientGalleryError('Unsupported gallery action')
    work = copy.deepcopy(state); g = gallery(work, gallery_id)
    if not valid_visitor_id(visitor_id): raise ClientGalleryError('A signed visitor session is required', 403)
    visible = {a['id']: a for a in _visible(work, g, visitor_id, client_exclusive)}
    result = {}
    if kind == 'comment.create':
        if set(payload) - {'type', 'asset_id', 'body'}: raise ClientGalleryError('Unsupported comment fields')
        if g.get('comments_enabled', True) is False: raise ClientGalleryError('Comments are disabled', 403)
        person = visitor(work, gallery_id, visitor_id)
        if not person or not person.get('email'): raise ClientGalleryError('Register your email to comment', 403)
        if payload.get('asset_id') not in visible: raise ClientGalleryError('Photo is not visible', 404)
        target = next(a for a in work['assets'] if a['id'] == payload['asset_id'])
        row = {'id': uuid.uuid4().hex, 'author': person['email'], 'body': text(payload.get('body'), 'Comment', True, 4000), 'at': now(),
               'visibility': 'client', 'visitor_id': visitor_id, 'visitor_email': person['email']}
        target.setdefault('comments', []).append(row)
        result = {'comment': copy.deepcopy(row)}
    elif kind == 'photo.privacy':
        if set(payload) - {'type', 'asset_id', 'private'}: raise ClientGalleryError('Unsupported privacy fields')
        if not exclusive(g, client_exclusive) or not g.get('allow_client_private'): raise ClientGalleryError('Client private photos are not enabled for this session', 403)
        if not isinstance(payload.get('private'), bool): raise ClientGalleryError('Private must be true or false')
        if payload.get('asset_id') not in visible: raise ClientGalleryError('Photo not available', 404)
        target = next(a for a in work['assets'] if a['id'] == payload['asset_id'])
        target['client_private'] = payload['private']; result = {'asset_id': target['id'], 'client_private': target['client_private']}
    else:
        person = visitor(work, gallery_id, visitor_id)
        if not person: raise ClientGalleryError('Register your email before saving favorites', 403)
        if not g.get('favorite_enabled', True): raise ClientGalleryError('Favorites are not enabled', 403)
        if kind == 'favorite.list.create':
            if set(payload) - {'type', 'name'}: raise ClientGalleryError('Unsupported favorite list fields')
            name = text(payload.get('name'), 'List name', True, 100)
            own = [x for x in work.get('gallery_favorite_lists', []) if x.get('gallery_id') == gallery_id and x.get('visitor_id') == visitor_id]
            if any(x['name'].casefold() == name.casefold() for x in own): raise ClientGalleryError('A list with that name already exists', 409)
            if len(own) >= 30: raise ClientGalleryError('Use up to 30 favorite lists', 409)
            row = {'id': uuid.uuid4().hex, 'gallery_id': gallery_id, 'visitor_id': visitor_id, 'name': name, 'asset_ids': [], 'notes': {}, 'created_at': now()}
            work.setdefault('gallery_favorite_lists', []).append(row)
        else:
            row = _owned_list(work, gallery_id, visitor_id, payload.get('list_id'))
            if kind == 'favorite.submit':
                if set(payload) - {'type', 'list_id'}: raise ClientGalleryError('Unsupported submit fields')
                if any(a not in visible for a in row.get('asset_ids', [])): raise ClientGalleryError('A selected photo is no longer available', 409)
                if row.get('required') and not row.get('asset_ids'): raise ClientGalleryError('Select photos before submitting this required list', 409)
                if row.get('limit') and len(row['asset_ids']) > row['limit']: raise ClientGalleryError('Selection limit exceeded', 409)
                notified = False
                if send_mail is not None:
                    recipient = owner_email or work.get('studio_settings', {}).get('contact_email') or work.get('gallery_settings', {}).get('contact_email')
                    if not recipient: raise ClientGalleryError('Studio notification email is not configured', 502)
                    message = {'to': email(recipient), 'subject': 'Favorite selections: ' + g.get('title', gallery_id),
                        'body': person['email'] + ' submitted ' + row['name'] + ' (' + str(len(row['asset_ids'])) + ' photos).\n' +
                            '\n'.join(visible[aid].get('filename', aid) + (': ' + row.get('notes', {}).get(aid, '') if row.get('notes', {}).get(aid) else '') for aid in row['asset_ids'])}
                    _deliver(message, send_mail); notified = True
                row['submitted_at'] = now(); result = {'submitted': True, 'notification_sent': notified}
            else:
                if set(payload) - {'type', 'list_id', 'asset_id', 'selected', 'note'}: raise ClientGalleryError('Unsupported favorite action fields')
                aid = payload.get('asset_id')
                if aid not in visible: raise ClientGalleryError('Photo not available', 404)
                if kind == 'favorite.toggle':
                    selected = payload.get('selected')
                    if not isinstance(selected, bool): raise ClientGalleryError('Selected must be true or false')
                    if selected and aid not in row['asset_ids']:
                        if row.get('limit') and len(row['asset_ids']) >= row['limit']: raise ClientGalleryError('Selection limit reached', 409)
                        row['asset_ids'].append(aid)
                    elif not selected and aid in row['asset_ids']:
                        row['asset_ids'].remove(aid); row.get('notes', {}).pop(aid, None)
                else:
                    if not g.get('favorite_notes_enabled', True): raise ClientGalleryError('Favorite notes are disabled', 403)
                    if aid not in row['asset_ids']: raise ClientGalleryError('Favorite this photo before adding a note', 409)
                    row.setdefault('notes', {})[aid] = text(payload.get('note'), 'Note', limit=4000)
                row.pop('submitted_at', None)
        result = {**result, 'favorite_list': next(x for x in _safe_lists(work, gallery_id, visitor_id, set(visible)) if x['id'] == row['id'])}
    state.clear(); state.update(work)
    return copy.deepcopy(result)


def check_download(state, gallery_id, *, visitor_id=None, client_exclusive=False, asset_id=None, collection=True, pin='', size=None, email_address='', set_id=None, list_id=None):
    """Read-only eligibility. Adapter calls record_download only AFTER building a successful file."""
    g = gallery(state, gallery_id); policy = download_policy(g)
    if registration_required(state, gallery_id, visitor_id): raise ClientGalleryError('Email registration is required', 403)
    if not policy['gallery_enabled' if collection else 'single_enabled']: raise ClientGalleryError('This download is not enabled', 403)
    if collection and policy.get('limit'): raise ClientGalleryError('Download individual photos within the remaining limit', 403)
    expected_pin = g.get('download_pin', '')
    if expected_pin and (collection or policy['single_pin_required']) and not secrets.compare_digest(str(expected_pin), str(pin)):
        raise ClientGalleryError('Download PIN required', 403)
    if not collection and policy['single_pin_required'] and not expected_pin: raise ClientGalleryError('Download PIN is not configured', 403)
    person = visitor(state, gallery_id, visitor_id)
    if policy['email_tracking'] or policy.get('limit'):
        email(email_address or (person or {}).get('email', ''))
    selected_size = size or (policy['single_size'] if not collection else None) or 'original'
    choices = g.get('download_sizes', ['original', '2048'])
    if selected_size not in SIZE_WIDTHS: raise ClientGalleryError('Unknown download size')
    if not isinstance(choices, list) or selected_size not in choices: raise ClientGalleryError('This download size is not enabled', 403)
    if not collection and policy['single_size'] and selected_size != policy['single_size']: raise ClientGalleryError('Choose the enabled single-photo size', 403)
    photos = _visible(state, g, visitor_id, client_exclusive)
    if set_id is not None:
        if set_id not in {s['id'] for s in g.get('sets', [])}: raise ClientGalleryError('Set not found', 404)
        photos = [a for a in photos if a.get('set_id') == set_id]
    if policy['favorites_only'] or list_id is not None:
        own = _safe_lists(state, gallery_id, visitor_id, {a['id'] for a in photos}) if person else []
        if list_id is not None:
            own=[row for row in own if row['id']==list_id]
            if not own: raise ClientGalleryError('Favorite list not found', 404)
        chosen = {aid for row in own for aid in row['asset_ids']}; photos = [a for a in photos if a['id'] in chosen]
    if not collection:
        photos = [a for a in photos if a['id'] == asset_id]
    if not photos: raise ClientGalleryError('No downloadable photos are available', 404 if asset_id else 409)
    downloaded = {x['asset_id'] for x in state.get('gallery_download_history', []) if x.get('gallery_id') == gallery_id}
    limit = policy.get('limit')
    if limit and (isinstance(limit, bool) or not isinstance(limit, int) or limit < 1): raise ClientGalleryError('Invalid photo download limit')
    if limit and len(downloaded | {a['id'] for a in photos}) > limit: raise ClientGalleryError('The photo download limit has been reached', 403)
    return {'assets': photos, 'size': selected_size, 'width': SIZE_WIDTHS[selected_size], 'settings': policy,
            'remaining': max(0, limit - len(downloaded)) if limit else None}


def collection_zip_member(asset, path, set_names, used, *, web_jpeg=False):
    """Reserve the archive path for a visible collection photo."""
    set_name = set_names.get(asset.get('set_id'), 'Photographs')
    folder = re.sub(r'[^A-Za-z0-9 _.-]+', '_', set_name).strip(' .') or 'Photographs'
    filename = Path(asset.get('filename') or path.name).name.replace('\\', '_')
    if filename in {'', '.', '..'}:
        filename = asset['id'] + path.suffix
    if web_jpeg:
        filename = Path(filename).stem + '.jpg'
    member = f'{folder}/{filename}'
    if member in used:
        filepart = Path(filename)
        member = f"{folder}/{filepart.stem}-{asset['id'][:12]}{filepart.suffix}"
    if member in used:
        raise ClientGalleryError('Photograph names are ambiguous', 409)
    used.add(member)
    return folder, member


def record_download(state, gallery_id, asset_ids, *, visitor_id=None, client_exclusive=False, pin='', size=None, email_address='', list_id=None):
    """Trusted adapter commit after successful single-photo render; never an exposed client action."""
    if not isinstance(asset_ids, list) or len(asset_ids) != 1: raise ClientGalleryError('Record one completed photo download')
    checked = check_download(state, gallery_id, visitor_id=visitor_id, client_exclusive=client_exclusive,
        asset_id=asset_ids[0], collection=False, pin=pin, size=size, email_address=email_address, list_id=list_id)
    work = copy.deepcopy(state)
    # Re-downloading the same photo does not consume another distinct-photo selection.
    if not any(x.get('gallery_id') == gallery_id and x.get('asset_id') == asset_ids[0] for x in work.get('gallery_download_history', [])):
        work.setdefault('gallery_download_history', []).append({'gallery_id': gallery_id, 'asset_id': asset_ids[0], 'visitor_id': visitor_id,
                                                               'email': email_address or (visitor(state, gallery_id, visitor_id) or {}).get('email', ''), 'at': now()})
    state.clear(); state.update(work)
    return {'recorded': True}


def handle(state, gallery_id, kind, payload, *, visitor_id, client_exclusive=False, send_mail=None, owner_email=None):
    try:
        return _handle(state, gallery_id, kind, payload, visitor_id=visitor_id, client_exclusive=client_exclusive, send_mail=send_mail, owner_email=owner_email)
    except ClientGalleryError:
        raise
    except (TypeError, ValueError, KeyError) as exc:
        raise ClientGalleryError('Invalid gallery action fields') from exc
