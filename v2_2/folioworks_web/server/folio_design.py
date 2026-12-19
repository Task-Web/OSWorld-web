"""Album page backgrounds, borders and text shared by preview/proof/print renderers.

These features follow actual album design operations; coordinates are millimetres,
border and typography sizes are points, and image backgrounds use the same crop
model as ordinary photographs. No Studio Manager state is consulted.
"""
import math
import re
from pathlib import Path
from flask import abort
from PIL import Image, ImageDraw, ImageFont, ImageOps

FONTS = {
    'Serif': '/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf',
    'Sans': '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
}


def finite(value, label, low=None, high=None):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        abort(400, label + ' must be a finite number')
    if low is not None and value < low or high is not None and value > high:
        abort(400, label + ' is outside the permitted range')
    return value


def color(value, label):
    if not isinstance(value, str) or not re.fullmatch(r'#[0-9a-fA-F]{6}', value):
        abort(400, label + ' must be a six-digit colour')


def crop_valid(crop):
    if not isinstance(crop, dict): abort(400, 'Invalid photograph crop')
    for key, fallback, low, high in [('x', .5, 0, 1), ('y', .5, 0, 1), ('scale', 1, 1, 10)]:
        finite(crop.get(key, fallback), 'Crop '+key, low, high)


def referenced_ids(document):
    ids = set()
    for spread in document.get('spreads', []):
        ids.update(f['asset_id'] for f in spread.get('frames', []) if f.get('asset_id'))
        if (spread.get('background_image') or {}).get('asset_id'):
            ids.add(spread['background_image']['asset_id'])
    return ids


def validate_spread(state, album, spread):
    if 'layout_settings' in spread:
        settings = spread['layout_settings']
        if not isinstance(settings, dict) or set(settings)-{'margin_mm', 'gap_mm'}:
            abort(400, 'Unknown layout setting')
        page_width, page_height = album['product']['size_mm']
        finite(settings.get('margin_mm', 12), 'Layout margin', 0, min(page_width, page_height)/4)
        finite(settings.get('gap_mm', 6), 'Layout gap', 0, 30)
    color(spread.get('background', '#ffffff'), 'Spread background')
    sides = spread.get('page_backgrounds', {})
    if not isinstance(sides, dict) or set(sides)-{'left','right'}: abort(400, 'Unknown page background')
    for value in sides.values(): color(value, 'Page background')
    photos = {a['id']: a for a in state.get('assets', [])}
    background = spread.get('background_image')
    if background is not None:
        if not isinstance(background, dict) or set(background)-{'asset_id','side','opacity','crop'}: abort(400, 'Unknown photo background setting')
        photo = photos.get(background.get('asset_id'))
        if not photo or photo.get('project_id')!=album['project_id']: abort(400, 'Background photograph belongs to another project')
        if background.get('side', 'spread') not in ['left','right','spread']: abort(400, 'Choose left page, right page or spread')
        finite(background.get('opacity', 1), 'Background opacity', 0, 1)
        crop_valid(background.get('crop', {}))
    for frame in spread.get('frames', []):
        border=frame.get('border', {})
        if not isinstance(border, dict) or set(border)-{'width_pt','color'}: abort(400, 'Unknown photograph border setting')
        finite(border.get('width_pt', 0), 'Border width', 0, 24)
        color(border.get('color', '#ffffff'), 'Border colour')
    texts=spread.get('text_boxes', [])
    if not isinstance(texts, list) or len(texts)>30: abort(400, 'Use at most thirty text boxes per spread')
    ids=set()
    for row in texts:
        if not isinstance(row, dict) or set(row)-{'id','x','y','w','h','text','font','font_size_pt','align','color'}: abort(400, 'Unknown text box setting')
        if not isinstance(row.get('id'),str) or not row['id'] or row['id'] in ids: abort(400, 'Text box identifiers must be unique')
        ids.add(row['id'])
        for key in ['x','y','w','h']: finite(row.get(key), 'Text '+key, .1 if key in ['w','h'] else None)
        if not isinstance(row.get('text',''),str) or len(row.get('text',''))>4000: abort(400, 'Text must contain at most 4000 characters')
        if row.get('font','Serif') not in FONTS: abort(400, 'Choose an available typeface')
        if row.get('align','left') not in ['left','center','right']: abort(400, 'Choose a text alignment')
        finite(row.get('font_size_pt',12), 'Font size', 6, 144)
        color(row.get('color','#333333'), 'Text colour')


