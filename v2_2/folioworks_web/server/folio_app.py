"""FolioWorks: independent album projects, immutable photo imports and exports."""
import copy,datetime as dt,hashlib,hmac,io,json,math,os,re,secrets,sqlite3,sys,threading,uuid,zipfile
from pathlib import Path
from flask import abort,jsonify,request,send_file,send_from_directory
from PIL import Image,ImageOps,UnidentifiedImageError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT.parent))
try:
    from web_common.credential_safe_http import Application, RequestHandler as FolioRequestHandler
except ModuleNotFoundError:
    from credential_safe_http import Application, RequestHandler as FolioRequestHandler
import folio_core as core
import folio_design as design
import folio_cover as covers

DATA=Path(os.environ.get('FOLIO_DATA','/var/lib/osworld-dev-web/folio'))
DB=DATA/'folio.sqlite3';BUILD=ROOT/'frontend/dist'
KEY=Path(os.environ.get('FOLIO_ADMIN_KEY',str(DATA.parent / 'private/folio-admin.key')))
DATA.mkdir(parents=True,exist_ok=True)
app=Application(__name__,static_folder=None);app.config['MAX_CONTENT_LENGTH']=512*1024*1024
LOCK=threading.RLock()
now=core.now;entity=core.entity

def connection():
 db=sqlite3.connect(DB,timeout=30);db.execute('PRAGMA journal_mode=WAL')
 db.execute('CREATE TABLE IF NOT EXISTS workspaces(identity TEXT PRIMARY KEY,state TEXT NOT NULL)')
 db.execute('CREATE TABLE IF NOT EXISTS audit(seq INTEGER PRIMARY KEY AUTOINCREMENT,identity TEXT,at TEXT,action TEXT,payload TEXT,previous_hash TEXT,sha256 TEXT)')
 return db

def identity():
 value=request.cookies.get('user_id','studio-demo')
 if not re.fullmatch('[A-Za-z0-9_-]{1,64}',value):abort(400,'Invalid workspace identity')
 return value

def read_state(db=None,who=None):
 db=db or connection();who=who or identity();row=db.execute('SELECT state FROM workspaces WHERE identity=?',(who,)).fetchone()
 return json.loads(row[0]) if row else {'workspace':{'name':'FolioWorks'},'projects':[],'albums':[],'assets':[],'imports':[]}

def record(db,state,action,payload,who=None):
 who=who or identity();previous=db.execute('SELECT sha256 FROM audit WHERE identity=? ORDER BY seq DESC LIMIT 1',(who,)).fetchone();previous=previous[0] if previous else '0'*64
 at=now();serialized=json.dumps(payload,sort_keys=True,ensure_ascii=False);digest=hashlib.sha256((previous+at+action+serialized).encode()).hexdigest()
 db.execute('INSERT INTO audit(identity,at,action,payload,previous_hash,sha256) VALUES(?,?,?,?,?,?)',(who,at,action,serialized,previous,digest))
 db.execute('INSERT OR REPLACE INTO workspaces VALUES(?,?)',(who,json.dumps(state)));db.commit()

def confined(root,name,require=True):
 if not name or name.startswith('/') or '..' in name.split('/'):abort(404,'File unavailable')
 file=(root/name).resolve()
 if not file.is_relative_to(root.resolve()) or (require and not file.is_file()):abort(404,'File unavailable')
 return file

def media_path(asset):
 value=asset.get('path','').removeprefix('/media/');parts=value.split('/',2)
 if len(parts)!=3 or parts[0] not in ['library','previews','exports'] or not re.fullmatch('[A-Za-z0-9_-]{1,64}',parts[1]):abort(400,'Invalid photograph path')
 return confined(DATA,value,False)
core.media_path=media_path

def admin():
 expected=KEY.read_text().strip() if KEY.is_file() else ''
 if not expected or not hmac.compare_digest(request.headers.get('X-Admin-Token',''),expected):abort(403,'Administrator authorization required')

@app.errorhandler(400)
@app.errorhandler(403)
@app.errorhandler(404)
@app.errorhandler(409)
@app.errorhandler(413)
def error_response(error):return jsonify(ok=False,error=error.description),error.code

