"""Client Gallery owner operations, separate from customer favourites."""
import copy
import datetime as dt
import hashlib
import io
import re
from PIL import Image
import uuid
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from flask import abort
from werkzeug.exceptions import HTTPException

class PlanRequired(HTTPException):
    code = 402
    description = "A paid gallery plan is required"



SUPPORTED = {
    'gallery.star', 'asset.star', 'workspace.gallery.update',
    'gallery.set.update', 'gallery.set.delete', 'gallery.set.reorder',
    'gallery.assets.remove', 'gallery.assets.copy', 'gallery.assets.move', 'gallery.assets.reorder',
    'gallery.cover', 'gallery.delete', 'gallery.duplicate',
    'gallery.preset.save', 'gallery.preset.delete',
    'gallery.email_template.save', 'gallery.email_template.delete',
}

DEFAULTS = {
    'studio_name': 'Lumen Studios', 'homepage_title': 'Lumen Studios',
    'homepage_description': '', 'contact_email': '',
    'homepage_url': '/client/homepage', 'show_homepage': True,
    'homepage_password': '', 'biography': '',
    'homepage_info': {'biography': True, 'social_links': True,
                      'website': False, 'contact_email': True,
                      'phone_number': True, 'business_address': True},
    'collection_sort_order': 'date_created_desc',
    'watermark_text': 'LUMEN STUDIOS · PROOF',
    'apply_watermark_to_web_downloads': False,
    'watermark_web_downloads': False, 'watermarks': [], 'watermark_images': [],
    'preferences': {'timezone': 'America/Chicago', 'date_format': 'MMM D, YYYY'},
    'presets': [], 'email_templates': [],
    'plan': 'basic', 'branding_assets': [], 'profile_asset_id': '', 'logo_asset_id': '', 'favicon_asset_id': '',
    'remove_branding': False, 'custom_domain': '',
}


def capabilities(state):
    saved = state.get('gallery_settings', {})
    plan = str(saved.get('plan', 'basic')).lower()
    paid = plan in {'basic', 'plus', 'pro', 'ultimate'}
    return {'plan': plan, 'storage_bytes': 10 * 1024 ** 3 if plan == 'basic' else None,
            'marketing_emails_per_month': 100 if plan == 'basic' else (0 if not paid else 100),
            'custom_branding': paid, 'custom_domain': paid, 'remove_branding': paid,
            'original_downloads': paid}


def validate_branding_image(payload: bytes, role: str):
    if role not in {'profile', 'logo', 'favicon'}:
        abort(400, 'Unknown branding image role')
    if not isinstance(payload, bytes) or not 0 < len(payload) <= 10 * 1024 * 1024:
        abort(400, 'Choose an image smaller than 10 MB')
    try:
        with Image.open(io.BytesIO(payload)) as image:
            formats = {'PNG': ('image/png', '.png'), 'JPEG': ('image/jpeg', '.jpg'), 'WEBP': ('image/webp', '.webp')}
            if role == 'favicon': formats = {'PNG': ('image/png', '.png'), 'ICO': ('image/x-icon', '.ico')}
            if image.format not in formats or max(image.size) > 4096 or image.width * image.height > 16000000:
                abort(400, 'Unsupported or excessively large branding image')
            image.load()
            mime, extension = formats[image.format]
            dimensions = image.size
    except (OSError, ValueError, Image.DecompressionBombError):
        abort(400, 'The branding image cannot be decoded')
    return {'mime': mime, 'extension': extension, 'width': dimensions[0], 'height': dimensions[1],
            'sha256': hashlib.sha256(payload).hexdigest(), 'bytes': len(payload)}


