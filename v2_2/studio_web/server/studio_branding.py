"""Studio-specific logo/cover uploads, independent of Gallery subscription branding."""
import copy,hashlib,io,re,uuid
from PIL import Image,ImageOps
ROLES={'logo':5*1024**2,'cover_logo':5*1024**2,'cover':50*1024**2}
class BrandingError(ValueError):
 def __init__(self,message,status_code=400):super().__init__(message);self.status_code=status_code

def validate(raw,role):
 if role not in ROLES:raise BrandingError('Choose logo, cover logo or cover image')
 if not raw or len(raw)>ROLES[role]:raise BrandingError('Image exceeds the permitted upload size',413)
 try:
  with Image.open(io.BytesIO(raw)) as image:
   if image.format not in {'JPEG','PNG'} or image.width*image.height>80000000:raise BrandingError('Choose a JPEG or PNG image of a reasonable pixel size')
   image.load();w,h=image.size;ext='.jpg' if image.format=='JPEG' else '.png';mime='image/jpeg' if ext=='.jpg' else 'image/png'
 except (OSError,ValueError,Image.DecompressionBombError) as exc:raise BrandingError('The branding image cannot be decoded') from exc
 return {'width':w,'height':h,'extension':ext,'mime':mime,'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw)}

def white_logo(raw):
 with Image.open(io.BytesIO(raw)) as source:
  source=ImageOps.exif_transpose(source)
  if source.mode in {'RGBA','LA'} or source.info.get('transparency') is not None:alpha=source.convert('RGBA').getchannel('A')
  else:alpha=ImageOps.invert(source.convert('L'))
  output=Image.new('RGBA',source.size,'white');output.putalpha(alpha);buffer=io.BytesIO();output.save(buffer,'PNG');return buffer.getvalue()

def register(state,role,metadata,identifier=None):
 identifier=identifier or 'SB-'+uuid.uuid4().hex
 item={'id':identifier,'role':role,'url':'/api/studio/branding/assets/'+identifier,**metadata}
 state.setdefault('studio_branding_assets',[]).append(item);state.setdefault('studio_settings',{})[role+'_asset_id']=identifier
 return copy.deepcopy(item)

def settings(state):
 current=state.get('studio_settings',{});assets=state.get('studio_branding_assets',[])
 result={k:copy.deepcopy(current.get(k,d)) for k,d in {'background_color':'#ffffff','accent_color':'#279b8c','font_theme':'serif','cover_focal_x':.5,'cover_focal_y':.5}.items()}
 for role in ROLES:
  item=next((x for x in assets if x['id']==current.get(role+'_asset_id') and x['role']==role and not x.get('deleted')),None)
  if item:result[role+'_asset']=copy.deepcopy(item)
 return result