@app.after_request
def pin_workspace_link(response):
 value=request.args.get('cookie')
 if value and re.fullmatch('[A-Za-z0-9_-]{1,64}',value):response.set_cookie('user_id',value,max_age=2592000,samesite='Lax')
 return response

@app.get('/health')
def health():return jsonify(ok=True,service='folioworks',independent_database=True)

@app.get('/_osworld/healthz')
def osworld_healthz():return jsonify(ok=True,status='ok',service='folioworks',independent_database=True)

@app.route('/api/state',methods=['GET','PUT','DELETE'])
def administrative_state():
 admin()
 with LOCK,connection() as db:
  if request.method=='GET':return jsonify(state=read_state(db),audit=[dict(zip(['seq','at','action','payload','previous_hash','sha256'],r)) for r in db.execute('SELECT seq,at,action,payload,previous_hash,sha256 FROM audit WHERE identity=? ORDER BY seq',(identity(),))])
  if request.method=='DELETE':
   db.execute('DELETE FROM workspaces WHERE identity=?',(identity(),));db.execute('DELETE FROM audit WHERE identity=?',(identity(),));db.commit();return jsonify(ok=True)
  state=request.get_json().get('state')
  if not isinstance(state,dict) or any(k not in ['workspace','projects','albums','assets','imports','migration'] for k in state):abort(400,'Only album workspace entities are accepted')
  db.execute('INSERT OR REPLACE INTO workspaces VALUES(?,?)',(identity(),json.dumps(state)));db.commit();return jsonify(ok=True)

@app.get('/api/folio/workspace')
def workspace():
 state=read_state();state['cover_templates']=covers.templates()
 for album in state['albums']:album['cover_draft']=cover_value(album)
 return jsonify({**state,'workspace_identity':identity()})

def album_create(state,p):
 project=entity(state,'projects',p.get('project_id'));title=core.creation_text(p.get('title'),'Album title',True,200)
 product=p.get('product',{});size=product.get('size_mm',[304.8,304.8]);count=core.creation_number(product.get('spread_count',10),'Spread count',1,100,True)
 if not isinstance(size,list) or len(size)!=2:abort(400,'Page width and height are required')
 size=[core.creation_number(v,'Page size',50,610) for v in size]
 metadata=p.get('metadata',{});material=metadata.get('cover_material','linen')
 if material not in ['linen','leather','photo-wrap']:abort(400,'Unknown cover material')
 color=metadata.get('cover_color','#365e50')
 if not re.fullmatch('#[0-9a-fA-F]{6}',str(color)):abort(400,'Invalid cover colour')
 album={'id':'ALB-'+uuid.uuid4().hex[:12],'project_id':project['id'],'title':title,'product':{'name':'Layflat album','size_mm':size,'spread_count':count,'bleed_mm':3,'safe_mm':5,'min_ppi':200},'metadata':{'title':title,'cover_title':core.creation_text(metadata.get('cover_title'),'Cover title',False,200),'cover_subtitle':'','cover_material':material,'cover_color':color},'document':{'spreads':[{'id':'SP-'+uuid.uuid4().hex[:12],'title':'','background':'#ffffff','frames':[]} for _ in range(count)]},'proofs':[],'comments':[],'approval':'draft','order_status':'not_ordered','preflight':None,'created_at':now()}
 state['albums'].append(album);return album