def register_branding_asset(state, metadata):
    """Trusted upload-route helper; intentionally absent from public SUPPORTED."""
    if not isinstance(metadata, dict): abort(400, 'Uploaded asset metadata required')
    keys = {'id','role','url','mime','extension','width','height','sha256','bytes'}
    if set(metadata) - keys: abort(400, 'Unknown branding asset metadata')
    role, identifier = metadata.get('role'), metadata.get('id')
    if role not in {'profile','logo','favicon'} or not isinstance(identifier,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,80}',identifier): abort(400,'Invalid uploaded branding asset')
    if role != 'profile' and not capabilities(state)['custom_branding']: raise PlanRequired('Custom branding requires a paid gallery plan')
    if metadata.get('url') != '/api/branding/assets/' + identifier: abort(400,'Invalid branding asset URL')
    if not re.fullmatch(r'[a-f0-9]{64}',str(metadata.get('sha256',''))): abort(400,'Missing upload fingerprint')
    if any(isinstance(metadata.get(k),bool) or not isinstance(metadata.get(k),int) or metadata[k]<=0 for k in ('width','height','bytes')): abort(400,'Invalid upload dimensions or bytes')
    if max(metadata['width'],metadata['height'])>4096 or metadata['width']*metadata['height']>16000000 or metadata['bytes']>10*1024*1024: abort(400,'Branding image exceeds upload limits')
    allowed={'image/png':'.png','image/jpeg':'.jpg','image/webp':'.webp','image/x-icon':'.ico'}
    if metadata.get('mime') not in allowed or metadata.get('extension')!=allowed[metadata['mime']]: abort(400,'Invalid image format')
    if role=='favicon' and metadata['mime'] not in {'image/png','image/x-icon'}: abort(400,'Choose a PNG or ICO favicon')
    settings=gallery_settings(state)
    existing=next((a for a in settings['branding_assets'] if a['id']==identifier),None)
    asset=copy.deepcopy(metadata)
    if existing is not None and any(existing.get(k)!=v for k,v in asset.items()): abort(409,'Branding asset ID already exists')
    if existing is None:
        asset['uploaded_at']=timestamp();settings['branding_assets'].append(asset)
    else: asset=existing
    state['branding_assets']=copy.deepcopy(settings['branding_assets'])
    store_gallery_settings(state,settings)
    return {'asset':copy.deepcopy(asset),'gallery_settings':gallery_settings(state)}


PRESET_FIELDS = {'privacy','password','description','watermark','watermark_id','download_enabled','download_sizes','download_pin','download_settings','show_on_homepage','email_registration','favorite_enabled','favorite_notes_enabled','client_exclusive_enabled','client_password','allow_client_private','design'}

def validate_preset_settings(changes):
    if not isinstance(changes,dict): abort(400,'Preset settings required')
    boolean={'download_enabled','watermark','show_on_homepage','email_registration','favorite_enabled','favorite_notes_enabled','client_exclusive_enabled','allow_client_private'}
    texts={'description':4000,'password':100,'client_password':100,'watermark_id':100}
    allowed=boolean|set(texts)|{'privacy','download_sizes','download_pin','download_settings','design'}
    if set(changes)-allowed: abort(400,'Unknown preset setting')
    result=copy.deepcopy(changes)
    for field,value in result.items():
        if field in boolean: require_bool(value)
        elif field in texts: text(value,texts[field])
        elif field=='privacy' and value not in {'private','password','public'}: abort(400,'Unknown collection privacy')
        elif field=='download_pin' and (not isinstance(value,str) or value and not re.fullmatch(r'[0-9]{4}',value)): abort(400,'Use a four-digit download PIN')
        elif field=='download_sizes':
            if not isinstance(value,list) or not value or any(not isinstance(v,str) for v in value) or len(set(value))!=len(value) or any(v not in {'original','3600','2048','1024','640'} for v in value): abort(400,'Choose valid download sizes')
        elif field=='download_settings':
            if not isinstance(value,dict) or set(value)-{'gallery_enabled','single_enabled','single_pin_required','email_tracking','single_size','limit','favorites_only'}: abort(400,'Unknown download setting')
            for key,v in value.items():
                if key in {'gallery_enabled','single_enabled','single_pin_required','email_tracking','favorites_only'}: require_bool(v)
                elif key=='limit' and (isinstance(v,bool) or not isinstance(v,int) or not 0<=v<=100000): abort(400,'Invalid download limit')
                elif key=='single_size' and v is not None and v not in {'original','3600','2048','1024','640'}: abort(400,'Invalid single download size')
        elif field=='design':
            if not isinstance(value,dict) or set(value)-{'cover_layout','font','color','grid','grid_spacing','thumbnail_size','navigation_style','cover_focal_x','cover_focal_y'}: abort(400,'Unknown design setting')
            for key,v in value.items():
                if key in {'cover_focal_x','cover_focal_y'}:
                    if isinstance(v,bool) or not isinstance(v,(int,float)) or not 0<=v<=1: abort(400,'Invalid focal point')
                elif not isinstance(v,str) or not 0<len(v)<=60: abort(400,'Invalid design option')
    if result.get('privacy')=='password' and not result.get('password'): abort(400,'A password-protected preset needs a password')
    if result.get('client_exclusive_enabled') and not result.get('client_password'): abort(400,'Client exclusive access needs a password')
    return result


