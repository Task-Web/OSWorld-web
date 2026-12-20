"""Versioned Pixieset-style watermark definitions and real Pillow compositing.

A stored photo owns a deep-copied watermark_snapshot. Editing a definition affects
future uploads; reprocessing explicitly changes snapshots in one collection.
Original photograph files are never opened for writing by this module.
"""
import copy,datetime as dt,hashlib,io,math,os,re,uuid
from pathlib import Path
from flask import abort
from PIL import Image,ImageDraw,ImageFont,ImageOps,UnidentifiedImageError

SUPPORTED={'watermark.save','watermark.delete','gallery.assets.reprocess_watermark'}
FONT_STYLES=('sans','sans-bold','sans-italic','serif','serif-bold','serif-italic','script')
DATA_ROOT=Path(os.environ.get('STUDIO_DATA','/var/lib/osworld-dev-web/studio'))
MAX_IMAGE_BYTES=15*1024*1024
MAX_IMAGE_PIXELS=20000000


def _now():return dt.datetime.now(dt.timezone.utc).isoformat()

def _settings(state):
 settings=state.setdefault('gallery_settings',{})
 settings.setdefault('watermarks',[]);settings.setdefault('watermark_images',[]);settings.setdefault('watermark_web_downloads',False)
 return settings

def _number(value,name,minimum=0,maximum=100,integer=False):
 if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or not minimum<=value<=maximum or (integer and value!=int(value)):abort(400,f'{name} must be {minimum}–{maximum}')
 return int(value) if integer else value

def _text(value,name,required=False,limit=240):
 if not isinstance(value,str) or len(value)>limit or (required and not value.strip()) or '\x00' in value:abort(400,f'Invalid {name}')
 return value.strip()

def _image_record(state,image_id):
 item=next((v for v in _settings(state)['watermark_images'] if v.get('id')==image_id),None)
 if not item:abort(400,'Choose an uploaded watermark image from this workspace')
 return item

def _validate(state,raw,existing=None):
 if not isinstance(raw,dict):abort(400,'Watermark definition required')
 allowed={'id','name','type','text','font_style','color','scale','opacity','position','image_id','revision','created_at','updated_at'}
 if set(raw)-allowed:abort(400,'Unsupported watermark fields')
 kind=raw.get('type','text')
 if kind not in ['text','image']:abort(400,'Choose a text or image watermark')
 style=raw.get('font_style','sans')
 if style not in FONT_STYLES:abort(400,'Unknown watermark font style')
 color=raw.get('color','#ffffff')
 if not isinstance(color,str) or not re.fullmatch('#[0-9A-Fa-f]{6}',color):abort(400,'Use a six-digit watermark colour')
 item={'id':existing['id'] if existing else 'WM-'+uuid.uuid4().hex[:16],'name':_text(raw.get('name',''),'watermark name',True,100),'type':kind,'text':_text(raw.get('text',''),'watermark text',kind=='text'),'font_style':style,'color':color.lower(),'scale':_number(raw.get('scale',25),'Scale'),'opacity':_number(raw.get('opacity',50),'Opacity'),'position':_number(raw.get('position',8),'Position',0,8,True),'revision':(existing.get('revision',1)+1) if existing else 1,'created_at':existing.get('created_at',_now()) if existing else _now(),'updated_at':_now()}
 if kind=='image':
  image=_image_record(state,raw.get('image_id'));item['image_id']=image['id']
 return item

def _snapshot(state,definition):
 if definition is None:return None
 snapshot=copy.deepcopy(definition)
 if snapshot.get('type')=='image':snapshot['image']=copy.deepcopy(_image_record(state,snapshot.get('image_id')))
 snapshot['captured_at']=_now()
 return snapshot

def for_upload(state,gallery):
 """Capture a selected definition for one future upload; never return a live ref."""
 if gallery.get('watermark') is False:return None
 settings=_settings(state);selected=gallery.get('watermark_id') or settings.get('default_watermark_id')
 if selected:
  definition=next((v for v in settings['watermarks'] if v.get('id')==selected),None)
  if not definition:abort(409,'The selected watermark is no longer available')
  return _snapshot(state,definition)
 if settings['watermarks']:return _snapshot(state,settings['watermarks'][0])
 # Compatibility for the pre-template gallery watermark switch.
 if not gallery.get('watermark',False):return None
 return {'id':'legacy-studio-text','name':'Studio watermark','type':'text','text':gallery.get('studio_name') or state.get('workspace',{}).get('name') or 'Lumen Studios','font_style':'sans','color':'#ffffff','scale':25,'opacity':40,'position':8,'revision':1,'captured_at':_now()}