def background_geometry(album, background):
    width,height=album['product']['size_mm'];side=background.get('side','spread')
    return (width if side=='right' else 0,0,width if side!='spread' else 2*width,height)


def photo_crop(path, width, height, crop=None, rotation=0):
    crop=crop or {}
    with Image.open(path) as source:
        image=ImageOps.exif_transpose(source).convert('RGB')
        if rotation: image=image.rotate(-rotation,expand=True,resample=Image.Resampling.BICUBIC)
        ratio=max(width/image.width,height/image.height)*crop.get('scale',1)
        iw,ih=math.ceil(image.width*ratio),math.ceil(image.height*ratio)
        image=image.resize((iw,ih),Image.Resampling.LANCZOS)
        left=round((iw-width)*crop.get('x',.5));top=round((ih-height)*crop.get('y',.5))
        return image.crop((left,top,left+width,top+height))


def background_canvas(state, album, spread, width, media_path):
    page_width,page_height=album['product']['size_mm'];factor=width/(2*page_width)
    canvas=Image.new('RGB',(width,round(page_height*factor)),spread.get('background','#ffffff'))
    draw=ImageDraw.Draw(canvas)
    for side,value in spread.get('page_backgrounds',{}).items():
        x=width/2 if side=='right' else 0
        draw.rectangle((round(x),0,round(x+width/2)-1,canvas.height-1),fill=value)
    background=spread.get('background_image')
    if background:
        photo=next(a for a in state['assets'] if a['id']==background['asset_id'])
        x,y,w,h=background_geometry(album,background);box=(round(x*factor),round(y*factor));size=(round(w*factor),round(h*factor))
        image=photo_crop(media_path(photo),*size,background.get('crop'))
        opacity=background.get('opacity',1)
        if opacity<1:
            base=canvas.crop((*box,box[0]+size[0],box[1]+size[1]));image=Image.blend(base,image,opacity)
        canvas.paste(image,box)
    return canvas


def draw_border(canvas, frame, factor):
    border=frame.get('border',{});points=border.get('width_pt',0)
    if points<=0: return
    width=max(1,round(points*25.4/72*factor));x,y,w,h=[round(frame[k]*factor) for k in ['x','y','w','h']]
    ImageDraw.Draw(canvas).rectangle((x,y,x+w-1,y+h-1),outline=border.get('color','#ffffff'),width=width)


def wrap_text(text,font,width):
    lines=[]
    for paragraph in text.split('\n'):
        current=''
        for word in paragraph.split(' '):
            candidate=(current+' '+word) if current else word
            if current and font.getlength(candidate)>width: lines.append(current);current=word
            else: current=candidate
        lines.append(current)
    return lines


def draw_text_boxes(canvas,spread,factor):
    for row in spread.get('text_boxes',[]):
        width,height=max(1,round(row['w']*factor)),max(1,round(row['h']*factor))
        overlay=Image.new('RGBA',(width,height));draw=ImageDraw.Draw(overlay)
        font=ImageFont.truetype(FONTS[row.get('font','Serif')],max(1,round(row.get('font_size_pt',12)*25.4/72*factor)))
        y=0;line_height=math.ceil(font.size*1.35)
        for line in wrap_text(row.get('text',''),font,width):
            length=font.getlength(line);x=(width-length)/2 if row.get('align')=='center' else width-length if row.get('align')=='right' else 0
            draw.text((round(x),y),line,font=font,fill=row.get('color','#333333'),anchor='lt');y+=line_height
        canvas.paste(overlay,(round(row['x']*factor),round(row['y']*factor)),overlay)