def timestamp():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def item(state, key, identifier):
    if not isinstance(identifier, str) or not identifier or len(identifier) > 200:
        abort(400, 'A valid record identifier is required')
    result = next((value for value in state.get(key, [])
                   if value.get('id') == identifier), None)
    if result is None:
        abort(404, 'Record not found')
    return result


def gallery_settings(state):
    result = copy.deepcopy(DEFAULTS)
    saved = copy.deepcopy(state.get('gallery_settings', {}))
    for key, value in saved.items():
        if key in ('homepage_info', 'preferences') and isinstance(value, dict):
            result[key].update(value)
        else:
            result[key] = value
    if isinstance(state.get('branding_assets'),list):
        result['branding_assets']=copy.deepcopy(state['branding_assets'])
    result['capabilities'] = capabilities(state)
    for role, field in [('profile','profile_image_url'),('logo','logo_url'),('favicon','favicon_url')]:
        asset=next((a for a in result['branding_assets'] if a.get('id')==result.get(role+'_asset_id') and a.get('role')==role),None)
        result[field]=asset['url'] if asset else ''
    result['custom_domain_status']='awaiting_dns' if result.get('custom_domain') else 'not_configured'
    return result


def store_gallery_settings(state,settings):
    derived={'branding_assets','capabilities','profile_image_url','logo_url','favicon_url','custom_domain_status'}
    state['gallery_settings']={k:copy.deepcopy(v) for k,v in settings.items() if k not in derived}

def require_bool(value):
    if not isinstance(value, bool):
        abort(400, 'Choose on or off')
    return value


def text(value, limit=500):
    if not isinstance(value, str) or len(value) > limit:
        abort(400, 'Invalid text value')
    return value


def photo_members(state, gallery_id, ids):
    if not isinstance(ids, list) or not ids or len(ids) > 1000:
        abort(400, 'Select photographs')
    if any(not isinstance(identifier, str) or not identifier for identifier in ids) or len(set(ids)) != len(ids):
        abort(400, 'Include each photograph identifier once')
    photos = [item(state, 'assets', identifier) for identifier in ids]
    if any(a.get('gallery_id') != gallery_id or a.get('deleted') for a in photos):
        abort(400, 'Photograph is not in this collection')
    return photos


