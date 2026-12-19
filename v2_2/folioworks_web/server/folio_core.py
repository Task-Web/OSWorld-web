"""Independent album geometry/rendering; no Studio database or CRM dependency."""
import datetime as dt
import math
import re
from flask import abort
from PIL import Image,ImageOps
import folio_design as design

def now():
    return dt.datetime.now(dt.timezone.utc).isoformat()

def entity(state, collection, item_id):
    for item in state.get(collection, []):
        if item['id'] == item_id:
            return item
    abort(404, f'{collection} object not found')

def allowed_patch(obj, changes, fields):
    if not isinstance(changes, dict) or set(changes) - set(fields):
        abort(400, 'Unsupported fields')
    obj.update(changes)

def creation_keys(payload, allowed):
    if not isinstance(payload, dict) or set(payload) - ({'type'} | set(allowed)):
        abort(400, 'Unsupported creation fields')

def creation_text(value, label, required=False, limit=200, multiline=False):
    if value is None: value = ''
    if not isinstance(value, str): abort(400, label + ' must be text')
    value = value.strip()
    if required and not value: abort(400, label + ' is required')
    if len(value) > limit: abort(400, label + ' is too long')
    controls = r'[\x00-\x08\x0b\x0c\x0e-\x1f]' if multiline else r'[\x00-\x1f]'
    if re.search(controls, value): abort(400, label + ' contains control characters')
    return value

