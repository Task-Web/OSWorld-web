"""Supplier-bound photo-cover artwork. No Flask or tenant storage side effects.

Image loader is a trusted application callback(asset)->PIL image/path. Asset IDs
are resolved only from this album's imported project library before it is called.
"""
from copy import deepcopy
from io import BytesIO
from pathlib import Path
import hashlib
import math
import re
from PIL import Image, ImageCms, ImageDraw, ImageFont, ImageOps

class CoverError(ValueError):
    pass

_SOURCE = 'https://s3.amazonaws.com/downloads.whcc.com/templates/WHCC-Book-and-Album-Templates.zip'
_README_SHA = 'd5594c2b58c765cd8b0cf2773899a7dc68d176cc37d86aba04e07bdf613217bb'
_SPECS = {
    'whcc-album-12x12-lustre-thick-black-H': {
        'id':'whcc-album-12x12-lustre-thick-black-H','name':'WHCC Album 12 x 12 / Lustre / thick black insert / Cover H',
        'vendor':'WHCC','product':'Album','paper':'Photo Lustre','page_thickness':'thick','insert':'black','material':'photo-wrap',
        'size_mm':[304.8,304.8],'spread_counts':[20,21],'canvas_px':[8063,3900],'dpi':300,
        'wrap_px':150,'spine_px':[3825.0,4237.5],
        'template_sha256':'b33be43ea07f3c580878af0408ece12fe7c484a05b984970a5226ef9a671f15d',
        'archive_entry':'WHCC Book and Album Templates/Albums/12x12/Photo Covers/12x12 - Cover H.psd'},
    'whcc-album-8x8-lustre-thick-black-D': {
        'id':'whcc-album-8x8-lustre-thick-black-D','name':'WHCC Album 8 x 8 / Lustre / thick black insert / Cover D',
        'vendor':'WHCC','product':'Album','paper':'Photo Lustre','page_thickness':'thick','insert':'black','material':'photo-wrap',
        'size_mm':[203.2,203.2],'spread_counts':[10,11,12],'canvas_px':[5513,2700],'dpi':300,
        'wrap_px':150,'spine_px':[2625.0,2887.5],
        'template_sha256':'edfab343060f30f3de58da52369e2bdb39c18f2c4c29204efa32d88a35c4e8f1',
        'archive_entry':'WHCC Book and Album Templates/Albums/8x8/Photo Covers/8x8 - Cover D.psd'},
}
for _s in _SPECS.values():
    _s.update(source_url=_SOURCE,source_page='https://www.whcc.com/ordering/downloads/',source_archive_modified='2025-07-01',readme_sha256=_README_SHA,
              # Inside the published raster strokes: image safe line pixels223-226;
              # border/text line261-263. One additional pixel is conservative.
              image_safe_px=227,text_safe_px=264,
              geometry_basis='Exact PSD size/300dpi/spine+wrap guides; safety uses inner edge of official raster line, plus 1px.',
              recommended_ppi=300)


def _number(value,name,low,high):
    if isinstance(value,bool): raise CoverError(name+' must be numeric')
    try: value=float(value)
    except (ValueError,TypeError): raise CoverError(name+' must be numeric')
    if not math.isfinite(value) or not low<=value<=high: raise CoverError(name+' is outside its supported range')
    return value


def _color(value):
    if not isinstance(value,str) or not re.fullmatch(r'#[0-9a-fA-F]{6}',value): raise CoverError('Use a six-digit hexadecimal color')
    return value.lower()


def _assets(album,assets):
    if isinstance(assets,dict): assets=list(assets.values())
    return {a['id']:a for a in assets if a.get('project_id')==album.get('project_id')}


def templates():
    return [dict(deepcopy(s),geometry=_geometry(s)) for s in _SPECS.values()]


def _rect(x,y,w,h): return {'x':x,'y':y,'w':w,'h':h}