def handle(state, kind, payload):
    if kind not in SUPPORTED or not isinstance(payload, dict):
        abort(400, 'Unknown gallery owner action')
    if kind == 'workspace.gallery.update':
        changes = payload.get('changes')
        if not isinstance(changes, dict) or not changes:
            abort(400, 'Settings required')
        current = gallery_settings(state)
        for key, value in changes.items():
            if key not in DEFAULTS or key in ('presets', 'email_templates', 'watermarks', 'watermark_images', 'plan', 'branding_assets'):
                abort(400, 'Unknown gallery setting')
            if key in {'profile_asset_id','logo_asset_id','favicon_asset_id'}:
                role=key.removesuffix('_asset_id')
                if role!='profile' and value and not capabilities(state)['custom_branding']: raise PlanRequired('Custom branding requires a paid gallery plan')
                if value and not any(a.get('id')==value and a.get('role')==role for a in current['branding_assets']): abort(400,'Choose an uploaded image for this branding role')
                current[key]=text(value,100)
            elif key=='custom_domain':
                value=text(value,253).strip().lower().rstrip('.')
                if value and not capabilities(state)['custom_domain']: raise PlanRequired('Custom domains require a paid gallery plan')
                if value and (not re.fullmatch(r'(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}',value)): abort(400,'Enter a hostname without https, paths or ports')
                current[key]=value
            elif key=='remove_branding':
                if require_bool(value) and not capabilities(state)['remove_branding']: raise PlanRequired('Removing branding requires a paid gallery plan')
                current[key]=value
            elif isinstance(DEFAULTS[key], bool):
                current[key] = require_bool(value)
            elif key == 'homepage_info':
                if not isinstance(value, dict) or set(value) - set(DEFAULTS[key]):
                    abort(400, 'Unknown homepage information')
                current[key].update({k: require_bool(v) for k, v in value.items()})
            elif key == 'preferences':
                if not isinstance(value, dict) or set(value) - {'timezone', 'date_format'}:
                    abort(400, 'Unknown gallery preference')
                if 'timezone' in value:
                    try:
                        ZoneInfo(value['timezone'])
                    except (TypeError, ValueError, ZoneInfoNotFoundError):
                        abort(400, 'Choose a valid timezone')
                if not isinstance(value.get('date_format', 'MMM D, YYYY'), str) or value.get('date_format', 'MMM D, YYYY') not in {
                    'MMM D, YYYY', 'DD/MM/YYYY', 'MM/DD/YYYY', 'YYYY-MM-DD'}:
                    abort(400, 'Choose a date format')
                current[key].update(value)
            else:
                current[key] = text(value, 500 if key in ('biography', 'homepage_description') else 200)
                if key == 'collection_sort_order' and value not in {
                    'date_created_desc', 'date_created_asc', 'event_date_desc',
                    'event_date_asc', 'name_asc', 'name_desc', 'custom'}:
                    abort(400, 'Unknown collection order')
        store_gallery_settings(state,current)
        return {'gallery_settings': current}

    if kind.startswith('gallery.preset.') or kind.startswith('gallery.email_template.'):
        settings = gallery_settings(state)
        key = 'presets' if '.preset.' in kind else 'email_templates'
        identifier = payload.get('id')
        current = next((v for v in settings[key] if v['id'] == identifier), None)
        if identifier and current is None:
            abort(404, 'Template not found')
        if kind.endswith('.delete'):
            if current is None:
                abort(404, 'Template not found')
            settings[key].remove(current)
        else:
            name = text(payload.get('name', ''), 120).strip()
            if not name:
                abort(400, 'A template name is required')
            if current is None:
                current = {'id': uuid.uuid4().hex}
                settings[key].append(current)
            current.update(name=name, updated_at=timestamp())
            if key == 'presets':
                current['settings'] = validate_preset_settings(payload.get('settings', {}))
            else:
                current.update(subject=text(payload.get('subject', ''), 200),
                               body=text(payload.get('body', ''), 10000))
        store_gallery_settings(state,settings)
        return {'gallery_settings': settings}

    if kind == 'asset.star':
        photo = item(state, 'assets', payload.get('asset_id'))
        if not photo.get('gallery_id') or photo.get('deleted'):
            abort(400, 'Photograph has not been uploaded to a collection')
        item(state, 'galleries', photo['gallery_id'])
        photo['starred'] = require_bool(payload.get('starred'))
        return {'asset': photo}

    gallery = item(state, 'galleries', payload.get('gallery_id'))
    if kind == 'gallery.star':
        gallery['starred'] = require_bool(payload.get('starred'))
    elif kind == 'gallery.cover':
        photo = photo_members(state, gallery['id'], [payload.get('asset_id')])[0]
        gallery['cover_asset_id'] = photo['id']
    elif kind == 'gallery.set.update':
        target = next((s for s in gallery.get('sets', []) if s['id'] == payload.get('set_id')), None)
        if target is None:
            abort(404, 'Set not found')
        changes = {}
        if 'name' in payload:
            changes['name'] = text(payload['name'], 120).strip()
            if not changes['name']:
                abort(400, 'Set name required')
        if 'description' in payload:
            changes['description'] = text(payload['description'], 2000)
        target.update(changes)
    elif kind == 'gallery.set.reorder':
        ids = payload.get('set_ids')
        sets = {s['id']: s for s in gallery.get('sets', [])}
        if not isinstance(ids, list) or any(not isinstance(v, str) for v in ids) or len(ids) != len(sets) or len(set(ids)) != len(ids) or set(ids) != set(sets):
            abort(400, 'Include every set once')
        gallery['sets'] = [sets[identifier] for identifier in ids]
    elif kind == 'gallery.set.delete':
        identifier = payload.get('set_id')
        target = next((s for s in gallery.get('sets', []) if s['id'] == identifier), None)
        if target is None:
            abort(404, 'Set not found')
        for photo in state.get('assets', []):
            if photo.get('gallery_id') == gallery['id'] and photo.get('set_id') == identifier:
                photo.update(gallery_id=None, set_id=None, deleted=True, deleted_at=timestamp())
        gallery['sets'].remove(target)
    elif kind == 'gallery.assets.remove':
        for photo in photo_members(state, gallery['id'], payload.get('asset_ids')):
            photo.update(gallery_id=None, set_id=None, deleted=True, deleted_at=timestamp())
    elif kind in ('gallery.assets.copy', 'gallery.assets.move'):
        photos = photo_members(state, gallery['id'], payload.get('asset_ids'))
        if kind == 'gallery.assets.copy' and not payload.get('destination_gallery_id'):
            abort(400, 'Choose a destination collection')
        destination = item(state, 'galleries', payload.get('destination_gallery_id') or gallery['id'])
        set_id = payload.get('set_id')
        if not isinstance(set_id, str) or set_id not in {s['id'] for s in destination.get('sets', [])}:
            abort(400, 'Choose a destination set')
        copies = []
        for photo in photos:
            if kind == 'gallery.assets.move':
                if destination['id'] != gallery['id']:
                    photo.update(favorite=False, selected=False, comments=[])
                photo.update(gallery_id=destination['id'], project_id=destination['project_id'], set_id=set_id)
                copies.append(photo)
            else:
                cloned = copy.deepcopy(photo)
                cloned.update(id=uuid.uuid4().hex, gallery_id=destination['id'],
                              project_id=destination['project_id'], set_id=set_id,
                              starred=False, favorite=False, selected=False, comments=[],
                              copied_from=photo['id'], uploaded_at=timestamp())
                cloned.pop('deleted_at', None)
                state['assets'].append(cloned)
                copies.append(cloned)
        cover = gallery.get('cover_asset_id')
        if cover and not any(a.get('id') == cover and a.get('gallery_id') == gallery['id'] and not a.get('deleted') for a in state.get('assets', [])):
            gallery['cover_asset_id'] = None
        gallery['updated_at'] = timestamp()
        destination['updated_at'] = timestamp()
        return {'assets': copies, 'gallery': gallery, 'destination_gallery': destination}
    elif kind == 'gallery.assets.reorder':
        photos = photo_members(state, gallery['id'], payload.get('asset_ids'))
        actual = {a['id'] for a in state.get('assets', []) if a.get('gallery_id') == gallery['id'] and not a.get('deleted') and not a.get('deleted_at')}
        if set(payload.get('asset_ids', [])) != actual:
            abort(400, 'The photo order must include every active photo in this collection')
        mode=payload.get('mode', 'custom')
        if mode not in {'custom','filename_asc','filename_desc','uploaded_asc','uploaded_desc','taken_asc','taken_desc','random'}:
            abort(400, 'Unknown photo sort mode')
        for index, photo in enumerate(photos):
            photo['sort_order'] = index
        gallery['photo_sort_mode']=mode
        gallery['updated_at']=timestamp()
    elif kind == 'gallery.delete':
        for photo in state.get('assets', []):
            if photo.get('gallery_id') == gallery['id']:
                photo.update(gallery_id=None, set_id=None, deleted=True, deleted_at=timestamp())
        state['galleries'].remove(gallery)
    elif kind == 'gallery.duplicate':
        cloned = copy.deepcopy(gallery)
        title = text(payload.get('title', gallery.get('title', 'Collection') + ' Copy'), 200).strip()
        if not title:
            abort(400, 'Collection title required')
        cloned.update(id=uuid.uuid4().hex, title=title,
                      status='draft', starred=False, created_at=timestamp(), published_at=None, password='')
        if cloned.get('privacy') == 'password':
            cloned['privacy'] = 'private'
        for key in ('favorite_lists', 'favorites', 'client_activity', 'email_invitations'):
            cloned.pop(key, None)
        old_sets = {s['id']: uuid.uuid4().hex for s in cloned.get('sets', [])}
        for target in cloned.get('sets', []):
            target['id'] = old_sets[target['id']]
        new_cover = None
        for photo in list(state.get('assets', [])):
            if photo.get('gallery_id') != gallery['id'] or photo.get('deleted'):
                continue
            new_photo = copy.deepcopy(photo)
            new_photo.update(id=uuid.uuid4().hex, gallery_id=cloned['id'],
                             set_id=old_sets.get(photo.get('set_id')), favorite=False, selected=False,
                             starred=False, comments=[], copied_from=photo['id'], uploaded_at=timestamp())
            new_photo.pop('deleted_at', None)
            if gallery.get('cover_asset_id') == photo['id']:
                new_cover = new_photo['id']
            state['assets'].append(new_photo)
        cloned['cover_asset_id'] = new_cover
        state['galleries'].append(cloned)
        return {'gallery': cloned}
    cover = gallery.get('cover_asset_id')
    if cover and not any(a.get('id') == cover and a.get('gallery_id') == gallery['id']
                         and not a.get('deleted') for a in state.get('assets', [])):
        gallery['cover_asset_id'] = None
    gallery['updated_at'] = timestamp()
    return {'gallery': gallery}