def for_asset(state,gallery,asset):
 """Use the captured photo version, including an explicitly disabled snapshot."""
 if 'watermark_snapshot' in asset:return copy.deepcopy(asset['watermark_snapshot'])
 return for_upload(state,gallery)

def freeze_existing(state,gallery):
 """Call before changing a legacy gallery's watermark choice; no file writes."""
 changed=0
 for asset in state.get('assets',[]):
  if asset.get('gallery_id')==gallery['id'] and asset.get('project_id')==gallery.get('project_id') and 'watermark_snapshot' not in asset:
   asset['watermark_snapshot']=for_upload(state,gallery);changed+=1
 return changed

def handle(state,kind,payload):
 if kind not in SUPPORTED:abort(400,'Unknown watermark action')
 settings=_settings(state)
 if kind=='watermark.save':
  raw=payload.get('watermark',payload.get('definition',payload))
  existing=None
  if isinstance(raw,dict) and raw.get('id'):
   existing=next((v for v in settings['watermarks'] if v.get('id')==raw['id']),None)
   if not existing:abort(404,'Watermark not found')
  item=_validate(state,raw,existing)
  # Freeze the pre-edit version only after all validation passes.
  for gallery in state.get('galleries',[]):freeze_existing(state,gallery)
  if existing:settings['watermarks'][settings['watermarks'].index(existing)]=item
  else:settings['watermarks'].append(item)
  return {'watermark':copy.deepcopy(item)}
 if kind=='watermark.delete':
  watermark_id=payload.get('id') or payload.get('watermark_id');item=next((v for v in settings['watermarks'] if v.get('id')==watermark_id),None)
  if not item:abort(404,'Watermark not found')
  for gallery in state.get('galleries',[]):freeze_existing(state,gallery)
  settings['watermarks'].remove(item)
  if settings.get('default_watermark_id')==watermark_id:settings['default_watermark_id']=None
  for gallery in state.get('galleries',[]):
   if gallery.get('watermark_id')==watermark_id:gallery.update(watermark_id=None,watermark=False)
  # Image files remain available for already captured asset versions.
  return {'deleted_watermark_id':watermark_id}
 gallery=next((v for v in state.get('galleries',[]) if v.get('id')==payload.get('gallery_id')),None)
 if not gallery:abort(404,'Collection not found in this workspace')
 snapshot=for_upload(state,gallery);ids=[];at=_now()
 for asset in state.get('assets',[]):
  if asset.get('gallery_id')==gallery['id'] and asset.get('project_id')==gallery.get('project_id'):
   asset['watermark_snapshot']=copy.deepcopy(snapshot);asset['watermark_reprocessed_at']=at;ids.append(asset['id'])
 return {'gallery_id':gallery['id'],'reprocessed_asset_ids':ids,'reprocessed_count':len(ids)}

def store_image(state,file,DATA,identity):
 """Normalize an uploaded logo to a controlled PNG, preserving its alpha."""
 if not isinstance(identity,str) or not re.fullmatch('[A-Za-z0-9_-]{1,64}',identity):abort(400,'Invalid workspace identity')
 raw=file.read(MAX_IMAGE_BYTES+1)
 if not raw or len(raw)>MAX_IMAGE_BYTES:abort(400,'Upload a watermark image up to 15 MB')
 try:
  with Image.open(io.BytesIO(raw)) as opened:
   if opened.width*opened.height>MAX_IMAGE_PIXELS:abort(400,'Watermark image is too large')
   if opened.format not in ['PNG','JPEG','WEBP','TIFF']:abort(400,'Use PNG, JPEG, WebP or TIFF for the watermark image')
   opened.load();image=ImageOps.exif_transpose(opened).convert('RGBA')
 except (UnidentifiedImageError,OSError,Image.DecompressionBombError):abort(400,'The watermark image could not be decoded')
 image_id='WMI-'+uuid.uuid4().hex;relative=f'watermarks/{identity}/{image_id}.png';path=Path(DATA)/relative
 root=Path(DATA).resolve();parent=path.parent;parent.mkdir(parents=True,exist_ok=True,mode=0o700)
 if not parent.resolve().is_relative_to(root/'watermarks'):abort(400,'Invalid watermark upload directory')
 encoded=io.BytesIO();image.save(encoded,'PNG');content=encoded.getvalue()
 with path.open('xb') as output:output.write(content)
 metadata={'id':image_id,'path':relative,'url':'/media/'+relative,'width':image.width,'height':image.height,'sha256':hashlib.sha256(content).hexdigest()}
 _settings(state)['watermark_images'].append(metadata)
 return copy.deepcopy(metadata)