def _geometry(spec):
    w,h=spec['canvas_px'];wrap=spec['wrap_px'];left,right=spec['spine_px'];k=25.4/spec['dpi'];safe=spec['text_safe_px'];image_safe=spec['image_safe_px']
    def r(x,y,rgt,btm):return _rect(x*k,y*k,(rgt-x)*k,(btm-y)*k)
    panels={
      'back':dict(r(wrap,wrap,left,h-wrap),safe=r(safe,safe,left-1,h-safe),image_safe=r(image_safe,image_safe,left-1,h-image_safe)),
      'spine':dict(r(left,wrap,right,h-wrap),safe=r(left+1,safe,right-1,h-safe),image_safe=r(left+1,image_safe,right-1,h-image_safe)),
      'front':dict(r(right,wrap,w-wrap,h-wrap),safe=r(right+1,safe,w-safe,h-safe),image_safe=r(right+1,image_safe,w-image_safe,h-image_safe))}
    return {'supplier_bound':True,'canvas_mm':[w*k,h*k],'canvas_px':[w,h],'dpi':spec['dpi'],'wrap_mm':wrap*k,'spine_width_mm':(right-left)*k,'panels':panels,'bleed':r(0,0,w,h)}


def geometry(album,cover=None):
    cover=cover if cover is not None else album.get('cover',{})
    template_id=cover.get('template_id','') if isinstance(cover,dict) else ''
    if template_id:
        if template_id not in _SPECS: raise CoverError('Unknown supplier cover template')
        return deepcopy(_geometry(_SPECS[template_id]))
    size=album.get('product',{}).get('size_mm',[304.8,304.8]);w=_number(size[0],'Page width',50,1000);h=_number(size[1],'Page height',50,1000)
    # This is a flat concept preview. No invented spine or turn-in is claimed.
    panels={'back':dict(_rect(0,0,w,h),safe=_rect(0,0,w,h),image_safe=_rect(0,0,w,h)),
            'spine':dict(_rect(w,0,0,h),safe=_rect(w,0,0,h),image_safe=_rect(w,0,0,h)),
            'front':dict(_rect(w,0,w,h),safe=_rect(w,0,w,h),image_safe=_rect(w,0,w,h))}
    return {'supplier_bound':False,'canvas_mm':[w*2,h],'canvas_px':None,'dpi':None,'wrap_mm':None,'spine_width_mm':None,'panels':panels,'bleed':_rect(0,0,w*2,h)}


def normalize_cover(cover,album,assets):
    if cover is None: cover={}
    if not isinstance(cover,dict):raise CoverError('Cover must be an object')
    unknown=set(cover)-{'version','template_id','material','background','photo','texts'}
    if unknown:raise CoverError('Unsupported cover fields: '+', '.join(sorted(unknown)))
    tid=cover.get('template_id') or ''
    if tid and tid not in _SPECS:raise CoverError('Unknown supplier cover template')
    material=cover.get('material',album.get('metadata',{}).get('cover_material','linen'))
    if material not in ['photo-wrap','linen','leather']:raise CoverError('Unsupported cover material')
    result={'version':1,'template_id':tid,'material':material,'background':_color(cover.get('background',album.get('metadata',{}).get('cover_color','#365e50'))),'photo':None,'texts':[]}
    photo=cover.get('photo');library=_assets(album,assets)
    if photo:
        if not isinstance(photo,dict):raise CoverError('Cover photograph must be an object')
        asset_id=photo.get('asset_id')
        if asset_id not in library:raise CoverError('Cover photo must be imported into this album project')
        place=photo.get('placement','front')
        if place not in ['front','back','wrap']:raise CoverError('Unsupported photo placement')
        crop=photo.get('crop') or {}
        result['photo']={'asset_id':asset_id,'placement':place,'crop':{k:_number(crop.get(k,d),k,lo,hi) for k,d,lo,hi in [('x',.5,0,1),('y',.5,0,1),('scale',1,1,8)]}}
    texts=cover.get('texts',[])
    if not isinstance(texts,list) or len(texts)>12:raise CoverError('Use at most 12 cover text blocks')
    seen=set()
    for t in texts:
        if not isinstance(t,dict):raise CoverError('Text block must be an object')
        text=t.get('text','');identifier=t.get('id','')
        if not isinstance(identifier,str) or not identifier or len(identifier)>80 or identifier in seen:raise CoverError('Text blocks need unique IDs')
        if not isinstance(text,str) or len(text)>1000 or len(text.splitlines())>8:raise CoverError('Cover text is too long')
        seen.add(identifier);panel=t.get('panel','front');style=t.get('font_style','serif');align=t.get('align','center');rotation=t.get('rotation',0)
        if panel not in ['front','back','spine'] or style not in ['sans','serif'] or align not in ['left','center','right'] or rotation not in [0,90,180,270]:raise CoverError('Unsupported cover text style')
        result['texts'].append({'id':identifier,'text':text,'panel':panel,'font_style':style,'align':align,'rotation':rotation,'color':_color(t.get('color','#ffffff')),
          'font_pt':_number(t.get('font_pt',24),'Font size',1,200),**{k:_number(t.get(k,d),k,lo,hi) for k,d,lo,hi in [('x_mm',20,-2000,2000),('y_mm',20,-2000,2000),('w_mm',100,.1,2000),('h_mm',30,.1,2000)]}})
    return result