@app.post('/api/action')
def action():
 p=request.get_json(silent=True) or {};kind=p.get('type');result={}
 with LOCK,connection() as db:
  db.execute('BEGIN IMMEDIATE');state=read_state(db)
  if kind=='project.create':
   project={'id':'FP-'+uuid.uuid4().hex[:12],'name':core.creation_text(p.get('name'),'Project name',True,200),'client_name':core.creation_text(p.get('client_name'),'Client name',False,200),'created_at':now()};state['projects'].append(project);result={'project':project}
  elif kind=='album.create':result={'album':album_create(state,p)}
  elif kind in ['album_update','album_save','album_publish_proof','album_resolve_comment','album_preflight','album_cover_save']:
   album=entity(state,'albums',p.get('album_id'))
   if kind=='album_cover_save':
    try:cover=covers.normalize_cover(p.get('cover'),album,state['assets'])
    except ValueError as exc:abort(400,str(exc))
    if cover!=album.get('cover'):
     album['cover']=cover;album.setdefault('metadata',{}).update(cover_material=cover['material'],cover_color=cover['background']);core.album_dirty(album)
    result={'cover':cover,'cover_preflight':covers.preflight(album,state['assets'],media_path)}
   elif kind=='album_update':
    core.allowed_patch(album.setdefault('metadata',{}),p.get('patch'),['title','cover_title','cover_subtitle','cover_material','cover_color']);core.album_dirty(album)
   elif kind=='album_save':
    core.validate_document(state,album,p.get('document'));album['document']=p['document'];core.album_dirty(album)
   elif kind=='album_publish_proof':
    core.validate_document(state,album,album['document'])
    if not any(f.get('asset_id') for s in album['document']['spreads'] for f in s.get('frames',[])):abort(409,'Add photographs before sharing a proof')
    if album.get('cover') is None:album['cover']=covers.normalize_cover(cover_value(album),album,state['assets'])
    ids=core.album_asset_ids(album)
    proof={'id':uuid.uuid4().hex,'version':max([v['version'] for v in album.get('proofs',[])]+[0])+1,'created_at':now(),'status':'pending_client','document':copy.deepcopy(album['document']),'metadata':copy.deepcopy(album['metadata']),'cover':copy.deepcopy(album.get('cover')),'assets':[copy.deepcopy(a) for a in state['assets'] if a['id'] in ids],'access_token':secrets.token_urlsafe(24)}
    album.setdefault('proofs',[]).append(proof);album['approval']='pending_client';result={'proof':proof}
   elif kind=='album_resolve_comment':
    comment=next((c for c in album.get('comments',[]) if c['id']==p.get('comment_id')),None)
    if not comment:abort(404,'Comment not found')
    comment.update(resolved=bool(p.get('resolved')),resolved_at=now())
   else:album['preflight']=core.preflight(state,album);result={'preflight':album['preflight']}
  else:abort(400,'Unknown album workspace action')
  record(db,state,kind,p)
 return jsonify(ok=True,**result)

def safe_filename(value):return re.sub(r'[^A-Za-z0-9._ -]+','_',Path(value or 'photograph').name)[:180] or 'photograph.jpg'