def _font(style,size):
 root=Path('/usr/share/fonts/truetype/dejavu')
 filenames={'sans':'DejaVuSans.ttf','sans-bold':'DejaVuSans-Bold.ttf','sans-italic':'DejaVuSans-Oblique.ttf','serif':'DejaVuSerif.ttf','serif-bold':'DejaVuSerif-Bold.ttf','serif-italic':'DejaVuSerif-Italic.ttf'}
 path=Path('/usr/share/fonts/opentype/urw-base35/Z003-MediumItalic.otf') if style=='script' else root/filenames.get(style,filenames['sans'])
 try:return ImageFont.truetype(str(path),max(1,size))
 except OSError:return ImageFont.load_default(size=max(1,size))

def _image_path(metadata):
 value=metadata.get('path','');parts=value.split('/')
 if len(parts)!=3 or parts[0]!='watermarks' or not re.fullmatch('[A-Za-z0-9_-]{1,64}',parts[1]) or not re.fullmatch('WMI-[a-f0-9]{32}\\.png',parts[2]):abort(400,'Invalid watermark image path')
 root=(DATA_ROOT/'watermarks').resolve();path=(DATA_ROOT/value).resolve()
 if not path.is_relative_to(root) or not path.is_file():abort(400,'Watermark image is unavailable')
 return path

def apply(image,definition):
 """Return a composited copy. The supplied image and source file stay unchanged."""
 base=image.convert('RGBA').copy()
 def result():return base if image.mode=='RGBA' else base.convert('RGB')
 if not definition or definition.get('scale',0)<=0 or definition.get('opacity',0)<=0:return result()
 scale=_number(definition.get('scale',25),'Scale');opacity=_number(definition.get('opacity',50),'Opacity');position=_number(definition.get('position',8),'Position',0,8,True)
 margin=round(min(base.size)*.025)
 target=max(1,min(round(base.width*scale/100),base.width-2*margin));max_height=max(1,base.height-2*margin)
 if definition.get('type')=='image':
  metadata=definition.get('image')
  if not isinstance(metadata,dict):abort(400,'A captured watermark image is required')
  path=_image_path(metadata)
  if metadata.get('sha256') and hashlib.sha256(path.read_bytes()).hexdigest()!=metadata['sha256']:abort(409,'The captured watermark image has changed')
  with Image.open(path) as logo:mark=logo.convert('RGBA')
  factor=min(target/mark.width,max_height/mark.height);mark=mark.resize((max(1,round(mark.width*factor)),max(1,round(mark.height*factor))),Image.Resampling.LANCZOS)
 else:
  value=definition.get('text','')
  if not value:return result()
  style=definition.get('font_style','sans');font=_font(style,max(1,round(target/max(len(value),1)*1.7)));box=font.getbbox(value);ratio=min(target/max(box[2]-box[0],1),max_height/max(box[3]-box[1],1));font=_font(style,max(1,round(font.size*ratio)));box=font.getbbox(value);mark=Image.new('RGBA',(max(1,box[2]-box[0]),max(1,box[3]-box[1])),(0,0,0,0));ImageDraw.Draw(mark).text((-box[0],-box[1]),value,font=font,fill=definition.get('color','#ffffff'))
 mark.putalpha(mark.getchannel('A').point(lambda alpha:round(alpha*opacity/100)))
 col=position%3;row=position//3
 x=[margin,(base.width-mark.width)//2,base.width-mark.width-margin][col];y=[margin,(base.height-mark.height)//2,base.height-mark.height-margin][row]
 base.alpha_composite(mark,(max(0,x),max(0,y)))
 return result()