def _source_image(asset, loader):
    raw = loader(asset)
    if isinstance(raw, (str, Path)):
        with Image.open(raw) as original:
            original.load()
            image = original.copy()
    elif isinstance(raw, Image.Image):
        image = raw.copy()
    else:
        raise CoverError('Image loader did not return a photograph')
    image = ImageOps.exif_transpose(image)
    profile = image.info.get('icc_profile')
    alpha = image.mode in {'RGBA', 'LA', 'PA', 'RGBa', 'La'} or 'transparency' in image.info
    color = {'output_profile': 'sRGB', 'source_mode': image.mode,
             'source_profile_present': bool(profile)}
    if profile:
        try:
            source_profile = ImageCms.ImageCmsProfile(BytesIO(profile))
            color.update(source_profile_description=ImageCms.getProfileDescription(source_profile).strip(),
                         source_profile_sha256=hashlib.sha256(profile).hexdigest(),
                         conversion='embedded ICC to sRGB via LittleCMS')
            if image.mode == 'P':
                image = image.convert('RGBA' if alpha else 'RGB')
            image = ImageCms.profileToProfile(
                image, source_profile, ImageCms.createProfile('sRGB'),
                outputMode='RGBA' if alpha else 'RGB')
        except Exception as exc:
            raise CoverError('Cover image has an unsupported color profile') from exc
    else:
        if image.mode not in {'RGB', 'RGBA', 'L', 'LA', 'P', '1', 'I', 'F', 'I;16'}:
            raise CoverError('An embedded ICC profile is required for this source color mode')
        color.update(source_profile_description=None,
                     conversion='No embedded ICC; RGB or grayscale values assumed sRGB')
    result = image.convert('RGBA' if alpha else 'RGB')
    result.info['folio_color_management'] = color
    return result


def _photo_rect(geo,photo):
    if photo['placement']=='wrap':return geo['bleed']
    panel=geo['panels'][photo['placement']]
    if not geo['supplier_bound']:return panel
    # Extend front/back artwork across its outer turn-in, not just to the fold.
    if photo['placement']=='front':return _rect(panel['x'],0,geo['canvas_mm'][0]-panel['x'],geo['canvas_mm'][1])
    return _rect(0,0,panel['x']+panel['w'],geo['canvas_mm'][1])


def _crop_box(size,target,crop):
    iw,ih=size;ratio=target['w']/target['h']
    if iw/ih>ratio:ch=ih;cw=ih*ratio
    else:cw=iw;ch=iw/ratio
    cw/=crop['scale'];ch/=crop['scale'];left=(iw-cw)*crop['x'];top=(ih-ch)*crop['y']
    return (left,top,left+cw,top+ch)


def _font(style,pixels):
    path='/usr/share/fonts/truetype/dejavu/DejaVu'+('Serif' if style=='serif' else 'Sans')+'.ttf'
    return ImageFont.truetype(path,max(1,round(pixels)))


def _text_measure(block,dpi):
    w=block['w_mm']/25.4*dpi;h=block['h_mm']/25.4*dpi
    if block['rotation'] in [90,270]:w,h=h,w
    font=_font(block['font_style'],block['font_pt']/72*dpi)
    box=ImageDraw.Draw(Image.new('RGB',(1,1))).multiline_textbbox((0,0),block['text'],font=font,spacing=round(block['font_pt']/72*dpi*.2),align=block['align'])
    return box[2]-box[0],box[3]-box[1],w,h