def creation_number(value, label, minimum=0, maximum=10000000, integer=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        abort(400, label + ' must be a finite number')
    if value < minimum or value > maximum or integer and int(value) != value:
        abort(400, label + ' is outside the permitted range')
    return int(value) if integer else value

def validate_document(state, album, document):
    spreads = document.get('spreads') if isinstance(document, dict) else None
    if not isinstance(spreads, list) or not 1 <= len(spreads) <= 100:
        abort(400, 'An album needs 1–100 spreads')
    seen = set()
    for spread in spreads:
        if not spread.get('id') or spread['id'] in seen:
            abort(400, 'Spread identifiers must be unique')
        seen.add(spread['id'])
        design.validate_spread(state,album,spread)
        if not isinstance(spread.get('frames', []), list) or len(spread.get('frames', [])) > 30:
            abort(400, 'Too many frames')
        for frame in spread.get('frames', []):
            for key in ['x', 'y', 'w', 'h']:
                if not isinstance(frame.get(key), (int, float)) or not math.isfinite(frame[key]):
                    abort(400, 'Frame geometry must be finite millimetres')
            if frame['w'] <= 0 or frame['h'] <= 0:
                abort(400, 'Frame dimensions must be positive')
            if frame.get('asset_id'):
                asset = entity(state, 'assets', frame['asset_id'])
                if asset['project_id'] != album['project_id']:
                    abort(400, 'Photo belongs to a different project')
            crop = frame.get('crop', {})
            for key, fallback in [('x', .5), ('y', .5), ('scale', 1)]:
                value = crop.get(key, fallback)
                if not isinstance(value, (int, float)) or not math.isfinite(value):
                    abort(400, 'Invalid crop')
            if not 0 <= crop.get('x', .5) <= 1 or not 0 <= crop.get('y', .5) <= 1 or not 1 <= crop.get('scale', 1) <= 10:
                abort(400, 'Crop focus is 0–1; zoom is 1–10')

def preflight(state, album):
    issues = []
    product = album['product']
    width, height = product['size_mm']
    document = album['document']
    if len(document['spreads']) != product['spread_count']:
        issues.append({'severity':'error', 'message':f"Product requires {product['spread_count']} spreads"})
    used = {}
    for spread in document['spreads']:
        if not spread.get('frames'):
            issues.append({'spread_id':spread['id'],'severity':'error','message':'Spread has no photographs'})
        background=spread.get('background_image')
        if background:
            source=entity(state,'assets',background['asset_id'])
            _,_,bw,bh=design.background_geometry(album,background)
            ppi=25.4/(max(bw/source['width'],bh/source['height'])*background.get('crop',{}).get('scale',1))
            if ppi<product.get('min_ppi',200): issues.append({'spread_id':spread['id'],'severity':'warning','message':f'Background photo resolution is {ppi:.0f} PPI','ppi':round(ppi,1)})
        for text in spread.get('text_boxes',[]):
            if text['x']<0 or text['y']<0 or text['x']+text['w']>2*width or text['y']+text['h']>height:
                issues.append({'spread_id':spread['id'],'severity':'error','message':'Text box extends outside the spread'})
        for frame in spread.get('frames', []):
            prefix = {'spread_id': spread['id'], 'frame_id': frame['id']}
            if not frame.get('asset_id'):
                issues.append({**prefix, 'severity':'error', 'message':'Empty photo frame'})
                continue
            asset = entity(state, 'assets', frame['asset_id'])
            if not media_path(asset).is_file():
                issues.append({**prefix, 'severity':'error', 'message':'Source image is missing'})
                continue
            scale = frame.get('crop', {}).get('scale', 1)
            pixel_w,pixel_h=asset['width'],asset['height']
            if abs(frame.get('rotation',0)) % 180 == 90: pixel_w,pixel_h=pixel_h,pixel_w
            ppi = 25.4 / (max(frame['w'] / pixel_w, frame['h'] / pixel_h) * scale)
            if ppi < product.get('min_ppi', 200):
                issues.append({**prefix, 'severity':'error', 'message':f'Effective resolution {ppi:.0f} PPI; minimum {product.get("min_ppi",200)}', 'ppi':round(ppi, 1)})
            if frame['x'] < 0 or frame['y'] < 0 or frame['x'] + frame['w'] > 2 * width + .1 or frame['y'] + frame['h'] > height + .1:
                issues.append({**prefix, 'severity':'error', 'message':'Frame extends outside the spread'})
            used[asset['id']] = used.get(asset['id'], 0) + 1
    for asset_id, count in used.items():
        if count > 1:
            issues.append({'severity':'warning', 'asset_id':asset_id, 'message':f'Photo appears {count} times'})
    if not album.get('metadata', {}).get('cover_title'):
        issues.append({'severity':'error', 'message':'Cover title is missing'})
    return {'checked_at':now(), 'issues':issues, 'ok':not any(i['severity']=='error' for i in issues)}

def album_asset_ids(album):
    ids = design.referenced_ids(album['document'])
    photo = (album.get('cover') or {}).get('photo') or {}
    if photo.get('asset_id'):
        ids.add(photo['asset_id'])
    return ids


def album_dirty(album):
    album['updated_at'] = now()
    album['preflight'] = None
    current = album.get('proofs', [])
    if current:
        album['approval'] = 'design_changed'

def render_spread(state, album, spread, width=1800, *, asset_path=None):
    if asset_path is None:
        asset_path = media_path
    page_w,page_h=album['product']['size_mm']; factor=width/(2*page_w)
    canvas=design.background_canvas(state,album,spread,width,asset_path)
    for frame in spread.get('frames',[]):
        if not frame.get('asset_id'): continue
        asset=entity(state,'assets',frame['asset_id']);path=asset_path(asset)
        if not path.exists(): continue
        image=ImageOps.exif_transpose(Image.open(path)).convert('RGB')
        if frame.get('rotation'): image=image.rotate(-frame['rotation'],expand=True,resample=Image.Resampling.BICUBIC)
        w,h=round(frame['w']*factor),round(frame['h']*factor)
        if w<1 or h<1: continue
        crop=frame.get('crop',{});scale=max(1,crop.get('scale',1))
        ratio=max(w/image.width,h/image.height)*scale
        iw,ih=math.ceil(image.width*ratio),math.ceil(image.height*ratio)
        image=image.resize((iw,ih),Image.Resampling.LANCZOS)
        left=round((iw-w)*crop.get('x',.5));top=round((ih-h)*crop.get('y',.5))
        image=image.crop((left,top,left+w,top+h))
        canvas.paste(image,(round(frame['x']*factor),round(frame['y']*factor)))
        design.draw_border(canvas,frame,factor)
    design.draw_text_boxes(canvas,spread,factor)
    return canvas