@app.post('/api/upload')
def upload():
 project_id=request.form.get('project_id');files=request.files.getlist('files')
 if not files or len(files)>500:abort(400,'Choose 1–500 photograph files')
 accepted=[];batch_id='IMP-'+uuid.uuid4().hex[:12];who=identity();written=[]
 with LOCK,connection() as db:
  state=read_state(db);entity(state,'projects',project_id)
  try:
   for file in files:
    raw=file.read()
    if not raw or len(raw)>100*1024*1024:abort(400,'Each photograph must be 1–100 MB')
    try:
     with Image.open(io.BytesIO(raw)) as img:
      if img.format not in ['JPEG','MPO','PNG','TIFF','WEBP']:abort(400,'Use JPEG, PNG, TIFF or WebP photograph files')
      img.load();display=ImageOps.exif_transpose(img);width,height=display.size
      if width*height>100000000:abort(400,'Photograph is too large')
      preview=display.convert('RGB');preview.thumbnail((700,700))
    except (UnidentifiedImageError,OSError,Image.DecompressionBombError):abort(400,'A photograph could not be decoded')
    name=safe_filename(file.filename);aid='FA-'+uuid.uuid4().hex[:16];version=1+max([a.get('version',1) for a in state['assets'] if a['project_id']==project_id and a.get('filename')==name]+[0])
    relative=f'library/{who}/{project_id}/{aid}_{name}';path=DATA/relative;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(raw);written.append(path)
    preview_relative=f'previews/{who}/{aid}.jpg';preview_path=DATA/preview_relative;preview_path.parent.mkdir(parents=True,exist_ok=True);preview.save(preview_path,'JPEG',quality=85);written.append(preview_path)
    asset={'id':aid,'project_id':project_id,'filename':name,'path':relative,'preview_path':preview_relative,'width':width,'height':height,'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'version':version,'import_id':batch_id,'role':'imported','created_at':now()}
    accepted.append(asset)
   state['assets'].extend(accepted);batch={'id':batch_id,'project_id':project_id,'version':len([i for i in state['imports'] if i['project_id']==project_id])+1,'created_at':now(),'method':'file_upload','asset_ids':[a['id'] for a in accepted],'filenames':[a['filename'] for a in accepted]};state['imports'].append(batch);record(db,state,'photos.import',{'import_id':batch_id,'project_id':project_id,'asset_ids':batch['asset_ids']})
  except BaseException:
   for path in written:path.unlink(missing_ok=True)
   raise
 return jsonify(ok=True,assets=accepted,import_batch=batch)

@app.post('/api/assets/<asset_id>/replace')
def replace_photo(asset_id):
 file=request.files.get('file')
 if not file:abort(400,'Choose a replacement photograph')
 raw=file.read(100*1024*1024+1)
 if not raw or len(raw)>100*1024*1024:abort(400,'Each photograph must be 1–100 MB')
 try:
  with Image.open(io.BytesIO(raw)) as source:
   if source.format not in ['JPEG','MPO','PNG','TIFF','WEBP']:abort(400,'Use JPEG, PNG, TIFF or WebP photograph files')
   source.load();display=ImageOps.exif_transpose(source);width,height=display.size
   if width*height>100000000:abort(400,'Photograph is too large')
   preview=display.convert('RGB');preview.thumbnail((700,700))
 except (UnidentifiedImageError,OSError,Image.DecompressionBombError):abort(400,'The replacement photograph could not be decoded')
 sha=hashlib.sha256(raw).hexdigest();written=[]
 with LOCK,connection() as db:
  db.execute('BEGIN IMMEDIATE');state=read_state(db);asset=entity(state,'assets',asset_id)
  if sha==asset.get('sha256'):return jsonify(ok=True,asset=asset,unchanged=True,changed_albums=[])
  name=safe_filename(file.filename);stamp=uuid.uuid4().hex[:16];who=identity()
  relative=f"library/{who}/{asset['project_id']}/{stamp}_{name}";path=DATA/relative
  preview_relative=f'previews/{who}/{stamp}.jpg';preview_path=DATA/preview_relative
  try:
   for file_path in [path,preview_path]:file_path.parent.mkdir(parents=True,exist_ok=True);written.append(file_path)
   path.write_bytes(raw);preview.save(preview_path,'JPEG',quality=85)
   previous={k:copy.deepcopy(asset[k]) for k in ['id','filename','path','preview_path','width','height','bytes','sha256','version','created_at'] if k in asset}
   asset.setdefault('revisions',[]).append(previous)
   asset.update(filename=name,path=relative,preview_path=preview_relative,width=width,height=height,bytes=len(raw),sha256=sha,version=asset.get('version',1)+1,role='retouched',updated_at=now())
   affected=[]
   for album in state['albums']:
    if asset_id in core.album_asset_ids(album):core.album_dirty(album);affected.append(album['id'])
   record(db,state,'photo.replace',{'asset_id':asset_id,'previous_sha256':previous.get('sha256'),'sha256':sha,'version':asset['version'],'changed_albums':affected})
  except BaseException:
   for file_path in written:file_path.unlink(missing_ok=True)
   raise
 return jsonify(ok=True,asset=asset,unchanged=False,changed_albums=affected)


@app.get('/media/<path:name>')
def media(name):
 file=confined(DATA,name);parts=name.split('/')
 if len(parts)<3 or parts[0] not in ['library','previews','exports'] or parts[1]!=identity():abort(404,'File unavailable')
 state=read_state();allowed={a.get(k) for a in state['assets'] for k in ['path','preview_path']}
 allowed.update(e.get('path') for a in state['albums'] for e in a.get('exports',[]))
 for album in state['albums']:
  for proof in album.get('proofs',[]):allowed.update(a.get(k) for a in proof.get('assets',[]) for k in ['path','preview_path'])
 if name not in allowed:abort(404,'File unavailable')
 return send_file(file)

def cover_value(album):
 if album.get('cover') is not None:return copy.deepcopy(album['cover'])
 meta=album.get('metadata') or {};w,h=album['product']['size_mm'];background=meta.get('cover_color','#365e50')
 color='#24342b' if sum(int(background[i:i+2],16) for i in [1,3,5])>420 else '#ffffff'
 texts=[]
 for key,y,pt in [('cover_title',.74,24),('cover_subtitle',.85,12)]:
  if meta.get(key):texts.append({'id':key,'text':meta[key],'panel':'front','x_mm':w*.1,'y_mm':h*y,'w_mm':w*.8,'h_mm':h*.1,'font_pt':pt,'color':color,'font_style':'serif','align':'center','rotation':0})
 return {'version':1,'template_id':'','material':meta.get('cover_material','linen'),'background':background,'photo':None,'texts':texts}

def cover_album(album):
 album=copy.deepcopy(album);album['cover']=cover_value(album);return album

def proof_matches_current(album,proof):
 return all(album.get(k)==proof.get(k) for k in ['document','metadata','cover'])

def current_approved(album):
 proof=(album.get('proofs') or [None])[-1]
 return bool(proof and album.get('approval')=='approved' and proof.get('status')=='approved' and proof_matches_current(album,proof))

def selected_document(state,album,proof_id):
 if not proof_id:return state,album
 proof=next((p for p in album.get('proofs',[]) if p['id']==proof_id),None)
 if not proof:abort(404,'Proof not found')
 state=copy.deepcopy(state);album=copy.deepcopy(album);album['document']=proof['document'];album['metadata']=proof.get('metadata',album['metadata'])
 album['cover']=copy.deepcopy(proof.get('cover'))
 if proof.get('assets'):state['assets']=proof['assets']
 return state,album

@app.get('/api/albums/<album_id>/cover.jpg')
def cover_preview(album_id):
 state=read_state();album=entity(state,'albums',album_id);state,album=selected_document(state,album,request.args.get('proof'))
 try:photo=covers.render_cover(cover_album(album),state['assets'],media_path,width=1600,guides=request.args.get('guides')=='1')
 except ValueError as exc:abort(400,str(exc))
 out=io.BytesIO();photo.save(out,'JPEG',quality=90);out.seek(0);return send_file(out,mimetype='image/jpeg')

@app.get('/api/albums/<album_id>/cover/preflight')
def cover_preflight(album_id):
 state=read_state();album=entity(state,'albums',album_id)
 return jsonify(covers.preflight(cover_album(album),state['assets'],media_path))

@app.get('/api/albums/<album_id>/cover-production.jpg')
def cover_production(album_id):
 state=read_state();album=entity(state,'albums',album_id)
 if not current_approved(album):abort(409,'The current cover proof requires client approval')
 try:raw,report=covers.export_production(album,state['assets'],media_path)
 except ValueError as exc:abort(409,str(exc))
 name=album_id+'-cover-production.jpg';file=save_export(album_id,raw,name,'production_cover');return send_file(file,as_attachment=True,download_name=name)

@app.get('/api/albums/<album_id>/spreads/<spread_id>.jpg')
def preview(album_id,spread_id):
 state=read_state();album=entity(state,'albums',album_id);state,album=selected_document(state,album,request.args.get('proof'));spread=next((s for s in album['document']['spreads'] if s['id']==spread_id),None)
 if not spread:abort(404,'Spread not found')
 out=io.BytesIO();core.render_spread(state,album,spread).save(out,'JPEG',quality=90);out.seek(0);return send_file(out,mimetype='image/jpeg')

def pdf_bytes(state,album):
 from reportlab.pdfgen.canvas import Canvas
 from reportlab.lib.utils import ImageReader
 from reportlab.lib.units import mm
 pw,ph=album['product']['size_mm'];out=io.BytesIO();canvas=Canvas(out,pagesize=(pw*2*mm,ph*mm));canvas.setTitle(album['metadata'].get('cover_title','Album proof'));canvas.setAuthor('FolioWorks')
 if album.get('cover'):
  cover_image=covers.render_cover(album,state['assets'],media_path,width=2400);geo=covers.geometry(album);cw,ch=geo['canvas_mm'];canvas.setPageSize((cw*mm,ch*mm));page=io.BytesIO();cover_image.save(page,'JPEG',quality=90);page.seek(0);canvas.drawImage(ImageReader(page),0,0,width=cw*mm,height=ch*mm);canvas.showPage();canvas.setPageSize((pw*2*mm,ph*mm))
 for spread in album['document']['spreads']:
  page=io.BytesIO();core.render_spread(state,album,spread,2400).save(page,'JPEG',quality=90);page.seek(0);canvas.drawImage(ImageReader(page),0,0,width=pw*2*mm,height=ph*mm);canvas.showPage()
 canvas.save();return out.getvalue()

def save_export(album_id,content,filename,kind,proof_id=None):
 who=identity();eid='EXP-'+uuid.uuid4().hex[:12];path=f'exports/{who}/{eid}/{filename}';file=DATA/path;file.parent.mkdir(parents=True,exist_ok=True);file.write_bytes(content)
 with LOCK,connection() as db:
  state=read_state(db);album=entity(state,'albums',album_id);item={'id':eid,'filename':filename,'path':path,'kind':kind,'proof_id':proof_id,'bytes':len(content),'sha256':hashlib.sha256(content).hexdigest(),'created_at':now()};album.setdefault('exports',[]).append(item);record(db,state,'album.export',item)
 return file

@app.get('/api/albums/<album_id>/proof.pdf')
def pdf(album_id):
 state=read_state();album=entity(state,'albums',request.view_args['album_id']);proof_id=request.args.get('proof');state,album=selected_document(state,album,proof_id);filename=album['id']+'-proof.pdf';file=save_export(album['id'],pdf_bytes(state,album),filename,'proof_pdf',proof_id);return send_file(file,as_attachment=True,download_name=filename)

@app.get('/api/albums/<album_id>/spreads.zip')
def spreads_zip(album_id):
 state=read_state();album=entity(state,'albums',album_id);mode=request.args.get('mode','proof')
 if mode not in ['proof','production']:abort(400,'Unknown export mode')
 if mode=='production':
  if not current_approved(album):abort(409,'The current album proof requires client approval')
  if not core.preflight(state,album)['ok']:abort(409,'Resolve preflight errors before production export')
 out=io.BytesIO();width=round(2*album['product']['size_mm'][0]/25.4*300) if mode=='production' else 2400
 with zipfile.ZipFile(out,'w',zipfile.ZIP_STORED) as archive:
  for index,spread in enumerate(album['document']['spreads']):
   photo=io.BytesIO();core.render_spread(state,album,spread,width).save(photo,'JPEG',quality=95,dpi=(300,300));archive.writestr(f'{index+1:02d}-{safe_filename(spread.get("title") or spread["id"])}.jpg',photo.getvalue())
 filename=album_id+'-'+mode+'-spreads.zip';file=save_export(album_id,out.getvalue(),filename,mode+'_spreads');return send_file(file,as_attachment=True,download_name=filename)

def matching_client_proofs(who,state,proof_id,token):
 # A namespace locates a mock workspace; possession of its invitation token is
 # still required. Neither the namespace nor the owner cookie is a login.
 matches=[]
 for album in state.get('albums',[]):
  for proof in album.get('proofs',[]):
   stored=proof.get('access_token')
   if proof.get('id')==proof_id and isinstance(stored,str) and stored and secrets.compare_digest(token.encode('utf-8'),stored.encode('utf-8')):
    matches.append((who,state,album,proof))
 return matches


def client_lookup(proof_id):
 token=request.args.get('token') or request.headers.get('X-Proof-Token','')
 if not token:abort(403,'The invitation link is required')
 namespaces=request.args.getlist('workspace')
 if namespaces and (len(namespaces)!=1 or not re.fullmatch('[A-Za-z0-9_-]{1,64}',namespaces[0])):
  abort(400,'Invalid proof workspace')
 with connection() as db:
  rows=list(db.execute('SELECT identity,state FROM workspaces WHERE identity=?',(namespaces[0],))) if namespaces else list(db.execute('SELECT identity,state FROM workspaces'))
 matches=[]
 for who,raw in rows:matches.extend(matching_client_proofs(who,json.loads(raw),proof_id,token))
 # Explicit invitation namespaces cannot fall through to another workspace.
 # Legacy links may use an existing matching owner session, or an unambiguous
 # token. Cloned historical invitations must never choose database row order.
 if not namespaces:
  session=request.cookies.get('user_id','')
  if re.fullmatch('[A-Za-z0-9_-]{1,64}',session):
   local=[match for match in matches if match[0]==session]
   if local:matches=local
 if len(matches)>1:abort(409,'This invitation exists in multiple workspaces. Ask your photographer for a workspace-specific proof link.')
 if matches:return matches[0]
 abort(404,'Proof invitation unavailable')

@app.get('/api/client/proofs/<proof_id>')
def client_proof(proof_id):
 who,state,album,proof=client_lookup(proof_id)
 return jsonify(workspace_identity=who,id=proof['id'],album_title=proof.get('metadata',{}).get('title',album.get('title','Album')),version=proof['version'],status=proof.get('status'),is_current=bool(album.get('proofs') and album['proofs'][-1]['id']==proof_id and album.get('approval')!='design_changed' and proof_matches_current(album,proof)),has_cover=bool(proof.get('cover')),spreads=[{'id':s['id'],'title':s.get('title','')} for s in proof['document']['spreads']],comments=[c for c in album.get('comments',[]) if c.get('proof_id')==proof_id],page_size=album['product']['size_mm'])

@app.get('/api/client/proofs/<proof_id>/cover.jpg')
def client_cover(proof_id):
 who,state,album,proof=client_lookup(proof_id);state,album=selected_document(state,album,proof_id)
 if not album.get('cover'):abort(404,'This proof has no cover artwork')
 try:photo=covers.render_cover(album,state['assets'],media_path,width=1600)
 except ValueError as exc:abort(400,str(exc))
 out=io.BytesIO();photo.save(out,'JPEG',quality=90);out.seek(0);return send_file(out,mimetype='image/jpeg')

@app.get('/api/client/proofs/<proof_id>/spreads/<spread_id>.jpg')
def client_spread(proof_id,spread_id):
 who,state,album,proof=client_lookup(proof_id);state,album=selected_document(state,album,proof_id);spread=next((s for s in album['document']['spreads'] if s['id']==spread_id),None)
 if not spread:abort(404,'Spread unavailable')
 out=io.BytesIO();core.render_spread(state,album,spread,2200).save(out,'JPEG',quality=90);out.seek(0);return send_file(out,mimetype='image/jpeg')

@app.post('/api/client/proofs/<proof_id>/response')
def client_response(proof_id):
 who,_,_,invitation=client_lookup(proof_id);p=request.get_json(silent=True) or {}
 with LOCK,connection() as db:
  state=read_state(db,who);matches=matching_client_proofs(who,state,proof_id,invitation['access_token'])
  if not matches:abort(404,'Proof invitation unavailable')
  if len(matches)>1:abort(409,'This proof invitation is ambiguous in its workspace')
  _,_,album,proof=matches[0]
  if p.get('type')=='comment':
   body=core.creation_text(p.get('body'),'Comment',True,4000,True)
   if p.get('spread_id') not in ({s['id'] for s in proof['document']['spreads']}|({'__cover__'} if proof.get('cover') else set())):abort(400,'Choose a proof spread or cover')
   x,y=p.get('x',.5),p.get('y',.5)
   if any(not isinstance(v,(float,int)) or not math.isfinite(v) or not 0<=v<=1 for v in [x,y]):abort(400,'Invalid comment position')
   album.setdefault('comments',[]).append({'id':uuid.uuid4().hex,'proof_id':proof_id,'version':proof['version'],'spread_id':p['spread_id'],'x':x,'y':y,'body':body,'author':'Client','resolved':False,'at':now()})
  elif p.get('type')=='respond':
   if album['proofs'][-1]['id']!=proof_id or album.get('approval')=='design_changed' or not proof_matches_current(album,proof):abort(409,'This proof has been superseded')
   status=p.get('status')
   if status not in ['approved','changes_requested']:abort(400,'Choose approval or request changes')
   proof.update(status=status,responded_at=now());album['approval']=status
  else:abort(400,'Unknown client response')
  record(db,state,'client.proof.'+p['type'],{'proof_id':proof_id,**p},who)
 return jsonify(ok=True)

@app.get('/fonts/Folio<face>.ttf')
def editor_font(face):
    path = design.FONTS.get(face)
    if not path or not Path(path).is_file():
        abort(404, 'Typeface unavailable')
    return send_file(path, mimetype='font/ttf')


@app.get('/')
@app.get('/<path:name>')
def frontend(name=''):
 if name.startswith(('api/','media/','fonts/')):abort(404,'Not found')
 file=BUILD/name if name else None
 if file and file.is_file():return send_from_directory(BUILD,name)
 return send_from_directory(BUILD,'index.html')

if __name__=='__main__':app.run(host=os.environ.get('HOST','127.0.0.1'),port=int(os.environ.get('PORT','8048')),threaded=True,request_handler=FolioRequestHandler)