def preflight(album,assets,image_loader=None):
    errors=[];warnings=[];metrics={}
    def err(code,message):errors.append({'code':code,'message':message})
    try:cover=normalize_cover(album.get('cover'),album,assets);geo=geometry(album,cover)
    except CoverError as exc:return {'ok':False,'production_allowed':False,'errors':[{'code':'invalid_cover','message':str(exc)}],'warnings':[],'metrics':{}}
    spec=_SPECS.get(cover['template_id'])
    if not spec:err('missing_supplier_spec','Select a supplier template before creating production artwork. Spine and wrap dimensions are not inferred from the page count.')
    else:
        size=album.get('product',{}).get('size_mm',[])
        if len(size)!=2 or any(abs(float(a)-b)>.05 for a,b in zip(size,spec['size_mm'])):err('size_mismatch','This cover template is for a different album size.')
        count=len(album.get('document',{}).get('spreads',[]))
        if count not in spec['spread_counts'] or album.get('product',{}).get('spread_count',count)!=count:err('stock_or_spread_count','The selected Lustre / thick black insert template does not match the current spread count.')
        if cover['material']!='photo-wrap':err('material_mismatch','This supplier file is for a custom photo cover. Linen and leather require their own manufacturing specification; they are not silently converted.')
    library=_assets(album,assets)
    if cover['photo']:
        a=library[cover['photo']['asset_id']];target=_photo_rect(geo,cover['photo'])
        try:
            loaded = _source_image(a,image_loader) if image_loader else None
            dims=loaded.size if loaded is not None else (a.get('display_width',a.get('width',0)),a.get('display_height',a.get('height',0)))
            if loaded is not None:
                metrics['color_management'] = loaded.info['folio_color_management']
                if not metrics['color_management']['source_profile_present']:
                    warnings.append({'code':'assumed_srgb','message':'Source has no embedded ICC profile. Its RGB or grayscale values are assumed sRGB; no source profile is invented.'})
            if min(dims)<=0:raise CoverError('Photograph dimensions are unavailable')
            box=_crop_box(dims,target,cover['photo']['crop']);ppi=min((box[2]-box[0])/(target['w']/25.4),(box[3]-box[1])/(target['h']/25.4));metrics.update(effective_ppi=round(ppi,2),image_display_size=list(dims),source_upscaled_to_grid=ppi < 300,production_grid_dpi=300)
            floor=float(album.get('product',{}).get('min_ppi',200))
            if ppi<floor:err('low_resolution',f'Cover photo is {ppi:.0f} PPI after crop; this product requires at least {floor:.0f} PPI.')
            elif ppi<300:warnings.append({'code':'below_recommended_ppi','message':f'Photo has {ppi:.0f} native PPI after crop. The supplier 300-DPI output grid requires resampling; this does not create detail. Review at print size.'})
            if cover['photo']['placement']=='wrap':warnings.append({'code':'spine_and_turn_in','message':'This photo crosses the spine and wraps around the cover. Check important subjects against the shown safe lines; no face-position check is claimed.'})
        except (CoverError,OSError,ValueError,ZeroDivisionError) as exc:err('image_unavailable',str(exc))
    for block in cover['texts']:
        panel=geo['panels'][block['panel']];safe=panel['safe'];x=panel['x']+block['x_mm'];y=panel['y']+block['y_mm']
        if not block['text'].strip():continue
        if x<safe['x']-.001 or y<safe['y']-.001 or x+block['w_mm']>safe['x']+safe['w']+.001 or y+block['h_mm']>safe['y']+safe['h']+.001:err('text_outside_safe','Text block '+block['id']+' extends beyond its panel safe area.')
        tw,th,bw,bh=_text_measure(block,300)
        if tw>bw+1 or th>bh+1:err('text_overflow','Text block '+block['id']+' does not fit its physical text box.')
    return {'ok':not errors,'production_allowed':not errors,'errors':errors,'warnings':warnings,'metrics':metrics,'geometry':geo,'template_id':cover['template_id'],'cover':cover}


def _render(album,assets,loader,width,guides):
    cover=normalize_cover(album.get('cover'),album,assets);geo=geometry(album,cover);cw,ch=geo['canvas_mm'];factor=width/cw;height=round(ch*factor)
    canvas=Image.new('RGB',(width,height),cover['background']);draw=ImageDraw.Draw(canvas)
    if cover['photo']:
        image=_source_image(_assets(album,assets)[cover['photo']['asset_id']],loader);target=_photo_rect(geo,cover['photo']);box=_crop_box(image.size,target,cover['photo']['crop'])
        photo=image.crop(box).resize((max(1,round(target['w']*factor)),max(1,round(target['h']*factor))),Image.Resampling.LANCZOS)
        canvas.paste(photo,(round(target['x']*factor),round(target['y']*factor)),photo if photo.mode=='RGBA' else None)
    for block in cover['texts']:
        if not block['text'].strip():continue
        bw=max(1,round(block['w_mm']*factor));bh=max(1,round(block['h_mm']*factor));size=(bh,bw) if block['rotation'] in [90,270] else (bw,bh)
        tile=Image.new('RGBA',size,(0,0,0,0));td=ImageDraw.Draw(tile);font=_font(block['font_style'],block['font_pt']/72*25.4*factor);spacing=round(block['font_pt']/72*25.4*factor*.2)
        bbox=td.multiline_textbbox((0,0),block['text'],font=font,spacing=spacing,align=block['align']);tw,th=bbox[2]-bbox[0],bbox[3]-bbox[1]
        x=0 if block['align']=='left' else (size[0]-tw if block['align']=='right' else (size[0]-tw)/2)
        td.multiline_text((x-bbox[0],(size[1]-th)/2-bbox[1]),block['text'],font=font,fill=block['color'],spacing=spacing,align=block['align'])
        if block['rotation']:tile=tile.rotate(-block['rotation'],expand=True)
        panel=geo['panels'][block['panel']];canvas.paste(tile,(round((panel['x']+block['x_mm'])*factor),round((panel['y']+block['y_mm'])*factor)),tile)
    if guides:
        for name,panel in geo['panels'].items():
            if panel['w']<=0:continue
            x,y,w,h=[panel[k]*factor for k in ['x','y','w','h']];draw.rectangle((x,y,x+w,y+h),outline='#e1a641',width=2)
            safe=panel['safe'];sx,sy,sw,sh=[safe[k]*factor for k in ['x','y','w','h']];draw.rectangle((sx,sy,sx+sw,sy+sh),outline='#36afd4',width=2);draw.text((x+6,y+5),name.upper(),font=_font('sans',max(10,width/100)),fill='#36afd4')
        if not geo['supplier_bound']:draw.text((10,10),'CONCEPT PREVIEW - NO SUPPLIER COVER SPEC',font=_font('sans',max(10,width/65)),fill='#ffffff')
    return canvas


def render_cover(album,assets,image_loader,width=1600,guides=False):
    width=round(_number(width,'Preview width',64,2400))
    return _render(album,assets,image_loader,width,bool(guides))


def export_production(album,assets,image_loader):
    report=preflight(album,assets,image_loader)
    if not report['production_allowed']:raise CoverError('; '.join(e['message'] for e in report['errors']))
    spec=_SPECS[report['template_id']];image=_render(album,assets,image_loader,spec['canvas_px'][0],False)
    assert list(image.size)==spec['canvas_px']
    stream=BytesIO();icc=ImageCms.ImageCmsProfile(ImageCms.createProfile('sRGB')).tobytes();image.save(stream,'JPEG',quality=95,subsampling=0,dpi=(300,300),icc_profile=icc)
    content=stream.getvalue();report.update(width=image.width,height=image.height,dpi=300,color_profile='sRGB',format='JPEG',sha256=hashlib.sha256(content).hexdigest(),bytes=len(content),guides_in_production=False,source_original_modified=False,source_upscaled_to_grid=report['metrics'].get('source_upscaled_to_grid',False),native_photo_ppi=report['metrics'].get('effective_ppi'))
    return content,report
