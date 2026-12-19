"""Studio and client gallery service. Administrative state is separate from GUI APIs."""
import copy
import base64
import datetime as dt
from decimal import Decimal, InvalidOperation
import hashlib
import hmac
import io
import json
import math
import os
from pathlib import Path
import re
import secrets
import sqlite3
import threading
from types import SimpleNamespace
import uuid
from flask import abort, jsonify, request, send_file, send_from_directory, g, has_request_context
from PIL import Image, ImageOps
import sys
import urllib.request
import urllib.error

# These modules are part of the protected server checkout, never user uploads.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import gallery_business
import gallery_store
import gallery_metadata
import gallery_marketing
import gallery_sharing
import gallery_share_worker
import gallery_share_transport
import gallery_unsubscribe
import gallery_expiry
import gallery_deliveries
import gallery_delivery_files
import watermarks
import studio_business
import studio_native_reply
import studio_thread_sync
import studio_notifications
import studio_owner_notifications
import studio_mail_links
import studio_attachments
import studio_mailhub
import studio_contact_forms
import studio_branding
import gallery_clients
import studio_booking
import studio_revisions
import studio_delivery
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from web_common.credential_safe_http import Application, RequestHandler as StudioRequestHandler
except ModuleNotFoundError:
    from credential_safe_http import Application, RequestHandler as StudioRequestHandler

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(os.environ.get('STUDIO_DATA', '/var/lib/osworld-dev-web/studio'))
DB = DATA / 'studio.sqlite3'
MEDIA = DATA
watermarks.DATA_ROOT = DATA
BUILD = ROOT / 'frontend/dist'
ADMIN_FILE = Path(os.environ.get('STUDIO_ADMIN_KEY', str(DATA.parent / 'private/studio-admin.key')))
DATA.mkdir(parents=True, exist_ok=True)
app = Application(__name__, static_folder=None)
app.config['MAX_CONTENT_LENGTH'] = 200 * 1024 * 1024
LOCK = threading.RLock()


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def connection():
    db = sqlite3.connect(DB, timeout=30)
    db.execute('PRAGMA journal_mode=WAL')
    db.execute('CREATE TABLE IF NOT EXISTS workspaces (identity TEXT PRIMARY KEY, state TEXT NOT NULL)')
    db.execute('CREATE TABLE IF NOT EXISTS audit (seq INTEGER PRIMARY KEY AUTOINCREMENT,identity TEXT,at TEXT,action TEXT,payload TEXT,previous_hash TEXT,sha256 TEXT)')
    db.execute('CREATE TABLE IF NOT EXISTS client_invitations (token_hash TEXT PRIMARY KEY,identity TEXT NOT NULL,kind TEXT NOT NULL,target_id TEXT NOT NULL,client_id TEXT NOT NULL,created_at TEXT NOT NULL)')
    return db


def identity():
    value = request.cookies.get('user_id', 'studio-demo')
    if not re.fullmatch('[A-Za-z0-9_-]{1,64}', value):
        abort(400, 'Invalid workspace identity')
    return value


def read_state(db=None):
    with LOCK:
        db = db or connection()
        row = db.execute('SELECT state FROM workspaces WHERE identity=?', (identity(),)).fetchone()
        if not row:
            seed = DATA / 'seed.json'
            state = json.loads(seed.read_text()) if seed.is_file() else {
                'workspace': {'name': 'Photography Studio'}, 'projects': [],
                'clients': [], 'galleries': [], 'assets': [], 'albums': [],
                'invoices': [], 'events': [], 'messages': []}
            db.execute('INSERT INTO workspaces VALUES (?,?)', (identity(), json.dumps(state)))
            db.commit()
        else:
            state = json.loads(row[0])
        return state


def entity(state, collection, item_id):
    for item in state.get(collection, []):
        if item['id'] == item_id:
            return item
    abort(404, f'{collection} object not found')


def balance(state, project_id):
    invoices = [i for i in state['invoices'] if i['project_id'] == project_id and i.get('scope') == 'photography']
    return round(sum(i['total'] - i['paid'] for i in invoices), 2)


def record(db, state, action, payload, workspace_identity=None):
    who = workspace_identity or identity()
    previous = db.execute('SELECT sha256 FROM audit WHERE identity=? ORDER BY seq DESC LIMIT 1', (who,)).fetchone()
    previous = previous[0] if previous else '0' * 64
    timestamp = now()
    if not action.startswith('studio.owner_notification.'):
        stored = db.execute('SELECT state FROM workspaces WHERE identity=?', (who,)).fetchone()
        if stored is not None:
            before = json.loads(stored[0])
            base = studio_mail_links.origin(request.host_url if has_request_context() else None,
                app.config.get('PUBLIC_CLIENT_ORIGIN') or os.environ.get('STUDIO_PUBLIC_ORIGIN'),
                app.config.get('TRUSTED_CLIENT_ORIGINS', ()))
            queued = studio_owner_notifications.enqueue_new(state,
                studio_notifications.activity_events(before), studio_notifications.activity_events(state),
                origin=base, identity=who, at=timestamp)
            if queued['queued'] and has_request_context():
                pending = getattr(g, 'owner_notification_workspaces', set())
                pending.add(who)
                g.owner_notification_workspaces = pending
    serialized = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    digest = hashlib.sha256((previous + timestamp + action + serialized).encode()).hexdigest()
    db.execute('INSERT INTO audit(identity,at,action,payload,previous_hash,sha256) VALUES (?,?,?,?,?,?)',
               (who, timestamp, action, serialized, previous, digest))
    db.execute('UPDATE workspaces SET state=? WHERE identity=?', (json.dumps(state), who))
    db.commit()


def allowed_patch(obj, changes, fields):
    if not isinstance(changes, dict) or set(changes) - set(fields):
        abort(400, 'Unsupported fields')
    obj.update(changes)



# Creation commands are domain-specific; no caller may supply IDs, balances or approvals.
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


def creation_date(value, label, required=False):
    value = creation_text(value, label, required, 10)
    if not value: return ''
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}',value): abort(400,label+' must use YYYY-MM-DD')
    try: dt.date.fromisoformat(value)
    except ValueError: abort(400, label + ' must be a calendar date')
    return value


def creation_number(value, label, minimum=0, maximum=10000000, integer=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        abort(400, label + ' must be a finite number')
    if value < minimum or value > maximum or integer and int(value) != value:
        abort(400, label + ' is outside the permitted range')
    return int(value) if integer else value


def clients_for_workspace(state):
    # Legacy project contacts remain unchanged; this is a read model, not a seed rewrite.
    rows = copy.deepcopy(state.get('clients', []))
    emails = {c.get('email', '').casefold() for c in rows if c.get('email')}
    for project in state.get('projects', []):
        email = project.get('client_email', '').strip()
        if email and email.casefold() in emails: continue
        cid = project.get('client_id') or 'CL-legacy-' + hashlib.sha256((email.casefold() or project['id']).encode()).hexdigest()[:12]
        if any(c['id'] == cid for c in rows): continue
        rows.append({'id':cid, 'name':project.get('client_name') or project['name'], 'email':email,
                     'phone':project.get('client_phone',''), 'address':project.get('address','')})
        if email: emails.add(email.casefold())
    for client in rows:
        client['project_ids'] = [p['id'] for p in state.get('projects', []) if p.get('client_id') == client['id'] or client.get('email') and p.get('client_email','').casefold() == client['email'].casefold()]
    return rows


def new_client(state, fields):
    creation_keys(fields, ['name','email','phone','address'])
    name = creation_text(fields.get('name'), 'Client name', True, 160)
    email = creation_text(fields.get('email'), 'Email', True, 254)
    if not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', email): abort(400, 'A valid client email is required')
    if any(c.get('email','').casefold() == email.casefold() for c in clients_for_workspace(state)):
        abort(409, 'A client with this email already exists. Select the existing client.')
    item = {'id':'CL-'+uuid.uuid4().hex[:12], 'name':name, 'email':email,
            'phone':creation_text(fields.get('phone'), 'Phone', False, 60),
            'address':creation_text(fields.get('address'), 'Address', False, 1000, True), 'created_at':now()}
    state.setdefault('clients', []).append(item)
    return item


def invoice_fields(payload):
    currency = creation_text(payload.get('currency','GBP'), 'Currency', True, 3).upper()
    if currency not in ['GBP','USD','EUR','AUD','NZD','CAD']: abort(400, 'Unsupported currency')
    scope = payload.get('scope','photography')
    if scope not in ['photography','album','prints','add_on']: abort(400, 'Unsupported invoice scope')
    incoming = payload.get('items')
    if not isinstance(incoming,list) or not 1 <= len(incoming) <= 50: abort(400, 'Add 1–50 invoice items')
    items=[];total=Decimal('0')
    for line in incoming:
        creation_keys(line, ['description','quantity','unit_price','details'])
        description=creation_text(line.get('description'), 'Item description', True, 500)
        quantity=creation_number(line.get('quantity',1), 'Quantity', 1, 10000, True)
        price=creation_number(line.get('unit_price'), 'Unit price', 0, 1000000)
        price=Decimal(str(price)).quantize(Decimal('.01'))
        amount=(price*quantity).quantize(Decimal('.01'));total+=amount
        items.append({'description':description,'quantity':quantity,'unit_price':float(price),'amount':float(amount),'total':float(amount),'details':creation_text(line.get('details'), 'Item details',False,1000,True)})
    if not 0 < total <= Decimal('10000000'): abort(400, 'Invoice total must be positive and at most 10,000,000')
    return {'currency':currency,'scope':scope,'items':items,'total':float(total),
            'due_date':creation_date(payload.get('due_date'), 'Due date',True),
            'notes':creation_text(payload.get('notes'), 'Notes',False,4000,True),
            'terms':creation_text(payload.get('terms'), 'Payment terms',False,4000,True)}


def create_business_object(state, kind, payload):
    if kind == 'client.create':
        creation_keys(payload,['name','email','phone','address'])
        return {'client':new_client(state,{k:v for k,v in payload.items() if k!='type'})}
    if kind == 'project.create':
        creation_keys(payload,['name','client_id','client','date','stage','package','notes','venue_ids'])
        title=creation_text(payload.get('name'), 'Project name',True,200)
        date=creation_date(payload.get('date'), 'Event date')
        stage=payload.get('stage','Enquiry')
        if stage not in ['Enquiry','Booked','Planning','Photographed','Editing','Proofing','Album revision','Production','Delivered']: abort(400,'Unknown workflow stage')
        venues=payload.get('venue_ids',[])
        if not isinstance(venues,list) or any(not isinstance(v,str) for v in venues) or len(venues)>10 or len(set(venues))!=len(venues): abort(400,'Choose up to ten distinct venues')
        for vid in venues: entity(state,'venues',vid)
        package=creation_text(payload.get('package'),'Collection',False,300)
        notes=creation_text(payload.get('notes'),'Notes',False,10000,True)
        if bool(payload.get('client_id')) == bool(payload.get('client')): abort(400,'Choose one existing client or one new client')
        if payload.get('client_id'):
            contact=next((c for c in clients_for_workspace(state) if c['id']==payload['client_id']),None)
            if not contact: abort(404,'Client not found in this workspace')
            contact={k:v for k,v in contact.items() if k!='project_ids'}
            if not any(c['id']==contact['id'] for c in state.get('clients',[])): state.setdefault('clients',[]).append(copy.deepcopy(contact))
        else: contact=new_client(state,payload['client'])
        project={'id':'P-'+uuid.uuid4().hex[:12],'name':title,'client_id':contact['id'],'client_name':contact['name'],
                 'client_email':contact['email'],'client_phone':contact.get('phone',''),'address':contact.get('address',''),
                 'date':date,'stage':stage,'status':'active','package':package,'notes':notes,'venue_ids':venues,
                 'questionnaire':{'title':'Project questionnaire','status':'draft','fields':{}},
                 'contract':{'title':'Photography agreement','status':'draft','terms':''},'created_at':now()}
        state.setdefault('projects',[]).append(project)
        return {'project':project}
    if kind == 'invoice.create':
        creation_keys(payload,['project_id','number','currency','scope','items','due_date','notes','terms'])
        project=entity(state,'projects',payload.get('project_id'))
        fields=invoice_fields(payload)
        number=creation_text(payload.get('number'),'Invoice number',False,50)
        if not number:
            prefix='INV-'+dt.datetime.now().strftime('%Y%m')+'-';index=1
            while any(i.get('number')==prefix+str(index).zfill(4) for i in state.get('invoices',[])): index+=1
            number=prefix+str(index).zfill(4)
        if any(i.get('number','').casefold()==number.casefold() for i in state.get('invoices',[])): abort(409,'Invoice number is already in use')
        invoice={'id':'I-'+uuid.uuid4().hex[:12],'project_id':project['id'],'number':number,**fields,'paid':0,'payments':[],
                 'status':'draft','issued_at':now(),'created_at':now(),'billing_address':project.get('address','')}
        state.setdefault('invoices',[]).append(invoice)
        return {'invoice':invoice}
    if kind == 'gallery.create':
        creation_keys(payload,['project_id','title','description','privacy','password','watermark','set_name','preset_id','date','event_date','download_enabled','show_on_homepage'])
        project=entity(state,'projects',payload['project_id']) if payload.get('project_id') else None
        preset={}
        if payload.get('preset_id'):
            preset=next((p['settings'] for p in gallery_business.gallery_settings(state)['presets'] if p['id']==payload['preset_id']),None)
            if preset is None: abort(404,'Collection preset not found')
        fields={**preset,**{k:v for k,v in payload.items() if k!='type'}}
        privacy=fields.get('privacy','private')
        if privacy not in ['private','password','public']: abort(400,'Unknown gallery access setting')
        password=creation_text(fields.get('password'),'Gallery password',False,100)
        if privacy=='password' and not password: abort(400,'Set a password for this collection')
        for key in ['watermark','download_enabled','show_on_homepage']:
            if key in fields and not isinstance(fields[key],bool): abort(400,key+' must be true or false')
        gallery={'id':'G-'+uuid.uuid4().hex[:12],'project_id':project['id'] if project else None,
                 'title':creation_text(fields.get('title'),'Collection title',True,200),
                 'description':creation_text(fields.get('description'),'Introduction',False,4000,True),'privacy':privacy,'password':password,
                 'watermark':fields.get('watermark',True),'download_enabled':fields.get('download_enabled',False),
                 'show_on_homepage':fields.get('show_on_homepage',True),'status':'draft','published_at':None,
                 'date':creation_date(fields.get('date',fields.get('event_date')),'Event date'),
                 'sets':[{'id':'S-'+uuid.uuid4().hex[:12],'name':creation_text(fields.get('set_name','Highlights'),'Photo set',True,100)}],'created_at':now()}
        gallery.update(gallery_business.validate_preset_settings({k:v for k,v in fields.items() if k in gallery_business.PRESET_FIELDS}))
        state.setdefault('galleries',[]).append(gallery)
        return {'gallery':gallery}
    abort(400,'Unknown creation command')


PUBLIC_MEDIA_DIRECTORIES = ('source', 'previews', 'uploads', 'delivery', 'watermarks')


def confined_file(root, filename, error_code=404, require_file=True):
    # Check both lexical traversal and the resolved target (including symlinks).
    if not filename or filename.startswith('/') or '..' in filename.split('/'):
        abort(error_code, 'Invalid file path')
    target = (root / filename).resolve()
    if not target.is_relative_to(root.resolve()) or (require_file and not target.is_file()):
        abort(error_code, 'Invalid file path')
    return target


def public_media_file(filename, error_code=404, require_file=True):
    directory, separator, relative = filename.partition('/')
    if not separator or directory not in PUBLIC_MEDIA_DIRECTORIES:
        abort(error_code, 'Invalid asset path')
    return confined_file(MEDIA / directory, relative, error_code, require_file)


def media_path(asset):
    value = asset.get('path', '').removeprefix('/media/')
    return public_media_file(value, 400, require_file=False)


@app.errorhandler(400)
@app.errorhandler(gallery_business.PlanRequired)
@app.errorhandler(413)
@app.errorhandler(503)
@app.errorhandler(403)
@app.errorhandler(404)
@app.errorhandler(409)
@app.errorhandler(410)
@app.errorhandler(502)
def error_response(error):
    return jsonify(error=str(error.description)), error.code


def native_owner_account(who):
    """Resolve the logged-in account, never the client-facing Contact Email."""
    query=urllib.request.Request((studio_mailhub.require_origin()+'/api/mail/state'),
        headers={'Cookie':'user_id='+who},method='GET')
    with urllib.request.urlopen(query,timeout=10) as response:
        snapshot=json.load(response)
    native=studio_native_reply.snapshot_mail(snapshot,who)
    addresses=studio_native_reply.addresses(native.get('user',{}).get('email'))
    if len(addresses)!=1:raise ValueError('The owner MailHub account is unavailable')
    return addresses[0]


def dispatch_owner_notifications(who):
    """Claim durably, release the workspace lock, then confirm native delivery.

    No mailbox history is scanned for events. A claimed notification is never
    automatically retried after a timeout, malformed acknowledgement or crash.
    """
    try:owner=native_owner_account(who)
    except Exception:return 'pending_recipient'
    outcomes=[]
    for _ in range(20):
        with LOCK,connection() as db:
            db.execute('BEGIN IMMEDIATE')
            stored=db.execute('SELECT state FROM workspaces WHERE identity=?',(who,)).fetchone()
            if stored is None:break
            state=json.loads(stored[0])
            claim=studio_owner_notifications.claim(state,owner_email=owner,identity=who,at=now())
            if claim is None:break
            record(db,state,'studio.owner_notification.claim',{'event_id':claim['event_id']},who)
        message={**claim['message'],'id':claim['idempotency_key'],
            'from':{'name':'Studio Manager','email':'notifications@studio-manager.example.test'}}
        receipt,error=None,None
        try:receipt=deliver_notification(message,who)
        except urllib.error.HTTPError as failure:
            # A rejection is known only for these explicit non-commit responses.
            error={'status':'failed' if failure.code in {400,401,403,404,409,422} else 'uncertain'}
        except Exception:error={'status':'uncertain'}
        with LOCK,connection() as db:
            db.execute('BEGIN IMMEDIATE')
            stored=db.execute('SELECT state FROM workspaces WHERE identity=?',(who,)).fetchone()
            if stored is None:break
            latest=json.loads(stored[0])
            result=studio_owner_notifications.complete(latest,claim['event_id'],claim['claim_token'],receipt,error,at=now())
            record(db,latest,'studio.owner_notification.complete',{'event_id':claim['event_id'],'status':result['status']},who)
            outcomes.append(result['status'])
    return 'uncertain' if 'uncertain' in outcomes else 'failed' if 'failed' in outcomes else 'sent' if outcomes else 'none'


@app.after_request
def deliver_new_owner_notifications(response):
    # Unit fixtures disable transport explicitly; integration tests mock both
    # the authoritative account read and native Inbox acknowledgement.
    if not app.config.get('OWNER_NOTIFICATION_AUTODELIVERY',False) or not studio_mailhub.configured_origin():return response
    for who in sorted(getattr(g,'owner_notification_workspaces',set())):
        try:status=dispatch_owner_notifications(who)
        except Exception:
            app.logger.exception('Owner notification acknowledgement is uncertain')
            status='uncertain'
        response.headers['X-Studio-Notification-Delivery']=status
    return response


@app.after_request
def pin_workspace_link(response):
    value = request.args.get('cookie')
    if not request.path.startswith('/media/') and value and re.fullmatch('[A-Za-z0-9_-]{1,64}', value):
        response.set_cookie('user_id', value, max_age=2592000, samesite='Lax')
    return response


@app.after_request
def compress_json_response(response):
    if (response.mimetype in {'application/json','application/javascript','text/javascript','text/css'} and 'gzip' in request.headers.get('Accept-Encoding','')
            and response.status_code==200 and not response.headers.get('Content-Encoding')):
        import gzip
        response.direct_passthrough=False
        body=response.get_data()
        if len(body)>1024:
            compressed=gzip.compress(body,compresslevel=5)
            if len(compressed)<len(body):
                response.set_data(compressed)
                response.headers['Content-Encoding']='gzip'
                response.vary.add('Accept-Encoding')
    return response


@app.get('/health')
def health():
    return jsonify(status='ok', service='studio')


@app.get('/_osworld/healthz')
def osworld_healthz():
    return jsonify(ok=True, status='ok', service='studio')


def require_administrator():
    if not ADMIN_FILE.exists() or not secrets.compare_digest(request.headers.get('X-Admin-Token', ''), ADMIN_FILE.read_text().strip()):
        abort(403, 'Administrative endpoint')


@app.route('/api/state', methods=['GET','PUT','DELETE'])
def admin_state():
    require_administrator()
    with LOCK, connection() as db:
        if request.method == 'GET':
            return jsonify(state=read_state(db), audit=[dict(zip(['seq','at','action','payload','previous_hash','sha256'],r)) for r in db.execute('SELECT seq,at,action,payload,previous_hash,sha256 FROM audit WHERE identity=? ORDER BY seq',(identity(),))])
        if request.method == 'DELETE':
            db.execute('DELETE FROM workspaces WHERE identity=?',(identity(),))
            db.execute('DELETE FROM audit WHERE identity=?',(identity(),))
            db.commit()
            return jsonify(ok=True)
        state = request.get_json()['state']
        db.execute('INSERT OR REPLACE INTO workspaces VALUES (?,?)',(identity(),json.dumps(state)))
        db.commit()
        return jsonify(ok=True)


@app.post('/api/admin/portrait-revision-requests')
def portrait_revision_request():
    require_administrator()
    if 'user_id' not in request.cookies:
        abort(400, 'An explicit workspace is required')
    who = identity()
    with LOCK, connection() as db:
        db.execute('BEGIN IMMEDIATE')
        if not db.execute('SELECT 1 FROM workspaces WHERE identity=?', (who,)).fetchone():
            abort(404, 'Workspace not found')
        state = read_state(db)
        try:
            created = studio_revisions.request_revision(state, request.get_json(silent=True))
        except studio_revisions.RevisionError as error:
            abort(error.status, str(error))
        if created:
            payload = request.get_json()
            record(db, state, 'portrait.revision.requested', {
                key: payload[key] for key in ('event_id', 'project_id', 'revision_id',
                                              'request_message_id', 'thread_id')
            })
    return jsonify(ok=True, created=created), 201 if created else 200


@app.get('/api/studio/workspace')
def workspace():
    state=synchronize_native_threads(read_state())
    output=copy.deepcopy(state)
    output['workspace_identity']=identity()
    output.update(studio_business.workspace_view(state))
    output.pop(studio_owner_notifications.KEY,None)
    output['studio_email_notification_deliveries']=studio_owner_notifications.delivery_status(state)
    if any(row.get('status') in {'pending_recipient','pending'} for row in state.get(studio_owner_notifications.KEY,[])):
        pending=getattr(g,'owner_notification_workspaces',set());pending.add(identity());g.owner_notification_workspaces=pending
    for asset in output.get('assets',[]):
        if asset.get('gallery_id') and not asset.get('deleted'):
            path=media_path(asset)
            asset['size_bytes']=path.stat().st_size if path.is_file() else 0
            asset['file_size']=asset['size_bytes']
            asset['bytes']=asset['size_bytes']
    output['gallery_settings']=gallery_business.gallery_settings(state)
    output['marketing']=gallery_marketing.get_marketing(state)
    for kind in output.get('session_types',[]): kind['booking_url']='/book/'+kind['id']+'?studio='+identity()
    return jsonify(output)


def gallery_visitor(gallery):
    token=request.cookies.get('gallery_visitor_'+gallery['id'],'')
    try:
        encoded,signature=token.rsplit('.',1)
        expected=hmac.new(ADMIN_FILE.read_bytes(),('visitor:'+encoded).encode(),hashlib.sha256).hexdigest()
        if not secrets.compare_digest(expected,signature): return {}
        value=json.loads(base64.urlsafe_b64decode(encoded+'='*(-len(encoded)%4)))
        if value.get('workspace')!=identity() or value.get('gallery')!=gallery['id'] or value.get('expires',0)<dt.datetime.now(dt.timezone.utc).timestamp(): return {}
        value['exclusive']=bool(value.get('exclusive') and gallery.get('client_exclusive_enabled') and value.get('client_epoch')==hashlib.sha256(str(gallery.get('client_password','')).encode()).hexdigest())
        return value
    except (ValueError,TypeError,KeyError): return {}


def visitor_options(gallery):
    session=gallery_visitor(gallery)
    return {'visitor_id':session.get('id'),'client_exclusive':session.get('exclusive',False)}


def set_gallery_session(response,gallery,session):
    payload={**session,'workspace':identity(),'gallery':gallery['id'],'expires':int(dt.datetime.now(dt.timezone.utc).timestamp())+30*86400}
    encoded=base64.urlsafe_b64encode(json.dumps(payload,separators=(',',':')).encode()).decode().rstrip('=')
    signature=hmac.new(ADMIN_FILE.read_bytes(),('visitor:'+encoded).encode(),hashlib.sha256).hexdigest()
    response.set_cookie('gallery_visitor_'+gallery['id'],encoded+'.'+signature,httponly=True,samesite='Lax',path='/api',max_age=30*86400)
    signed=hmac.new(ADMIN_FILE.read_bytes(),(identity()+':'+gallery['id']+':'+str(gallery.get('password'))).encode(),hashlib.sha256).hexdigest()
    response.set_cookie('gallery_'+gallery['id'],signed,httponly=True,samesite='Lax',path='/api')
    return response


def client_gallery(state, gallery_id):
    gallery=entity(state,'galleries',gallery_id)
    if gallery['status']!='published': abort(404,'Gallery is not published')
    password=gallery.get('password');supplied=request.headers.get('X-Gallery-Password','')
    signed=hmac.new(ADMIN_FILE.read_bytes(),(identity()+':'+gallery_id+':'+str(password)).encode(),hashlib.sha256).hexdigest()
    cookie_ok=secrets.compare_digest(request.cookies.get('gallery_'+gallery_id,''),signed)
    if password and not cookie_ok and not visitor_options(gallery)['client_exclusive'] and not secrets.compare_digest(password,supplied):
        response=jsonify(error='Gallery password required',client_exclusive_enabled=bool(gallery.get('client_exclusive_enabled')));response.status_code=403;abort(response)
    return gallery


# Local print-store product, cart, and simulated order routes. Never calls a payment gateway.
@app.get('/api/store')
def store_owner_view():
    return jsonify(gallery_store.owner_view(read_state()))


def prepare_transaction_notification(row, action):
    """Persist one notification with its already-validated domain mutation."""
    receipt = {'id': uuid.uuid4().hex, 'action': action, 'status': 'sending', 'at': now()}
    row.setdefault('mail_receipts', []).append(receipt)
    row.update(notification_status='sending', notification_sent=None)
    return receipt['id']


def deliver_transaction_notification(message, who):
    """Run only after the booking/order transaction and shared lock are released."""
    try:
        delivered = native_mail(message, workspace_identity=who)
        actual = delivered.get('sent_message') if isinstance(delivered, dict) else None
        if not isinstance(actual, dict) or not all(isinstance(actual.get(key), str) and actual[key] for key in ('id', 'threadId')):
            return {'status': 'unknown', 'mail_committed': None}
        return {'status': 'sent', 'mail_committed': True,
                'message_id': actual['id'], 'thread_id': actual['threadId']}
    except Exception as error:
        cause = error
        while cause.__cause__ is not None:
            cause = cause.__cause__
        rejected = (getattr(error, 'details', {}).get('mail_committed', True) is False or
                    isinstance(cause, urllib.error.HTTPError) and cause.code in {400, 401, 403, 404, 409, 422})
        return {'status': 'failed' if rejected else 'unknown', 'mail_committed': False if rejected else None}


def complete_transaction_notification(row, receipt_id, outcome):
    """Change only this receipt on the newest row; never restore detached data."""
    receipts = row.get('mail_receipts', [])
    receipt = next((item for item in receipts if item.get('id') == receipt_id), None)
    if receipt is None or receipt.get('status') != 'sending':
        raise studio_delivery.ConcurrentDeliveryEdit('The notification receipt changed during delivery')
    receipt.update(status=outcome['status'], completed_at=now())
    for key in ('message_id', 'thread_id'):
        if key in outcome:
            receipt[key] = outcome[key]
    # Two explicit order transitions may send concurrently. An older completion
    # must not replace the newer notification's visible status.
    if receipts[-1].get('id') == receipt_id:
        row.update(notification_status=outcome['status'], notification_sent=outcome['mail_committed'])


def transaction_notification_result(outcome):
    return {'notification_status': outcome['status'], 'notification_sent': outcome['mail_committed'],
            'mail_committed': outcome['mail_committed']}


@app.post('/api/store/actions')
def store_owner_action():
    payload = request.get_json(silent=True) or {}
    if not isinstance(payload, dict): abort(400, 'Store action must be an object')
    kind = payload.get('type'); who = identity(); receipt_id = None
    with LOCK, connection() as db:
        db.execute('BEGIN IMMEDIATE'); state = read_state(db)
        try: gallery_store.owner_action(state, kind, payload)
        except gallery_store.StoreError as error: return jsonify(error=error.message), error.status
        if kind in {'order.status', 'order.cancel', 'order.refund'}:
            order = next(row for row in state['gallery_store']['orders'] if row['id'] == payload['order_id'])
            receipt_id = prepare_transaction_notification(order, kind)
            message = {'to': order['customer']['email'], 'subject': order['id'] + ' · ' + order['status'],
                       'body': 'Local simulated store order status: ' + order['status'] + '. No real payment or laboratory submission.'}
        record(db, state, 'store.' + str(kind), payload)
        if receipt_id is None:
            return jsonify(ok=True, store=gallery_store.owner_view(state))
    outcome = deliver_transaction_notification(message, who)
    with LOCK, connection() as db:
        db.execute('BEGIN IMMEDIATE'); latest = read_state(db)
        order = next((row for row in latest.get('gallery_store', {}).get('orders', []) if row['id'] == payload['order_id']), None)
        try:
            if order is None: raise studio_delivery.ConcurrentDeliveryEdit('The saved order is no longer available')
            complete_transaction_notification(order, receipt_id, outcome)
        except studio_delivery.ConcurrentDeliveryEdit as error:
            return jsonify(error='The order was saved. ' + str(error) + '. Inspect MailHub before repeating this action.',
                           **transaction_notification_result(outcome)), 409
        record(db, latest, 'store.notification.complete', {'order_id': order['id'], 'receipt_id': receipt_id, 'status': outcome['status']})
        return jsonify(ok=True, store=gallery_store.owner_view(latest), **transaction_notification_result(outcome))


def store_customer_context(state,gallery_id):
    gallery=client_gallery(state,gallery_id);options=visitor_options(gallery)
    if gallery.get('email_registration') and not gallery_clients.visitor(state,gallery_id,options['visitor_id']):
        abort(403,'Email registration is required to view this store')
    photos=gallery_clients.visible_assets(state,gallery_id,**options)
    session=gallery_visitor(gallery)
    if not session.get('id'):
        session={'id':secrets.token_hex(16),'exclusive':False,'client_epoch':hashlib.sha256(str(gallery.get('client_password','')).encode()).hexdigest()}
    return gallery,session,photos


@app.get('/api/client/galleries/<gallery_id>/store')
def store_client_view(gallery_id):
    with LOCK,connection() as db:
        db.execute('BEGIN IMMEDIATE');state=read_state(db);gallery,session,photos=store_customer_context(state,gallery_id)
        try: result=gallery_store.public_view(state,gallery_id,session['id'],{a['id'] for a in photos})
        except gallery_store.StoreError as error:return jsonify(error=error.message),error.status
        record(db,state,'store.cart.view',{'gallery_id':gallery_id,'visitor_id':session['id']})
        return set_gallery_session(jsonify(result),gallery,session)


@app.post('/api/client/galleries/<gallery_id>/store/actions')
def store_client_action(gallery_id):
    payload = request.get_json(silent=True) or {}
    if not isinstance(payload, dict): abort(400, 'Store action must be an object')
    who = identity(); receipt_id = None
    with LOCK, connection() as db:
        db.execute('BEGIN IMMEDIATE'); state = read_state(db); gallery, session, photos = store_customer_context(state, gallery_id)
        checkout_opt_in = payload.get('marketing_opt_in', False)
        if 'marketing_opt_in' in payload and payload.get('type') != 'checkout': abort(400, 'Marketing consent is only accepted during checkout')
        business_payload = {key: value for key, value in payload.items() if key != 'marketing_opt_in'}
        if not isinstance(checkout_opt_in, bool): abort(400, 'Marketing consent must be true or false')
        try:
            result = gallery_store.client_action(state, gallery_id, session['id'], payload.get('type'), business_payload,
                photos, balance_due=balance(state, gallery.get('project_id')) if gallery.get('project_id') else 0)
        except gallery_store.StoreError as error: return jsonify(error=error.message), error.status
        if payload.get('type') == 'checkout':
            order_id = result['order']['id']
            saved = next(order for order in state['gallery_store']['orders'] if order['id'] == order_id)
            try: gallery_marketing.subscribe(state, gallery_id, saved['customer']['email'], 'store_checkout', checkout_opt_in)
            except gallery_marketing.MarketingError as error: return jsonify(error=str(error)), error.status_code
            state['gallery_store'].setdefault('order_files', {})[order_id] = [
                {key: photo.get(key) for key in ['id', 'path', 'sha256', 'filename', 'watermark_snapshot']}
                for photo in photos if any(item['asset_id'] == photo['id'] for item in saved['items'])]
            receipt_id = prepare_transaction_notification(saved, 'checkout')
            message = {'to': saved['customer']['email'], 'subject': 'Order received · ' + order_id,
                       'body': 'Your local simulated print-store order ' + order_id + ' was received. No payment has been charged and no order has been sent to a laboratory.'}
        record(db, state, 'store.client.' + str(payload.get('type')),
               {'gallery_id': gallery_id, 'visitor_id': session['id'], 'action': payload.get('type')})
        if receipt_id is None:
            return set_gallery_session(jsonify(result), gallery, session)
    outcome = deliver_transaction_notification(message, who)
    with LOCK, connection() as db:
        db.execute('BEGIN IMMEDIATE'); latest = read_state(db)
        saved = next((order for order in latest.get('gallery_store', {}).get('orders', []) if order['id'] == order_id), None)
        try:
            if saved is None: raise studio_delivery.ConcurrentDeliveryEdit('The saved order is no longer available')
            complete_transaction_notification(saved, receipt_id, outcome)
        except studio_delivery.ConcurrentDeliveryEdit as error:
            return jsonify(error='The order was saved. ' + str(error) + '. Inspect MailHub before repeating this checkout.',
                           **transaction_notification_result(outcome)), 409
        record(db, latest, 'store.notification.complete', {'order_id': order_id, 'receipt_id': receipt_id, 'status': outcome['status']})
        # Customer DTOs include safe preview URLs. Preserve any cart writes made
        # during delivery; rebuilding public_view would mutate a live cart.
        result['orders'] = gallery_store.customer_orders(latest, gallery_id, session['id'])
        result['order'] = next(order for order in result['orders'] if order['id'] == order_id)
        result.update(transaction_notification_result(outcome))
        return set_gallery_session(jsonify(result), gallery, session)


def frozen_store_file(state,order_id,asset_id):
    item=next((x for x in state.get('gallery_store',{}).get('order_files',{}).get(order_id,[]) if x['id']==asset_id),None)
    if not item:abort(404,'Ordered file not found')
    path=media_path(item)
    if not path.is_file():abort(404,'Ordered file is unavailable')
    if item.get('sha256') and hashlib.sha256(path.read_bytes()).hexdigest()!=item['sha256']:abort(409,'Ordered file bytes changed')
    return path


@app.get('/api/store/orders/<order_id>/photos/<asset_id>/preview')
def store_owner_photo(order_id,asset_id):
    state=read_state()
    if not any(o['id']==order_id for o in state.get('gallery_store',{}).get('orders',[])):abort(404,'Order not found')
    return send_file(frozen_store_file(state,order_id,asset_id))


@app.get('/api/client/galleries/<gallery_id>/store/orders/<order_id>/photos/<asset_id>/preview')
def store_client_photo(gallery_id,order_id,asset_id):
    state=read_state();gallery,session,photos=store_customer_context(state,gallery_id)
    order=next((o for o in state.get('gallery_store',{}).get('orders',[]) if o['id']==order_id and o['gallery_id']==gallery_id and o['visitor_id']==session['id']),None)
    if not order or asset_id not in {p['id'] for p in photos}:abort(404,'Ordered photo is not available')
    # Browser previews retain the same watermark policy as gallery previews.
    frozen=frozen_store_file(state,order_id,asset_id)
    with Image.open(frozen) as im:
        im=ImageOps.exif_transpose(im).convert('RGB');im.thumbnail((1200,1200))
        if gallery.get('watermark'):
            snapshot=next(x for x in state['gallery_store']['order_files'][order_id] if x['id']==asset_id)
            im=watermarks.apply(im,watermarks.for_asset(state,gallery,snapshot))
        output=io.BytesIO();im.save(output,'JPEG',quality=88);output.seek(0)
    return send_file(output,mimetype='image/jpeg')


@app.get('/api/client/galleries/<gallery_id>/store/orders/<order_id>/download')
def store_order_download(gallery_id,order_id):
    import zipfile
    with connection() as db:
        state=read_state(db);gallery,session,photos=store_customer_context(state,gallery_id)
    value=gallery_store.store(state)
    order=next((o for o in value['orders'] if o['id']==order_id and o['gallery_id']==gallery_id and o['visitor_id']==session['id']),None)
    if not order:abort(404,'Order not found')
    if order['status'] in ['cancelled','refunded']:abort(403,'This order is closed')
    if gallery.get('project_id') and balance(state,gallery['project_id'])>0:abort(403,'Original files remain unavailable until the photography invoice is paid')
    files=[f for f in value.get('order_files',{}).get(order_id,[]) if any(i['asset_id']==f['id'] and i['kind']=='digital' for i in order['items'])]
    if not files:abort(404,'This order has no digital files')
    visible={a['id'] for a in photos};output=io.BytesIO()
    with zipfile.ZipFile(output,'w',zipfile.ZIP_DEFLATED) as archive:
        used=set()
        for item in files:
            if item['id'] not in visible:abort(403,'A purchased photo is no longer visible')
            path=media_path(item)
            if not path.is_file():abort(404,'Purchased file is unavailable')
            raw=path.read_bytes()
            if item.get('sha256') and hashlib.sha256(raw).hexdigest()!=item['sha256']:abort(409,'Purchased file bytes changed')
            name=Path(item.get('filename') or path.name).name
            if name in used:name=item['id']+'-'+name
            used.add(name);archive.writestr(name,raw)
    output.seek(0)
    return send_file(output,mimetype='application/zip',as_attachment=True,download_name=order_id+'.zip')


@app.get('/api/client/galleries/<gallery_id>')
def client_gallery_api(gallery_id):
    state=read_state();gallery=client_gallery(state,gallery_id)
    try: output=gallery_clients.safe_gallery(state,gallery_id,**visitor_options(gallery))
    except gallery_clients.ClientGalleryError as error: return jsonify(error=error.message,**error.details),error.status_code
    brand=gallery_business.gallery_settings(state)
    output['studio_name']=brand.get('studio_name') or output['studio_name']
    for key in ['logo_url','favicon_url','profile_image_url','remove_branding']:output[key]=brand.get(key)
    output['marketing']=gallery_marketing.public_settings(state)
    popup=output['marketing']['popup'];local_image=popup.get('image_url','')
    if local_image.startswith('/media/'):
        visible=gallery_clients.visible_assets(state,gallery_id,**visitor_options(gallery))
        popup['image_url']=('/api/client/galleries/'+gallery_id+'/marketing/image') if any(local_image[len('/media/'):] in registered_media_names(asset) for asset in visible) else ''
    output['marketing_opt_in_enabled']=any(output['marketing']['opt_in_locations'].values())
    visitor=gallery_clients.visitor(state,gallery_id,visitor_options(gallery)['visitor_id'])
    if isinstance(output.get('visitor'),dict):output['visitor']['marketing_opt_in']=bool(visitor and visitor.get('marketing_opt_in'))
    output['store_enabled']=bool(gallery.get('store_enabled') and gallery_store.store(state)['settings'].get('enabled',True))
    response=jsonify(output)
    signed=hmac.new(ADMIN_FILE.read_bytes(),(identity()+':'+gallery_id+':'+str(gallery.get('password'))).encode(),hashlib.sha256).hexdigest()
    response.set_cookie('gallery_'+gallery_id,signed,httponly=True,samesite='Lax',path='/api')
    return response


@app.get('/api/client/galleries/<gallery_id>/marketing/image')
def client_gallery_marketing_image(gallery_id):
    state=read_state();gallery=client_gallery(state,gallery_id)
    image_url=gallery_marketing.public_settings(state)['popup'].get('image_url','')
    if not image_url.startswith('/media/'):abort(404,'Image is unavailable')
    visible=gallery_clients.visible_assets(state,gallery_id,**visitor_options(gallery))
    asset=next((item for item in visible if image_url[len('/media/'):] in registered_media_names(item)),None)
    if not asset:abort(404,'Image is unavailable')
    return private_image_preview(state,gallery,asset)


@app.post('/api/client/galleries/<gallery_id>/marketing')
def client_gallery_marketing(gallery_id):
    payload=request.get_json(silent=True) or {}
    if not isinstance(payload,dict) or set(payload)-{'email','consent'}:abort(400,'Unsupported sign-up fields')
    with LOCK,connection() as db:
        db.execute('BEGIN IMMEDIATE');state=read_state(db);client_gallery(state,gallery_id)
        try:result=gallery_marketing.subscribe(state,gallery_id,payload.get('email'), 'popup',payload.get('consent',False))
        except gallery_marketing.MarketingError as error:return jsonify(error=str(error)),error.status_code
        record(db,state,'gallery.marketing.signup',{'gallery_id':gallery_id,'subscribed':result['subscribed']})
    return jsonify(ok=True,**result)


@app.post('/api/client/galleries/<gallery_id>/session')
def client_gallery_session(gallery_id):
    payload=request.get_json(silent=True) or {}
    if not isinstance(payload,dict) or set(payload)-{'email','marketing_opt_in','marketing_source','client_password','as_guest','password'}: abort(400,'Unsupported registration field')
    with LOCK,connection() as db:
        db.execute('BEGIN IMMEDIATE');state=read_state(db);gallery=entity(state,'galleries',gallery_id)
        if gallery.get('status')!='published': abort(404,'Gallery is not published')
        session=gallery_visitor(gallery);exclusive=session.get('exclusive',False)
        if payload.get('as_guest'):
            expected=gallery.get('password','')
            if expected and not secrets.compare_digest(str(expected),str(payload.get('password',''))): abort(403,'Gallery password required')
            exclusive=False
        elif payload.get('client_password'):
            expected=gallery.get('client_password','')
            if not gallery.get('client_exclusive_enabled') or not expected or not secrets.compare_digest(str(expected),str(payload['client_password'])): abort(403,'Client password is incorrect')
            exclusive=True
        else: client_gallery(state,gallery_id)
        visitor_id=session.get('id') or secrets.token_hex(16)
        existing=gallery_clients.visitor(state,gallery_id,visitor_id)
        address=payload.get('email','')
        if existing and address and address.casefold()!=existing.get('email','').casefold(): visitor_id=secrets.token_hex(16)
        try: result=gallery_clients.register_visitor(state,gallery_id,address,visitor_id=visitor_id,client_exclusive=exclusive,marketing_opt_in=payload.get('marketing_opt_in',False))
        except gallery_clients.ClientGalleryError as error: return jsonify(error=error.message,**error.details),error.status_code
        if address:
            try:gallery_marketing.subscribe(state,gallery_id,address,payload.get('marketing_source','email_registration'),payload.get('marketing_opt_in',False))
            except gallery_marketing.MarketingError as error:return jsonify(error=str(error)),error.status_code
        record(db,state,'client.session',{'gallery_id':gallery_id,'visitor_id':visitor_id,'exclusive':exclusive,'registered':bool(address)})
        response=jsonify(ok=True,**result)
        return set_gallery_session(response,gallery,{'id':visitor_id,'exclusive':exclusive,'client_epoch':hashlib.sha256(str(gallery.get('client_password','')).encode()).hexdigest()})


@app.post('/api/client/galleries/<gallery_id>/actions')
def client_gallery_action(gallery_id):
    payload=request.get_json(silent=True) or {};kind=payload.get('type')
    if kind=='favorite.submit':
        state=read_state();gallery=client_gallery(state,gallery_id);options=visitor_options(gallery)
        owner=studio_business.settings_view(state).get('contact_email') or gallery_business.gallery_settings(state).get('contact_email') or 'studio@lumen.example'
        return run_mail_action(state,'client.'+kind,{**payload,'gallery_id':gallery_id,'visitor_id':options['visitor_id']},
            lambda state,sender,persist:gallery_clients.handle(state,gallery_id,kind,payload,**options,send_mail=sender,owner_email=owner),targets=(('gallery_favorite_lists',payload.get('list_id')),))
    with LOCK,connection() as db:
        db.execute('BEGIN IMMEDIATE');state=read_state(db);gallery=client_gallery(state,gallery_id);options=visitor_options(gallery)
        try:
            owner=studio_business.settings_view(state).get('contact_email') or gallery_business.gallery_settings(state).get('contact_email') or 'studio@lumen.example'
            result=gallery_clients.handle(state,gallery_id,kind,payload,**options,send_mail=native_mail,owner_email=owner)
        except gallery_clients.ClientGalleryError as error: return jsonify(error=error.message,**error.details),error.status_code
        record(db,state,'client.'+str(kind),{**payload,'gallery_id':gallery_id,'visitor_id':options['visitor_id']})
        return jsonify(ok=True,**result)


def update_gallery(state,gallery,changes):
    allowed={'title','description','privacy','password','download_enabled','watermark','watermark_id',
             'cover_asset_id','show_on_homepage','date','event_date','tags','download_pin','download_sizes',
             'favorite_enabled','design','email_registration','download_favorites_only','download_limit',
             'client_exclusive_enabled','client_password','allow_client_private','favorite_notes_enabled','preset_favorite_lists','download_settings','client_only_set_ids','auto_expiry_date'}
    if not isinstance(changes,dict) or not changes or set(changes)-allowed:
        abort(400,'Unsupported collection setting')
    values=copy.deepcopy(changes)
    if 'auto_expiry_date' in values:
        try: values['auto_expiry_date']=gallery_expiry.validate_date(values['auto_expiry_date'])
        except gallery_expiry.ExpiryError as error: abort(400,str(error))
    for key in ['watermark','download_enabled','show_on_homepage','favorite_enabled','email_registration','download_favorites_only','client_exclusive_enabled','allow_client_private','favorite_notes_enabled']:
        if key in values and not isinstance(values[key],bool): abort(400,key+' must be true or false')
    for key in ['title','description','password','download_pin']:
        if key in values: values[key]=creation_text(values[key],key,key=='title',4000 if key=='description' else 200,key=='description')
    if values.get('download_pin') and not re.fullmatch(r'\d{4}',values['download_pin']): abort(400,'Download PIN must contain four digits')
    if 'privacy' in values and values['privacy'] not in ['private','password','public']: abort(400,'Choose a collection privacy setting')
    if values.get('privacy',gallery.get('privacy'))=='password' and not values.get('password',gallery.get('password')):
        abort(400,'Set a collection password')
    for key in ['date','event_date']:
        if key in values: values[key]=creation_date(values[key],'Event date')
    if 'tags' in values and (not isinstance(values['tags'],list) or len(values['tags'])>30 or any(not isinstance(t,str) or len(t)>80 for t in values['tags'])):
        abort(400,'Use up to thirty short collection tags')
    if values.get('cover_asset_id'):
        photo=entity(state,'assets',values['cover_asset_id'])
        if photo.get('gallery_id')!=gallery['id'] or photo.get('deleted'): abort(400,'Choose a cover from this collection')
    if values.get('watermark_id') and not any(w['id']==values['watermark_id'] for w in gallery_business.gallery_settings(state)['watermarks']):
        abort(404,'Watermark not found')
    if 'download_sizes' in values:
        sizes=values['download_sizes']
        if not isinstance(sizes,list) or not sizes or len(set(sizes))!=len(sizes) or set(sizes)-{'original','high_resolution','web_size','3600','2048','1024','640'}:
            abort(400,'Choose download image sizes')
    if 'download_limit' in values and (not isinstance(values['download_limit'],int) or isinstance(values['download_limit'],bool) or values['download_limit']<0): abort(400,'Enter a non-negative download limit')
    if 'design' in values:
        design=values['design']
        fields={'theme','cover_layout','font','color','grid','grid_spacing','thumbnail_size','navigation_style','cover_focal_x','cover_focal_y'}
        if not isinstance(design,dict) or set(design)-fields or len(json.dumps(design))>3000: abort(400,'Unknown collection design setting')
    if 'client_password' in values: values['client_password']=creation_text(values['client_password'],'Client password',False,200)
    if values.get('client_exclusive_enabled',gallery.get('client_exclusive_enabled')) and not values.get('client_password',gallery.get('client_password')): abort(400,'Set a client password')
    if 'client_only_set_ids' in values:
        ids=values['client_only_set_ids']
        if not isinstance(ids,list) or len(ids)!=len(set(ids)) or set(ids)-{x['id'] for x in gallery.get('sets',[])}: abort(400,'Choose collection photo sets')
    if 'preset_favorite_lists' in values:
        rows=values['preset_favorite_lists']
        if not isinstance(rows,list) or len(rows)>20: abort(400,'Use at most twenty favorite lists')
        for row in rows:
            if not isinstance(row,dict) or set(row)-{'id','name','limit','required'}: abort(400,'Unsupported favorite list setting')
            row['id']=creation_text(row.get('id') or uuid.uuid4().hex,'Favorite list ID',True,100)
            row['name']=creation_text(row.get('name'),'Favorite list name',True,100)
            if row.get('limit') is not None and (isinstance(row['limit'],bool) or not isinstance(row['limit'],int) or row['limit']<1): abort(400,'Enter a positive selection limit')
            if 'required' in row and not isinstance(row['required'],bool): abort(400,'Required must be true or false')
        if len({x['id'] for x in rows})!=len(rows): abort(400,'Favorite list IDs must be unique')
    if 'download_settings' in values:
        options=values['download_settings'];allowed_settings={'gallery_enabled','single_enabled','single_pin_required','email_tracking','single_size','limit','favorites_only'}
        if not isinstance(options,dict) or set(options)-allowed_settings: abort(400,'Unknown download setting')
        for key in ['gallery_enabled','single_enabled','single_pin_required','email_tracking','favorites_only']:
            if key in options and not isinstance(options[key],bool): abort(400,key+' must be true or false')
        if 'limit' in options and (isinstance(options['limit'],bool) or not isinstance(options['limit'],int) or not 0<=options['limit']<=100000): abort(400,'Enter a non-negative photo limit')
        if options.get('single_size') and options['single_size'] not in gallery_clients.SIZE_WIDTHS: abort(400,'Choose a supported photo size')
        values['download_settings']={**gallery_clients.download_policy(gallery),**options}
    if 'download_enabled' in values and 'download_settings' not in values and gallery.get('download_settings'):
        values['download_settings']={**gallery['download_settings'],'gallery_enabled':values['download_enabled'],'single_enabled':values['download_enabled']}
    if 'watermark' in values or 'watermark_id' in values: watermarks.freeze_existing(state,gallery)
    gallery.update(values,updated_at=now())


def share_gallery(state,payload):
    gallery=entity(state,'galleries',payload.get('gallery_id'))
    if gallery.get('status')!='published': abort(409,'Publish this collection before sharing')
    recipient=creation_text(payload.get('to'),'Recipient',True,320)
    if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',recipient): abort(400,'Enter a recipient email address')
    subject=creation_text(payload.get('subject'),'Subject',True,200)
    body=creation_text(payload.get('body'),'Message',True,20000,True)
    data=json.dumps({'to':recipient,'subject':subject,'body':body}).encode()
    outgoing=urllib.request.Request((studio_mailhub.require_origin()+'/api/mail/send'),data=data,
        headers={'Content-Type':'application/json','Cookie':'user_id='+identity()},method='POST')
    try:
        with urllib.request.urlopen(outgoing,timeout=15) as response:
            delivered=json.load(response)
    except (urllib.error.URLError,ValueError,TimeoutError): abort(502,'Mail could not be sent. Try again.')
    if not isinstance(delivered,dict) or delivered.get('error') or not isinstance(delivered.get('mail'),dict): abort(502,'Mail service did not confirm this message')
    item={'id':uuid.uuid4().hex,'to':recipient,'subject':subject,'body':body,'created_at':now()}
    gallery.setdefault('shares',[]).append(item)
    return {'share':item,'mail_sent':bool(delivered)}


@app.post('/api/studio/branding/assets')
def upload_studio_branding():
    role=request.form.get('role','');file=request.files.get('file')
    if not file:return jsonify(error='Choose a branding image'),400
    limit=studio_branding.ROLES.get(role,0)
    try:
        raw=file.read(limit+1);metadata=studio_branding.validate(raw,role)
        derived=studio_branding.white_logo(raw) if role=='logo' else None
    except studio_branding.BrandingError as error:return jsonify(error=str(error)),error.status_code
    created=[]
    with LOCK,connection() as db:
        db.execute('BEGIN IMMEDIATE');state=read_state(db);who=identity()
        item=studio_branding.register(state,role,metadata);items=[(item,raw)]
        if derived is not None:items.append((studio_branding.register(state,'cover_logo',studio_branding.validate(derived,'cover_logo')),derived))
        try:
            directory=DATA/'studio-branding'/who;directory.mkdir(parents=True,exist_ok=True)
            for entry,content in items:
                target=directory/(entry['id']+entry['extension']);target.write_bytes(content);created.append(target)
            record(db,state,'studio.branding.upload',{'asset_id':item['id'],'role':role})
        except Exception:
            for target in created:target.unlink(missing_ok=True)
            raise
    return jsonify(asset=item,studio_branding=studio_branding.settings(state))


def studio_branding_response(state,who,asset_id):
    item=next((x for x in state.get('studio_branding_assets',[]) if x['id']==asset_id and not x.get('deleted')),None)
    if not item or not re.fullmatch(r'SB-[a-f0-9]{32}',asset_id):abort(404,'Branding image is unavailable')
    path=DATA/'studio-branding'/who/(item['id']+item['extension'])
    if not path.is_file() or path.is_symlink():abort(404,'Branding image is unavailable')
    return send_file(path,mimetype=item['mime'],conditional=True)


@app.get('/api/studio/branding/assets/<asset_id>')
def studio_branding_asset(asset_id):return studio_branding_response(read_state(),identity(),asset_id)


@app.get('/api/client/studio/branding/<kind>/<target_id>/<asset_id>')
def client_studio_branding_asset(kind,target_id,asset_id):
    if kind not in {'document','invoice'}:abort(404)
    with connection() as db:who,cid,state=invited_workspace(db,kind,target_id)
    target=studio_business.document(copy.deepcopy(state),target_id) if kind=='document' else entity(state,'invoices',target_id)
    owner,_=studio_business.assigned(copy.deepcopy(state),{},target)
    if owner['id']!=cid or target.get('status')=='draft' or target.get('deleted'):abort(404)
    allowed={state.get('studio_settings',{}).get(role+'_asset_id') for role in studio_branding.ROLES}
    if asset_id not in allowed:abort(404)
    return studio_branding_response(state,who,asset_id)


def public_studio_profile(state,kind,target_id):
    settings=studio_business.settings_view(state)
    profile={k:v for k,v in settings.items() if k in ['business_name','contact_email','phone','address','website']}
    profile['branding']={k:v for k,v in studio_branding.settings(state).items() if not k.endswith('_asset')}
    for role in studio_branding.ROLES:
        asset=studio_branding.settings(state).get(role+'_asset')
        if asset:profile['branding'][role+'_url']='/api/client/studio/branding/'+kind+'/'+target_id+'/'+asset['id']+'?token='+request.args.get('token','')
    return profile


def contact_form_workspace(db,public_id):
    if not re.fullmatch(r'[A-Za-z0-9_-]{20,100}',public_id):abort(404,'Contact form is unavailable')
    rows=db.execute("SELECT identity,state FROM workspaces WHERE EXISTS (SELECT 1 FROM json_each(workspaces.state,'$.contact_forms') AS form WHERE json_extract(form.value,'$.public_id')=? AND COALESCE(json_extract(form.value,'$.deleted'),0)=0)",(public_id,)).fetchall()
    if len(rows)!=1:abort(404,'Contact form is unavailable')
    return rows[0][0],json.loads(rows[0][1])


def deliver_notification(message,who):
    """Place one notification in the owner's MailHub Inbox (EXCHANGE.md delivery)."""
    payload={'email':{'id':message['id'],'from':message['from'],'subject':message['subject'],'body':message['body'],'bodyFormat':message.get('bodyFormat','text')}}
    outgoing=urllib.request.Request((studio_mailhub.require_origin()+'/api/mail/deliver'),data=json.dumps(payload).encode(),headers={'Content-Type':'application/json','Cookie':'user_id='+who},method='POST')
    with urllib.request.urlopen(outgoing,timeout=20) as response:return json.load(response)


@app.route('/api/client/studio/contact-forms/<public_id>',methods=['GET','POST'])
def public_contact_form(public_id):
    with LOCK,connection() as db:
        who,state=contact_form_workspace(db,public_id)
        try:
            if request.method=='GET':
                form=studio_contact_forms.safe_view(state,public_id)
                form['business_name']=studio_business.settings_view(state)['business_name']
                return jsonify(form)
        except studio_contact_forms.ContactFormError as error:return jsonify(error=str(error)),error.status_code
    recipient=studio_business.settings_view(state).get('contact_email')
    if not recipient:
        lookup=urllib.request.Request((studio_mailhub.require_origin()+'/api/mail/state'),headers={'Cookie':'user_id='+who})
        try:
            with urllib.request.urlopen(lookup,timeout=15) as response:recipient=json.load(response)['mail']['user']['email']
        except (OSError,ValueError,KeyError) as error:
            app.logger.exception('Contact form recipient lookup failed for workspace %s',who)
            return jsonify(error='Studio notification address is unavailable'),502
    payload=request.get_json(silent=True) or {}
    return run_mail_action(state,'client.contact_form.submit',{'form_public_id':public_id},
        lambda state,sender,persist:studio_contact_forms.submit(state,public_id,payload,recipient=recipient,send_mail=sender),
        who=who,transport=lambda message:deliver_notification(message,who))


@app.post('/api/studio/attachments')
def upload_studio_attachments():
    who=identity()
    try: rows=studio_attachments.upload(request.files.getlist('files'),who)
    except studio_attachments.AttachmentError as error:return jsonify(error=str(error)),error.status_code
    with LOCK,connection() as db:
        state=read_state(db);registered=state.setdefault('studio_attachments',[])
        ids={row['id'] for row in registered}
        registered.extend({**row,'uploaded_at':now()} for row in rows if row['id'] not in ids)
        record(db,state,'studio.attachment.upload',{'file_ids':[row['id'] for row in rows]},who)
    return jsonify(files=rows)


def native_mail(message, workspace_identity=None):
    message=copy.deepcopy(message)
    public_origin=studio_mail_links.origin(request.host_url,app.config.get('PUBLIC_CLIENT_ORIGIN') or os.environ.get('STUDIO_PUBLIC_ORIGIN'),app.config.get('TRUSTED_CLIENT_ORIGINS',()))
    if isinstance(message.get('body'),str):message['body']=studio_mail_links.render(message['body'],public_origin)
    endpoint='reply' if message.get('threadId') else 'send'
    native_payload=message
    if endpoint=='reply':
        native_payload={'thread_id':message['threadId'],'body':message.get('body',''),'reply_all':False,'attachments':message.get('attachments',[])}
        if message.get('reply_to_native_id'):native_payload['reply_to_id']=message['reply_to_native_id']
    headers={'Content-Type':'application/json','Cookie':'user_id='+(workspace_identity or identity())}
    origin=studio_mailhub.require_origin()
    reply_binding=None
    try:
        query=urllib.request.Request(origin+'/api/mail/state',headers=headers,method='GET')
        with urllib.request.urlopen(query,timeout=15) as response:before=json.load(response)
        if endpoint=='reply':
            reply_binding=studio_native_reply.prepare(before,workspace_identity or identity(),message)
            native_payload.update(reply_to_id=reply_binding['reference_id'],reply_all=reply_binding['reply_all'])
        elif not isinstance(before,dict) or not isinstance(before.get('mail'),dict) or not isinstance(before['mail'].get('emails'),list) or any(not isinstance(row,dict) for row in before['mail']['emails']):
            raise ValueError('Native MailHub history has no email list')
    except (OSError,ValueError,studio_native_reply.ReplyBindingError) as error:
        app.logger.exception('MailHub history verification failed before %s',endpoint)
        raise studio_business.StudioError('MailHub history could not be verified before sending; no new mail was sent.',503,mail_committed=False) from error
    outgoing=urllib.request.Request(origin+'/api/mail/'+endpoint,data=json.dumps(native_payload).encode(),headers=headers,method='POST')
    try:
        with urllib.request.urlopen(outgoing,timeout=15) as response:delivered=json.load(response)
    except (OSError,ValueError) as error:
        message='Mail delivery is uncertain. Inspect MailHub before resending.'
        if isinstance(error,urllib.error.HTTPError) and 400<=error.code<500:
            message='MailHub rejected /api/mail/'+endpoint+' (HTTP '+str(error.code)+').'
        raise studio_business.StudioError(message,502) from error
    try:
        if not isinstance(delivered,dict) or delivered.get('error') or not isinstance(delivered.get('mail'),dict):
            raise ValueError('MailHub acknowledgement is malformed')
        if reply_binding is not None:
            committed=studio_native_reply.committed(reply_binding,delivered)
        else:
            committed=gallery_share_transport.normalize(before,delivered,native_payload)['mail']
        if not all(isinstance(committed.get(key),str) and committed[key] for key in ('id','threadId')):
            raise ValueError('Native sent message lacks identifiers')
        fields=('id','name','size','type','url')
        expected=[{key:row.get(key,'') for key in fields} for row in native_payload.get('attachments',[])]
        attachments=committed.get('attachments',[])
        if not isinstance(attachments,list) or any(not isinstance(row,dict) for row in attachments):raise ValueError('Native sent attachments are malformed')
        actual=[{key:row.get(key,'') for key in fields} for row in attachments]
        if actual!=expected:raise ValueError('Native sent attachments do not match the request')
    except (ValueError,RuntimeError,KeyError,TypeError,AttributeError,studio_native_reply.ReplyBindingError) as error:
        app.logger.exception('MailHub acknowledgement failed Sent receipt validation for %s',endpoint)
        raise studio_business.StudioError('MailHub did not confirm one new matching Sent message. Inspect MailHub before resending.',502) from error
    delivered['sent_message']=copy.deepcopy(committed)
    return delivered


def invited_workspace(db,kind,target_id):
    token=request.args.get('token','')
    if not isinstance(token,str) or len(token)<32 or len(token)>200: abort(404,'Invitation not found')
    row=db.execute('SELECT identity,client_id FROM client_invitations WHERE token_hash=? AND kind=? AND target_id=?',(hashlib.sha256(token.encode()).hexdigest(),kind,target_id)).fetchone()
    if not row: abort(404,'Invitation not found')
    who,cid=row
    stored=db.execute('SELECT state FROM workspaces WHERE identity=?',(who,)).fetchone()
    if not stored: abort(404,'Invitation not found')
    return who,cid,json.loads(stored[0])


@app.get('/api/client/studio/documents/<document_id>')
def invited_document(document_id):
    with LOCK,connection() as db:
        who,cid,state=invited_workspace(db,'document',document_id)
        try:
            dto=studio_business.public_document(state,document_id,cid)
            row=studio_business.document(state,document_id)
            if row.get('status')=='sent' and row.get('delivery_status') not in {'sending','unknown','delivered_conflict'}:
                row.update(status='viewed',viewed_at=now());studio_business.sync_legacy(state,row)
                record(db,state,'client.document.view',{'document_id':document_id,'client_id':cid},who)
                dto['status']='viewed'
        except studio_business.StudioError as error: return jsonify(error=error.message),error.status_code
        dto['business']=public_studio_profile(state,'document',document_id)
        dto['client']={k:v for k,v in studio_business.contact(copy.deepcopy(state),cid).items() if k in ['name','email','company']}
        return jsonify(dto)


def contract_pdf_response(document, customer, studio):
    from studio_document_pdf import render_document_pdf, DocumentPdfError
    if document.get('kind') != 'contract' or document.get('deleted'): abort(404,'Contract is unavailable')
    try: content=render_document_pdf(document,customer,studio)
    except DocumentPdfError as error: return jsonify(error=str(error)),error.status_code
    filename=re.sub(r'[^A-Za-z0-9._-]','_',str(document.get('id') or 'Contract'))+'.pdf'
    return send_file(io.BytesIO(content),mimetype='application/pdf',as_attachment=request.args.get('download','1')!='0',download_name=filename)


@app.get('/api/studio/documents/<document_id>/pdf')
def owner_contract_pdf(document_id):
    state=read_state()
    try:
        document=studio_business.document(copy.deepcopy(state),document_id,'contract')
        customer=studio_business.contact(copy.deepcopy(state),document['client_id'])
    except studio_business.StudioError as error:return jsonify(error=error.message),error.status_code
    return contract_pdf_response(document,customer,studio_business.settings_view(state))


@app.get('/api/client/studio/documents/<document_id>/pdf')
def invited_contract_pdf(document_id):
    with connection() as db:who,cid,state=invited_workspace(db,'document',document_id)
    try:
        document=studio_business.public_document(state,document_id,cid)
        customer=studio_business.contact(copy.deepcopy(state),cid)
    except studio_business.StudioError as error:return jsonify(error=error.message),error.status_code
    return contract_pdf_response(document,customer,studio_business.settings_view(state))


@app.post('/api/client/studio/documents/<document_id>/review')
def invited_document_review(document_id):
    with LOCK,connection() as db:
        db.execute('BEGIN IMMEDIATE');who,cid,state=invited_workspace(db,'document',document_id)
        try: result=studio_business.client_review(state,document_id,cid,request.get_json(silent=True) or {})
        except studio_business.StudioError as error: return jsonify(error=error.message),error.status_code
        record(db,state,'client.document.review',{'document_id':document_id,'client_id':cid,'status':studio_business.document(state,document_id)['status']},who)
        return jsonify(ok=True,**result)


@app.get('/api/client/studio/invoices/<invoice_id>')
def invited_invoice(invoice_id):
    with connection() as db:
        who,cid,state=invited_workspace(db,'invoice',invoice_id)
    invoice=entity(state,'invoices',invoice_id)
    owner,_=studio_business.assigned(copy.deepcopy(state),{},invoice)
    if owner['id']!=cid or invoice.get('deleted') or invoice.get('status')=='draft' and invoice.get('delivery_status') not in {'sending','unknown'}:abort(404,'Invoice is unavailable')
    keys=['id','number','currency','status','issue_date','due_date','items','subtotal','discount','discount_amount','tax_rate','tax_amount','total','paid','payment_schedule','notes','terms','payment_instructions','sent_at','invoice_header_fields']
    dto={k:copy.deepcopy(invoice[k]) for k in keys if k in invoice}
    if invoice.get('status') in {'draft','sent','partial'} and invoice.get('delivery_status') in {'sending','unknown','delivered_conflict'}:
        dto['status']=invoice['delivery_status'];dto['read_only']=True
    if not dto.get('payment_instructions'):
        dto['payment_instructions']='\n\n'.join(method['name']+': '+method['instructions'] for method in studio_business.settings_view(state).get('manual_payment_methods',[]) if method.get('enabled'))
    dto['historical_balance']=round(max(0,float(invoice['total'])-float(invoice.get('paid',0))),2)
    dto['cancelled']=invoice.get('status') in {'cancelled','void'}
    dto['balance']=0 if dto['cancelled'] else dto['historical_balance']
    if dto['cancelled']:dto['payment_instructions']=''
    dto['client']={k:v for k,v in owner.items() if k in ['name','email','address','company']}
    dto['business']=public_studio_profile(state,'invoice',invoice_id)
    dto['payments']=[{k:p[k] for k in ['amount','method','reference','date','at','receipt_sent_at'] if k in p} for p in invoice.get('payments',[])]
    return jsonify(dto)


def public_booking_workspace(db):
    who=request.args.get('studio') or identity()
    if not re.fullmatch('[A-Za-z0-9_-]{1,64}',who): abort(404,'Booking page not found')
    row=db.execute('SELECT state FROM workspaces WHERE identity=?',(who,)).fetchone()
    if not row: abort(404,'Booking page not found')
    return who,json.loads(row[0])


@app.route('/api/client/studio/bookings/<session_id>', methods=['GET', 'POST'])
def public_booking(session_id):
    with LOCK, connection() as db:
        if request.method == 'POST': db.execute('BEGIN IMMEDIATE')
        who, state = public_booking_workspace(db)
        try:
            if request.method == 'GET': return jsonify(studio_booking.available(state, session_id))
            result, message = studio_booking.prepare_reservation(state, session_id, request.get_json(silent=True) or {})
        except studio_business.StudioError as error: return jsonify(error=error.message, **error.details), error.status_code
        booking_id = result['booking']['id']
        booking = next(row for row in state['booking_requests'] if row['id'] == booking_id)
        receipt_id = prepare_transaction_notification(booking, 'booking.confirmation')
        record(db, state, 'client.booking', {'session_type_id': session_id, 'booking_id': booking_id, 'start': result['booking']['start']}, who)
    outcome = deliver_transaction_notification(message, who)
    with LOCK, connection() as db:
        db.execute('BEGIN IMMEDIATE')
        stored = db.execute('SELECT state FROM workspaces WHERE identity=?', (who,)).fetchone()
        latest = json.loads(stored[0]) if stored is not None else {}
        booking = next((row for row in latest.get('booking_requests', []) if row['id'] == booking_id), None)
        try:
            if booking is None: raise studio_delivery.ConcurrentDeliveryEdit('The saved booking is no longer available')
            complete_transaction_notification(booking, receipt_id, outcome)
        except studio_delivery.ConcurrentDeliveryEdit as error:
            return jsonify(error='The appointment was booked. ' + str(error) + '. Inspect MailHub before booking again.',
                           **transaction_notification_result(outcome)), 409
        record(db, latest, 'client.booking.notification', {'booking_id': booking_id, 'receipt_id': receipt_id, 'status': outcome['status']}, who)
    return jsonify(ok=True, **result, **transaction_notification_result(outcome))


@app.get('/api/client/studio/invoices/<invoice_id>/pdf')
def invited_invoice_pdf(invoice_id):
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib import colors
    from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer,Table,TableStyle,Image as PdfImage
    from xml.sax.saxutils import escape
    data=invited_invoice(invoice_id).get_json();stream=io.BytesIO();styles=getSampleStyleSheet()
    doc=SimpleDocTemplate(stream,title='Invoice '+data['number'],author=data['business']['business_name'])
    branding=data['business'].get('branding',{});font='Times-Roman' if branding.get('font_theme')=='serif' else 'Helvetica'
    for style in styles.byName.values():style.fontName=font
    accent=colors.HexColor(branding.get('accent_color','#279b8c'))
    styles['Heading1'].textColor=accent;styles['Heading3'].textColor=accent
    business=[Paragraph(escape(data['business']['business_name']),styles['Title'])]
    with connection() as db:who,cid,state=invited_workspace(db,'invoice',invoice_id)
    logo_id=state.get('studio_settings',{}).get('logo_asset_id')
    logo=next((x for x in state.get('studio_branding_assets',[]) if x['id']==logo_id and not x.get('deleted')),None)
    if logo and re.fullmatch(r'SB-[a-f0-9]{32}',logo['id']):
        path=DATA/'studio-branding'/who/(logo['id']+logo['extension'])
        if path.is_file() and not path.is_symlink():business=[PdfImage(str(path),width=min(140,logo['width']*48/max(1,logo['height'])),height=min(48,logo['height']*140/max(1,logo['width'])))]
    heading=[Paragraph('Invoice '+escape(data['number']),styles['Heading1']),Paragraph('Due: '+escape(data.get('due_date') or '—'),styles['Normal'])]
    for field in data.get('invoice_header_fields',[]):heading.append(Paragraph(escape(field['name'])+': '+escape(field['value']),styles['Normal']))
    top=Table([[business,heading]],colWidths=[270,210]);top.setStyle(TableStyle([('VALIGN',(0,0),(-1,-1),'TOP'),('BOTTOMPADDING',(0,0),(-1,-1),25)]))
    story=[top,Paragraph('Bill to: '+escape(data['client']['name']),styles['Normal']),Spacer(1,25)]
    if data.get('cancelled'):story += [Paragraph('CANCELLED - No further payment is requested.',styles['Heading2']),Paragraph('Historical unpaid amount: '+data.get('currency','USD')+' '+format(data.get('historical_balance',0),'.2f'),styles['Normal']),Spacer(1,15)]
    rows=[['Description','Qty','Unit Price','Amount']]
    currency=data.get('currency','USD')
    for line in data.get('items',[]): rows.append([Paragraph(escape(line['description']),styles['Normal']),str(line.get('quantity',1)),f"{line.get('unit_price',line.get('amount',0)):,.2f}",f"{line.get('amount',line.get('total',0)):,.2f}"])
    table=Table(rows,colWidths=[280,40,80,80]);table.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor('#eeeeee')),('LINEBELOW',(0,0),(-1,0),.6,colors.gray),('TOPPADDING',(0,0),(-1,-1),10),('BOTTOMPADDING',(0,0),(-1,-1),10)]));story+=[table,Spacer(1,25)]
    for label,key in [('Total','total'),('Paid','paid'),('Balance due','balance')]: story.append(Paragraph(f"{label}: {currency} {data[key]:,.2f}",styles['Heading3']))
    for key in ['payment_instructions','notes','terms']:
        if data.get(key): story.extend([Spacer(1,15),Paragraph(escape(data[key]).replace('\n','<br/>'),styles['Normal'])])
    doc.build(story);stream.seek(0);return send_file(stream,mimetype='application/pdf',as_attachment=True,download_name=data['number']+'.pdf')


@app.get('/api/galleries/<gallery_id>/favorite-lists/<list_id>/export')
def export_favorite_filenames(gallery_id,list_id):
    import csv
    state=read_state();entity(state,'galleries',gallery_id)
    row=next((r for r in state.get('gallery_favorite_lists',[]) if r['id']==list_id and r['gallery_id']==gallery_id),None)
    if not row: abort(404,'Favorite list not found')
    output=io.StringIO();writer=csv.writer(output);writer.writerow(['Filename','Note'])
    for aid in row.get('asset_ids',[]):
        asset=next((a for a in state.get('assets',[]) if a['id']==aid and a.get('gallery_id')==gallery_id and not a.get('deleted')),None)
        if asset: writer.writerow([asset['filename'],row.get('notes',{}).get(aid,'')])
    return send_file(io.BytesIO(output.getvalue().encode('utf-8-sig')),mimetype='text/csv',as_attachment=True,download_name='favorite-filenames.csv')


@app.get('/api/galleries/<gallery_id>/favorite-lists/<list_id>/download')
def download_owner_favorite_list(gallery_id,list_id):
    """Owner source download; independent of the client download permission gate."""
    import tempfile
    import zipfile
    state=read_state();entity(state,'galleries',gallery_id)
    row=next((r for r in state.get('gallery_favorite_lists',[]) if r['id']==list_id and r['gallery_id']==gallery_id),None)
    if not row:abort(404,'Favorite list not found')
    ids=row.get('asset_ids',[])
    if not isinstance(ids,list) or not ids or len(ids)!=len(set(ids)):abort(409,'The favorite list has no downloadable photographs')
    photos=[]
    for aid in ids:
        asset=next((a for a in state.get('assets',[]) if a['id']==aid and a.get('gallery_id')==gallery_id and not a.get('deleted')),None)
        if asset is None:abort(409,'A favorite photograph is unavailable')
        path=media_path(asset)
        if not path.is_file():abort(409,'A favorite photograph is unavailable')
        photos.append((asset,path))
    output=tempfile.SpooledTemporaryFile(max_size=16*1024*1024,mode='w+b');used=set()
    try:
        with zipfile.ZipFile(output,'w',compression=zipfile.ZIP_STORED) as archive:
            for asset,path in photos:
                name=Path(asset.get('filename') or path.name).name.replace('\\','_')
                if name in {'','.','..'}:name=asset['id']+path.suffix
                if name in used:name=Path(name).stem+'-'+asset['id'][:12]+Path(name).suffix
                if name in used:abort(409,'Photograph names are ambiguous')
                used.add(name);archive.write(path,arcname=name)
        output.seek(0)
        response=send_file(output,mimetype='application/zip',as_attachment=True,download_name='client-favorites.zip')
        response.call_on_close(output.close);response.headers['Cache-Control']='private, no-store'
        return response
    except Exception:
        output.close();raise


@app.get('/api/galleries/<gallery_id>/activities')
def gallery_activities(gallery_id):
    state=read_state();entity(state,'galleries',gallery_id)
    with connection() as db:
        rows=db.execute('SELECT seq,at,action,payload FROM audit WHERE identity=? ORDER BY seq DESC',(identity(),)).fetchall()
    output=[]
    for seq,at,action,payload in rows:
        detail=json.loads(payload)
        if detail.get('gallery_id')==gallery_id or detail.get('destination_gallery_id')==gallery_id:
            output.append({'id':seq,'at':at,'action':action,'payload':detail})
    return jsonify(activities=output,private_flags={a['id']:{'private':bool(a.get('private')),'client_private':bool(a.get('client_private'))} for a in state.get('assets',[]) if a.get('gallery_id')==gallery_id and not a.get('deleted')},**{key:[v for v in state.get(key,[]) if v.get('gallery_id')==gallery_id] for key in ['gallery_visitors','gallery_download_history','gallery_download_events']})


@app.post('/api/branding/assets')
def branding_upload():
    file = request.files.get('file')
    if not file: abort(400, 'Choose a branding image')
    role = request.form.get('role', '')
    raw = file.read(10 * 1024 * 1024 + 1)
    metadata = gallery_business.validate_branding_image(raw, role)
    asset_id = 'BR-' + uuid.uuid4().hex
    target = DATA / 'branding' / identity() / (asset_id + metadata['extension'])
    target.parent.mkdir(parents=True, exist_ok=True)
    with LOCK, connection() as db:
        db.execute('BEGIN IMMEDIATE'); state = read_state(db)
        item = {'id': asset_id, 'role': role, 'url': '/api/branding/assets/' + asset_id,
                **metadata}
        result = gallery_business.register_branding_asset(state, item)
        try:
            target.write_bytes(raw)
            record(db, state, 'branding.asset.upload', {'asset_id': asset_id, 'role': role})
        except Exception:
            target.unlink(missing_ok=True)
            raise
    return jsonify(ok=True, **result)


@app.get('/api/branding/assets/<asset_id>')
def branding_asset(asset_id):
    state = read_state()
    item = next((a for a in state.get('branding_assets', []) if a.get('id') == asset_id), None)
    if not item: abort(404, 'Branding image is unavailable')
    directory = DATA / 'branding' / identity()
    paths = list(directory.glob(asset_id + '.*'))
    if len(paths) != 1: abort(404, 'Branding image is unavailable')
    return send_file(paths[0], mimetype=item['mime'], conditional=True)


@app.post('/api/watermarks/upload')
def upload_watermark():
    file=request.files.get('file') or request.files.get('image')
    if not file: abort(400,'Choose a watermark image')
    with LOCK,connection() as db:
        db.execute('BEGIN IMMEDIATE');state=read_state(db)
        item=watermarks.store_image(state,file,DATA,identity())
        record(db,state,'watermark.image.upload',{'image_id':item['id'],'filename':file.filename})
    return jsonify(ok=True,image=item)


def homepage_access():
    state=read_state();settings=gallery_business.gallery_settings(state)
    if not settings['show_homepage']: abort(404,'Homepage is not available')
    password=settings.get('homepage_password','')
    supplied=request.headers.get('X-Homepage-Password','')
    signed=hmac.new(ADMIN_FILE.read_bytes(),(identity()+':homepage:'+password).encode(),hashlib.sha256).hexdigest()
    if password and not secrets.compare_digest(request.cookies.get('gallery_homepage',''),signed) and not secrets.compare_digest(supplied,password): abort(403,'Homepage password required')
    return state,settings,signed


def private_image_preview(state,gallery,asset):
    # Client previews are decoded and bounded, never aliases for original bytes.
    with Image.open(media_path(asset)) as source:
        image=ImageOps.exif_transpose(source).convert('RGB')
        image.thumbnail((1600,1600))
    image=watermarks.apply(image,watermarks.for_asset(state,gallery,asset))
    output=io.BytesIO();image.save(output,format='JPEG',quality=85);output.seek(0)
    response=send_file(output,mimetype='image/jpeg')
    response.headers['Cache-Control']='private, no-store'
    response.headers['Vary']='Cookie'
    response.headers['X-Content-Type-Options']='nosniff'
    return response


def homepage_cover_asset(state, gallery):
    """Select one guest-safe marketing teaser without granting gallery access.

    Email registration gates the photographs inside a collection. It does not
    hide an explicitly listed homepage teaser. Private photographs and client-
    only sets never become public cover candidates, even for a known visitor.
    """
    if (gallery.get('status') != 'published' or gallery.get('deleted')
            or gallery.get('privacy') == 'private'
            or not gallery.get('show_on_homepage', True)):
        return None
    private_sets = set(gallery.get('client_only_set_ids') or [])
    private_sets.update(gallery.get('client_only_sets') or [])
    private_sets.update(item['id'] for item in gallery.get('sets', [])
                        if item.get('client_only'))
    photos = [asset for asset in state.get('assets', [])
              if asset.get('gallery_id') == gallery['id']
              and not asset.get('deleted') and not asset.get('deleted_at')
              and not asset.get('private') and not asset.get('client_private')
              and asset.get('set_id') not in private_sets]
    cover = next((asset for asset in photos
                  if asset['id'] == gallery.get('cover_asset_id')),
                 photos[0] if photos else None)
    return copy.deepcopy(cover) if cover else None


@app.get('/api/client/homepage/collections/<gallery_id>/cover')
def homepage_collection_cover(gallery_id):
    state,settings,signed=homepage_access()
    gallery=next((item for item in state.get('galleries',[]) if item.get('id')==gallery_id),None)
    # A password collection may intentionally advertise its bounded cover on the
    # homepage. Entering that collection still requires its own visitor access.
    if not gallery or gallery.get('status')!='published' or gallery.get('deleted') or gallery.get('privacy')=='private' or not gallery.get('show_on_homepage',True):abort(404,'Cover is unavailable')
    cover=homepage_cover_asset(state,gallery)
    if not cover:abort(404,'Cover is unavailable')
    return private_image_preview(state,gallery,cover)


@app.get('/api/client/homepage')
def client_homepage():
    state,settings,signed=homepage_access()
    output=[]
    for gallery in state.get('galleries',[]):
        if gallery.get('status')!='published' or gallery.get('deleted') or gallery.get('privacy')=='private' or not gallery.get('show_on_homepage',True): continue
        cover=homepage_cover_asset(state,gallery)
        cover_url=('/api/client/homepage/collections/'+gallery['id']+'/cover') if cover else None
        output.append({'id':gallery['id'],'title':gallery['title'],'date':gallery.get('date',gallery.get('event_date','')),
                       'created_at':gallery.get('created_at',''),'cover_url':cover_url,
                       'client_url':'/client/gallery/'+gallery['id'],'password_protected':bool(gallery.get('password'))})
    order=settings['collection_sort_order'];reverse=order.endswith('_desc')
    if order!='custom':
        field='title' if order.startswith('name') else 'date' if order.startswith('event') else 'created_at'
        output.sort(key=lambda x:(x.get(field) or '').casefold(),reverse=reverse)
    info=settings['homepage_info']
    public={k:settings[k] for k in ['studio_name','homepage_title','homepage_description','homepage_info','profile_image_url','logo_url','favicon_url','remove_branding','custom_domain_status']}
    if info.get('biography'): public['biography']=settings['biography']
    if info.get('contact_email'): public['contact_email']=settings['contact_email']
    profile=state.get('studio_settings',{})
    if info.get('phone_number'):public['phone_number']=profile.get('phone','')
    if info.get('business_address'):public['business_address']=profile.get('address','')
    def safe_profile_url(value):
        if not isinstance(value,str):return ''
        parsed=urllib.parse.urlsplit(value)
        return value if parsed.scheme in {'http','https'} and parsed.netloc and not parsed.username and not parsed.password else ''
    if info.get('website'):public['website']=safe_profile_url(profile.get('website',''))
    if info.get('social_links'):public['social_links']=[{'label':str(item.get('label',''))[:80],'url':safe_profile_url(item.get('url',''))} for item in profile.get('social_links',[]) if isinstance(item,dict) and safe_profile_url(item.get('url',''))]
    response=jsonify(settings=public,collections=output)
    response.set_cookie('gallery_homepage',signed,httponly=True,samesite='Lax',path='/api')
    return response


def gallery_public_origin():
    configured=app.config.get('PUBLIC_CLIENT_ORIGIN') or os.environ.get('STUDIO_PUBLIC_ORIGIN')
    trusted=app.config.get('TRUSTED_CLIENT_ORIGINS',())
    base=studio_mail_links.origin(request.host_url,configured,trusted)
    candidate=request.headers.get('Origin')
    if not candidate:
        parsed=urllib.parse.urlsplit(request.headers.get('Referer',''))
        candidate=(parsed.scheme+'://'+parsed.netloc) if parsed.scheme and parsed.netloc else None
    return studio_mail_links.origin(candidate,base,trusted)


@app.route('/api/client/marketing/unsubscribe/<token>',methods=['GET','POST'])
def marketing_unsubscribe(token):
    with LOCK,connection() as db:
        if request.method=='POST':db.execute('BEGIN IMMEDIATE')
        binding=gallery_unsubscribe.lookup(db,token)
        if not binding:abort(404,'Email preference link not found')
        who,address=binding
        row=db.execute('SELECT state FROM workspaces WHERE identity=?',(who,)).fetchone()
        if not row:abort(404,'Email preference link not found')
        state=json.loads(row[0]);done=request.method=='POST'
        if done:
            gallery_unsubscribe.unsubscribe(state,address,now())
            record(db,state,'marketing.unsubscribe',{'recipient':address},workspace_identity=who)
        brand=state.get('studio_settings',{}).get('business_name') or gallery_business.gallery_settings(state)['studio_name']
        return gallery_unsubscribe.page(brand,address,done),200,{'Content-Type':'text/html; charset=utf-8','Cache-Control':'no-store','Referrer-Policy':'no-referrer'}


def marketing_unsubscribe_url(db,address,origin=None,workspace_identity=None):
    value=gallery_unsubscribe.issue(db,workspace_identity or identity(),address,origin or gallery_public_origin(),now())
    db.commit()  # The sent capability must survive a later delivery acknowledgement failure.
    return value


def create_owner_gallery_delivery(payload):
    """Commit an owner-authorized selection before attempting mock delivery mail."""
    if payload.get('to'):
        studio_mailhub.require_origin()
    who=identity();claim=None
    try:
        with LOCK,connection() as db:
            db.execute('BEGIN IMMEDIATE');state=read_state(db)
            result=gallery_deliveries.create_delivery(state,payload,
                snapshot_assets=lambda assets:gallery_delivery_files.snapshot(assets,media_path),
                download_url=lambda delivery:gallery_delivery_files.issue(db,who,delivery['id'],gallery_public_origin(),now()))
            delivery=result['delivery']
            record(db,state,'gallery.delivery.create',{'delivery_id':delivery['id'],'gallery_id':delivery['gallery_id'],'photo_count':len(delivery['assets'])},who)
            if delivery['to']:
                claim=gallery_deliveries.claim_delivery_send(state,delivery['id'])
                record(db,state,'gallery.delivery.sending',{'delivery_id':delivery['id']},who)
        if claim:
            receipts=[]
            # The immutable capability and sending claim survive every I/O outcome.
            # No workspace lock is held while the native mock service responds.
            for address in claim['to']:
                try:
                    confirmed=gallery_share_transport.send(SimpleNamespace(urllib=urllib,native_mail=native_mail),
                        {'to':[address],'subject':claim['subject'],'body':claim['body']},who)
                    receipts.append({'to':address,'mail':confirmed.get('mail')})
                except Exception:
                    # An acknowledgement may have failed after a native commit.
                    # Do not automatically retry or assert a message was not sent.
                    receipts.append({'to':address,'status':'uncertain','error':'MailHub did not confirm delivery. Check Sent before sending a new message.'})
            with LOCK,connection() as db:
                db.execute('BEGIN IMMEDIATE');latest=read_state(db)
                result=gallery_deliveries.complete_delivery_send(latest,claim['delivery_id'],receipts,claim_token=claim['claim_token'])
                record(db,latest,'gallery.delivery.completed',{'delivery_id':claim['delivery_id'],'send_status':result['delivery']['send_status']},who)
        return jsonify(ok=True,**result)
    except (gallery_deliveries.DeliveryError,gallery_delivery_files.DeliveryFileError) as error:
        return jsonify(error=str(error)),error.status_code


def selected_delivery_for_token(db,token):
    binding=gallery_delivery_files.lookup(db,token)
    if not binding:abort(404,'Download link not found')
    who,delivery_id=binding
    row=db.execute('SELECT state FROM workspaces WHERE identity=?',(who,)).fetchone()
    if not row:abort(404,'Download link not found')
    state=json.loads(row[0])
    delivery=next((d for d in state.get('gallery_deliveries',[]) if d.get('id')==delivery_id and d.get('status')=='ready'),None)
    if delivery is None:abort(404,'Download link not found')
    return state,delivery


@app.get('/client/downloads/<token>')
def selected_delivery_page(token):
    with LOCK,connection() as db:state,delivery=selected_delivery_for_token(db,token)
    brand=gallery_business.gallery_settings(state)['studio_name'] or state.get('studio_settings',{}).get('business_name') or 'Photography'
    return gallery_delivery_files.landing(delivery,brand,token),200,{'Content-Type':'text/html; charset=utf-8','Cache-Control':'private, no-store','Referrer-Policy':'no-referrer','X-Content-Type-Options':'nosniff','Content-Security-Policy':"default-src 'none'; style-src 'unsafe-inline'; img-src 'self'; base-uri 'none'; frame-ancestors 'none'"}


@app.get('/api/client/downloads/<token>/photos/<int:index>')
def selected_delivery_preview(token,index):
    with LOCK,connection() as db:_,delivery=selected_delivery_for_token(db,token)
    if delivery.get('delivery_type')!='quick_share':abort(404,'Photograph not found')
    try:content=gallery_delivery_files.preview(delivery,index,DATA)
    except gallery_delivery_files.DeliveryFileError as error:return jsonify(error=str(error)),error.status_code
    response=send_file(io.BytesIO(content),mimetype='image/jpeg')
    response.headers.update({'Cache-Control':'private, no-store','Referrer-Policy':'no-referrer','X-Content-Type-Options':'nosniff'})
    return response


@app.get('/api/client/downloads/<token>/archive')
def selected_delivery_archive(token):
    with LOCK,connection() as db:_,delivery=selected_delivery_for_token(db,token)
    if not delivery.get('download_enabled',True):abort(403,'Downloads are disabled for this shared link')
    try:output=gallery_delivery_files.archive(delivery,DATA)
    except gallery_delivery_files.DeliveryFileError as error:return jsonify(error=str(error)),error.status_code
    response=send_file(output,mimetype='application/zip',as_attachment=True,download_name='selected-photographs.zip')
    response.call_on_close(output.close)
    response.headers.update({'Cache-Control':'private, no-store','Referrer-Policy':'no-referrer','X-Content-Type-Options':'nosniff'})
    return response


@app.get('/api/galleries/<gallery_id>/qr')
def gallery_qr(gallery_id):
    import qrcode
    state=read_state();gallery=entity(state,'galleries',gallery_id)
    if gallery.get('deleted'):abort(404,'Collection not found')
    url=gallery_public_origin()+'/client/gallery/'+gallery_id
    output=io.BytesIO();qrcode.make(url).save(output,format='PNG');output.seek(0)
    return send_file(output,mimetype='image/png',as_attachment=bool(request.args.get('download')),download_name=gallery_id+'-QR.png')



def synchronize_native_threads(state):
    """Fetch MailHub outside the workspace lock and any writer transaction."""
    origin = studio_mailhub.configured_origin()
    if not origin or not app.config.get('STUDIO_NATIVE_THREAD_SYNC', not app.testing):
        return state
    try:
        query=urllib.request.Request((origin+'/api/mail/state'),headers={'Cookie':'user_id='+identity()})
        with urllib.request.urlopen(query,timeout=3) as response:envelope=json.load(response)
        if not isinstance(envelope,dict) or envelope.get('user_id')!=identity():
            raise ValueError('Native mailbox workspace does not match Studio workspace')
        native=envelope.get('mail',{})
        with LOCK,connection() as db:
            db.execute('BEGIN IMMEDIATE');latest=read_state(db)
            before=copy.deepcopy(latest.get('messages',[]))
            sync=studio_thread_sync.sync_workspace_threads(latest,native,
                workspace_identity=identity(),native_workspace_identity=envelope['user_id'])
            if latest.get('messages',[])!=before:
                record(db,latest,'studio.inbox.thread_sync',{'new_messages':sync['added'],
                    'scope_verified':sync['scope_verified'],
                    'new_threads_without_business_assignment':sync['new_threads_without_business_assignment'],
                    'skipped_by_reason':sync['skipped_by_reason']})
            return latest
    except (OSError,ValueError,KeyError):
        app.logger.exception('Native conversation sync failed for workspace %s',identity())
        return state


def complete_mail_action(before,changed,kind,payload,who,receipts,uncertain=False,*,guards=None,claims=None):
    committed=True if receipts else None if uncertain else False
    with LOCK,connection() as db:
        db.execute('BEGIN IMMEDIATE')
        row=db.execute('SELECT state FROM workspaces WHERE identity=?',(who,)).fetchone()
        if row is None:raise studio_delivery.ConcurrentDeliveryEdit('Workspace was removed during delivery')
        latest=json.loads(row[0])
        try:
            for (collection,identifier),expected in (guards or {}).items():
                actual=next((row for row in latest.get(collection,[]) if row['id']==identifier),None)
                if actual!=expected:
                    raise studio_delivery.ConcurrentDeliveryEdit('Delivery source changed at '+collection+'.'+identifier)
            merged=studio_delivery.merge_changes(before,changed,latest)
        except studio_delivery.ConcurrentDeliveryEdit:
            for (collection,identifier),pending_id in (claims or {}).items():
                target=next((row for row in latest.get(collection,[]) if row['id']==identifier),None)
                if target and target.get('delivery_pending_id')==pending_id:
                    target['delivery_status']='delivered_conflict' if committed is True else 'unknown' if committed is None else 'conflict'
            record(db,latest,'mail.completion.conflict',{'action':kind,'mail_committed':committed,
                'mail_ids':[r.get('sent_message',{}).get('id') or r.get('email_id') for r in receipts]},who)
            raise
        record(db,merged,kind,payload,who)


def run_mail_action(state,kind,payload,operation,*,who=None,transport=None,targets=()):
    """Prepare durably, deliver unlocked, then complete against current entities."""
    studio_mailhub.require_origin()
    who=who or identity();initial=copy.deepcopy(state);before=copy.deepcopy(state)
    receipts=[];attempted=False;claims={}
    def find(source,collection,identifier):
        return next((row for row in source.get(collection,[]) if row['id']==identifier),None)
    guards={key:copy.deepcopy(find(before,*key)) for key in targets}
    def sender(*args,**kwargs):
        nonlocal attempted
        attempted=True
        receipt=(transport or native_mail)(*args,**kwargs)
        receipts.append(copy.deepcopy(receipt));return receipt
    def persist(changed):
        nonlocal before
        for collection in ('documents','quotes','invoices'):
            for row in changed.get(collection,[]):
                old=find(before,collection,row['id'])
                if row.get('delivery_pending_id') and row.get('delivery_pending_id')!=(old or {}).get('delivery_pending_id'):
                    key=(collection,row['id']);guards[key]=copy.deepcopy(old);claims[key]=row['delivery_pending_id']
                    for source,identifier in [('clients',row.get('client_id')),('projects',row.get('project_id'))]:
                        dependency=find(before,source,identifier)
                        if dependency is not None:guards[(source,identifier)]=copy.deepcopy(dependency)
        complete_mail_action(before,changed,kind+'.dispatch',{},who,receipts,attempted,guards=guards,claims=claims)
        before=copy.deepcopy(changed)
        for key in guards:guards[key]=copy.deepcopy(find(changed,*key))
    try:
        result=operation(state,sender,persist)
        for collection,identifier in claims:
            row=find(state,collection,identifier)
            if row:
                row.pop('delivery_status',None);row.pop('delivery_pending_id',None)
        complete_mail_action(before,state,kind,payload,who,receipts,attempted,guards=guards,claims=claims)
        return jsonify(ok=True,**result)
    except studio_delivery.ConcurrentDeliveryEdit as error:
        return jsonify(error=str(error)+'. Inspect MailHub before repeating this action.',
            mail_committed=True if receipts else None if attempted else False),409
    except (studio_business.StudioError,gallery_sharing.SharingError,gallery_marketing.MarketingError,studio_contact_forms.ContactFormError,gallery_clients.ClientGalleryError) as error:
        details=dict(getattr(error,'details',{}));known=details.pop('mail_committed',None)
        cause=error
        while cause.__cause__ is not None:cause=cause.__cause__
        rejected=known is False or isinstance(cause,urllib.error.HTTPError) and 400<=cause.code<500
        uncertain=attempted and not rejected
        for collection,identifier in claims:
            row=find(state,collection,identifier)
            if row:row['delivery_status']='delivered_conflict' if receipts else 'failed' if rejected else 'unknown'
        try:complete_mail_action(before,state,kind+'.delivery_error',{},who,receipts,uncertain,guards=guards,claims=claims)
        except studio_delivery.ConcurrentDeliveryEdit as conflict:
            return jsonify(error=str(conflict)+'. Inspect MailHub before repeating this action.',
                mail_committed=True if receipts else None if uncertain else False),409
        return jsonify(error=str(error),mail_committed=True if receipts else None if uncertain else False,**details),error.status_code


def business_action(state,kind,payload,*,db=None,sender=None,prepare=None):
    if prepare is not None and kind in {'contract.send','questionnaire.send','quote.send','invoice.send'}:
        target=payload.get(kind.split('.')[0]+'_id')
        row=entity(state,'invoices',target) if kind=='invoice.send' else studio_business.document(state,target)
        if row.get('delivery_status') in {'sending','unknown','delivered_conflict'}:
            raise studio_business.StudioError('A previous delivery is unresolved. Inspect MailHub before sending again.',409)
    invitations={}
    def invited_url(raw_url):
        if raw_url in invitations:return invitations[raw_url]
        match=re.fullmatch(r'/client/(documents|invoices)/([A-Za-z0-9_-]+)',raw_url)
        if not match:return raw_url
        family,target_id=match.groups()
        if family=='documents':
            target=studio_business.document(copy.deepcopy(state),target_id);client_id=target['client_id'];public_kind='document'
        else:
            target=entity(state,'invoices',target_id)
            owner,_=studio_business.assigned(copy.deepcopy(state),{},target);client_id=owner['id'];public_kind='invoice'
        token=secrets.token_urlsafe(32)
        values=(hashlib.sha256(token.encode()).hexdigest(),identity(),public_kind,target_id,client_id,now())
        if db is None:
            with LOCK,connection() as invitation_db:
                invitation_db.execute('INSERT INTO client_invitations VALUES (?,?,?,?,?,?)',values)
        else:db.execute('INSERT INTO client_invitations VALUES (?,?,?,?,?,?)',values)
        path='/client/studio/'+('documents/' if public_kind=='document' else 'invoices/')+target_id+'?token='+token
        path=studio_mail_links.absolute(path,studio_mail_links.origin(request.host_url,app.config.get('PUBLIC_CLIENT_ORIGIN') or os.environ.get('STUDIO_PUBLIC_ORIGIN'),app.config.get('TRUSTED_CLIENT_ORIGINS',())))
        invitations[raw_url]=path;return path
    def send_studio_mail(message):
        message=copy.deepcopy(message)
        for raw in re.findall(r'/client/(?:documents|invoices)/[A-Za-z0-9_-]+',message['body']):
            message['body']=message['body'].replace(raw,invited_url(raw))
        if kind in ['contract.send','questionnaire.send','invoice.send','quote.send']:
            family='invoices' if kind=='invoice.send' else 'documents'
            target=payload.get('invoice_id' if family=='invoices' else kind.split('.')[0]+'_id')
            if target:
                url=invited_url('/client/'+family+'/'+target)
                if url not in message['body']:message['body']+='\n\n'+url
        if prepare is not None and kind in {'contract.send','questionnaire.send','quote.send','invoice.send'}:
            family='invoices' if kind=='invoice.send' else 'documents'
            target=payload.get(kind.split('.')[0]+'_id')
            row=entity(state,'invoices',target) if family=='invoices' else studio_business.document(state,target)
            if row.get('delivery_status') in {'sending','unknown','delivered_conflict'}:
                raise studio_business.StudioError('A previous delivery is unresolved. Inspect MailHub before sending again.',409)
            row.update(delivery_status='sending',delivery_pending_id=uuid.uuid4().hex)
            prepare(state)
        return (sender or native_mail)(message)
    result=studio_business.handle(state,kind,payload,send_mail=send_studio_mail)
    if result.get('client_url'):result['client_url']=invited_url(result['client_url'])
    if result.get('session_type'):result['session_type']['booking_url']='/book/'+result['session_type']['id']+'?studio='+identity()
    return result


def marketing_mail_action(state,kind,payload,sender,*,claim=None):
    sent_cache=[None]
    def find_sent(delivery_key,recipient):
        if sent_cache[0] is None:
            query=urllib.request.Request((studio_mailhub.require_origin()+'/api/mail/state'),headers={'Cookie':'user_id='+identity()})
            with urllib.request.urlopen(query,timeout=15) as response:sent_cache[0]=json.load(response)
        return sent_cache[0]
    def send(message):
        delivered=sender(message);sent_cache[0]=None;return delivered
    def unsubscribe(address):
        with LOCK,connection() as db:return marketing_unsubscribe_url(db,address)
    if claim is not None:
        return gallery_marketing.dispatch_campaign(state,claim['id'],claim_token=claim['claim_token'],send_mail=send,find_sent=find_sent,
            collection_url=lambda gid:gallery_public_origin()+'/client/gallery/'+gid,unsubscribe_url=unsubscribe)
    return gallery_marketing.handle(state,kind,payload,send_mail=send,find_sent=find_sent,
        collection_url=lambda gid:gallery_public_origin()+'/client/gallery/'+gid,unsubscribe_url=unsubscribe)



def send_campaign_action(payload):
    studio_mailhub.require_origin()
    try:
        with LOCK,connection() as db:
            db.execute('BEGIN IMMEDIATE');state=read_state(db)
            claim=gallery_marketing.claim_campaign_send(state,payload,
                unsubscribe_url=lambda address:marketing_unsubscribe_url(db,address))
            record(db,state,'marketing.campaign.claim',{'campaign_id':claim['id']})
    except gallery_marketing.MarketingError as error:
        return jsonify(error=str(error)),error.status_code
    try:
        delivery=marketing_mail_action(state,'marketing.campaign.send',payload,native_mail,claim=claim)
    except (OSError,ValueError,RuntimeError) as error:
        # Native history reconciliation happens before this dispatch sends any
        # recipients. Sender failures are represented in the domain ledger.
        app.logger.exception('Campaign preflight failed for workspace %s',identity())
        with LOCK,connection() as db:
            db.execute('BEGIN IMMEDIATE');latest=read_state(db)
            target=next((row for row in latest.get('marketing',{}).get('campaigns',[]) if row['id']==claim['id']),None)
            if target and target.get('claim_token')==claim['claim_token']:
                target.update(status='failed',last_error='Native delivery history is unavailable')
                record(db,latest,'marketing.campaign.preflight_failed',{'campaign_id':claim['id']})
        return jsonify(error='Native delivery history is unavailable; no new mail was sent.',mail_committed=False),502
    with LOCK,connection() as db:
        db.execute('BEGIN IMMEDIATE');latest=read_state(db)
        try:result=gallery_marketing.complete_campaign(latest,claim['id'],delivery,claim_token=claim['claim_token'])
        except gallery_marketing.MarketingError as error:
            summary=delivery.get('send_summary',{})
            committed=True if summary.get('sent') else None if summary.get('unknown') else False
            record(db,latest,'marketing.campaign.completion_conflict',{'campaign_id':claim['id'],'mail_committed':committed})
            return jsonify(error=str(error)+'. Inspect MailHub before repeating this campaign.',mail_committed=committed),409
        record(db,latest,'marketing.campaign.send',{'campaign_id':claim['id']})
    return jsonify(ok=True,**result)


def is_business_mail(kind,payload):
    return kind in {'message.send','invoice.receipt.send'} or (
        kind in {'contract.send','questionnaire.send','invoice.send','quote.send'} and payload.get('mode','link')=='email') or (
        kind in {'invoice.void','quote.cancel'} and payload.get('notify') is True)


@app.post('/api/action')
def action():
    payload = request.get_json(silent=True) or {}
    kind = payload.get('type')
    result = {}
    if kind == 'gallery.delivery.create':
        return create_owner_gallery_delivery(payload)
    if is_business_mail(kind,payload):
        return run_mail_action(read_state(),kind,payload,
            lambda state,sender,persist:business_action(state,kind,payload,sender=sender,prepare=persist))
    if kind=='marketing.campaign.send':
        return send_campaign_action(payload)
    if kind=='marketing.campaign.send_test':
        return run_mail_action(read_state(),kind,payload,
            lambda state,sender,persist:marketing_mail_action(state,kind,payload,sender))
    if kind=='gallery.share':
        return run_mail_action(read_state(),kind,payload,
            lambda state,sender,persist:gallery_sharing.handle(state,kind,payload,
                send_mail=lambda message,idempotency_key=None:gallery_share_transport.send(SimpleNamespace(urllib=urllib,native_mail=sender),message,identity()),
                client_url=gallery_public_origin()+'/client/gallery/'+str(payload.get('gallery_id','')),persist=persist))
    with LOCK, connection() as db:
        db.execute('BEGIN IMMEDIATE')
        state = read_state(db)
        if kind in studio_contact_forms.SUPPORTED:
            try:result=studio_contact_forms.handle(state,kind,payload)
            except studio_contact_forms.ContactFormError as error:return jsonify(error=str(error)),error.status_code
            if result.get('form',{}).get('status')=='published':result['client_url']=studio_mail_links.origin(request.host_url,app.config.get('PUBLIC_CLIENT_ORIGIN') or os.environ.get('STUDIO_PUBLIC_ORIGIN'),app.config.get('TRUSTED_CLIENT_ORIGINS',()))+'/contact/'+result['form']['public_id']
        elif kind in studio_business.SUPPORTED:
            try:result=business_action(state,kind,payload,db=db)
            except studio_business.StudioError as error:return jsonify(error=error.message,**error.details),error.status_code
        elif kind=='asset.client_privacy':
            asset=entity(state,'assets',payload.get('asset_id'))
            if not isinstance(payload.get('private'),bool): abort(400,'Private must be true or false')
            asset['client_private']=payload['private']
        elif kind=='gallery.link':
            gallery=entity(state,'galleries',payload.get('gallery_id'));pid=payload.get('project_id')
            if pid: entity(state,'projects',pid)
            gallery['project_id']=pid;gallery['updated_at']=now()
            for asset in state.get('assets',[]):
                if asset.get('gallery_id')==gallery['id']: asset['project_id']=pid
        elif kind=='gallery.delivery.update':
            try:result=gallery_deliveries.update_delivery(state,payload)
            except gallery_deliveries.DeliveryError as error:return jsonify(error=str(error)),error.status_code
        elif kind=='gallery.favorite.copy':
            creation_keys(payload,['gallery_id','list_id','mode','name'])
            gallery=entity(state,'galleries',payload.get('gallery_id'))
            row=next((r for r in state.get('gallery_favorite_lists',[]) if r['id']==payload.get('list_id') and r['gallery_id']==gallery['id']),None)
            if row is None:abort(404,'Favorite list not found')
            photos=gallery_business.photo_members(state,gallery['id'],row.get('asset_ids'))
            mode=payload.get('mode');name=creation_text(payload.get('name'),'Destination name',True,120)
            if mode not in {'set','collection'}:abort(400,'Choose a new set or collection')
            if mode=='set':
                destination=gallery;target_set={'id':uuid.uuid4().hex,'name':name,'description':''};gallery.setdefault('sets',[]).append(target_set)
            else:
                destination=create_business_object(state,'gallery.create',{'title':name,'privacy':'private'})['gallery'];target_set=destination['sets'][0]
            result=gallery_business.handle(state,'gallery.assets.copy',{'gallery_id':gallery['id'],'asset_ids':[p['id'] for p in photos],'destination_gallery_id':destination['id'],'set_id':target_set['id']})
            result.update(gallery=destination,set=target_set,list_id=row['id'])
        elif kind in gallery_business.SUPPORTED:
            result=gallery_business.handle(state,kind,payload)
        elif kind in watermarks.SUPPORTED:
            result=watermarks.handle(state,kind,payload)
        elif kind in gallery_marketing.SUPPORTED:
            try:result=gallery_marketing.handle(state,kind,payload,
                collection_url=lambda gid:gallery_public_origin()+'/client/gallery/'+gid,
                unsubscribe_url=lambda address:marketing_unsubscribe_url(db,address))
            except gallery_marketing.MarketingError as error:return jsonify(error=str(error)),error.status_code
            if kind=='marketing.campaign.schedule':
                target=next(c for c in state['marketing']['campaigns'] if c['id']==payload['campaign_id']);target['delivery_origin']=gallery_public_origin()
        elif kind in gallery_sharing.SUPPORTED:
            client_url=gallery_public_origin()+'/client/gallery/'+str(payload.get('gallery_id',''))
            try:
                result=gallery_sharing.handle(state,kind,payload,client_url=client_url)
            except gallery_sharing.SharingError as error:return jsonify(error=str(error)),error.status_code
        elif kind in ['client.create','project.create','invoice.create','gallery.create']:
            result=create_business_object(state,kind,payload)
        elif kind in ['invoice.update','invoice.send']:
            creation_keys(payload,['invoice_id','currency','scope','items','due_date','notes','terms'] if kind=='invoice.update' else ['invoice_id'])
            invoice=entity(state,'invoices',payload.get('invoice_id'))
            if kind=='invoice.update':
                if invoice.get('status')!='draft' or invoice.get('paid',0) or invoice.get('payments'): abort(409,'Only an unpaid draft invoice can be edited')
                invoice.update(invoice_fields(payload),updated_at=now());result={'invoice':invoice}
            else:
                if invoice['paid']>=invoice['total']: abort(409,'This invoice is already paid')
                invoice.update(status='sent' if not invoice['paid'] else 'partial',sent_at=now());result={'invoice':invoice}
        elif kind == 'project.update':
            project = entity(state,'projects',payload['project_id'])
            allowed_patch(project,payload.get('changes'),['name','client_name','package','status','stage','notes','date','venue_ids','client_email'])
        elif kind == 'invoice.record_payment':
            invoice = entity(state,'invoices',payload['invoice_id'])
            if invoice.get('status')=='draft': abort(409,'Send this invoice before recording a payment')
            amount = payload.get('amount')
            if not isinstance(amount,(int,float)) or amount <= 0 or amount > invoice['total']-invoice['paid']+.001:
                abort(400,'Payment must be positive and cannot exceed the balance')
            if not payload.get('reference'):
                abort(400,'A payment reference is required')
            invoice.setdefault('payments',[]).append({'id':uuid.uuid4().hex,'amount':amount,'status':'cleared','method':payload.get('method','manual'),'reference':payload['reference'],'at':now(),'recorded_by':'studio'})
            invoice['paid'] = round(invoice['paid']+amount,2)
            invoice['status'] = 'paid' if invoice['paid'] >= invoice['total'] else 'partial'
        elif kind == 'questionnaire.update':
            project = entity(state,'projects',payload['project_id'])
            if not isinstance(payload.get('fields'),dict): abort(400,'Questionnaire fields required')
            project['questionnaire']['fields'].update(payload['fields'])
        elif kind == 'contract.send':
            project = entity(state,'projects',payload['project_id'])
            if project['contract']['status']=='signed': abort(409,'The contract is already signed')
            project['contract'].update(status='sent',sent_at=now())
        elif kind == 'message.send':
            entity(state,'projects',payload['project_id'])
            if not payload.get('body','').strip(): abort(400,'Message cannot be empty')
            state['messages'].append({'id':uuid.uuid4().hex,'project_id':payload['project_id'],'sender':state.get('workspace',{}).get('name','Lumen Studios'),'subject':payload.get('subject',''),'body':payload['body'],'created_at':now(),'kind':'outgoing'})
        elif kind == 'event.save':
            project = entity(state,'projects',payload['project_id'])
            start,end = payload.get('start'),payload.get('end')
            try:
                if dt.datetime.fromisoformat(end) <= dt.datetime.fromisoformat(start): raise ValueError()
            except (TypeError,ValueError): abort(400,'A valid start and later end are required')
            event = entity(state,'events',payload['event_id']) if payload.get('event_id') else {'id':uuid.uuid4().hex,'project_id':project['id'],'type':'shoot'}
            if event['project_id']!=project['id']: abort(400,'Appointment belongs to another project')
            venue = payload.get('venue_id')
            if venue: entity(state,'venues',venue)
            allowed_patch(event,{k:payload[k] for k in ['title','start','end','venue_id','notes','person_id'] if k in payload},['title','start','end','venue_id','notes','person_id'])
            if not payload.get('event_id'): state['events'].append(event)
        elif kind in ['gallery.update','gallery.publish','gallery.unpublish','gallery.set.create']:
            gallery = entity(state,'galleries',payload['gallery_id'])
            if kind == 'gallery.update':
                update_gallery(state,gallery,payload.get('changes'))
            elif kind == 'gallery.publish':
                if not gallery_expiry.allows_publish(gallery,state,dt.datetime.now(dt.timezone.utc)): abort(409,'Remove or change the past auto expiry date before publishing')
                if gallery.get('privacy')=='password' and not gallery.get('password'):
                    abort(400,'Set a collection password before publishing')
                gallery.update(status='published',published_at=now())
            elif kind == 'gallery.unpublish': gallery['status']='draft'
            elif kind == 'gallery.set.create':
                name=creation_text(payload.get('name'),'Photo set',True,100)
                description=creation_text(payload.get('description'),'Photo set description',False,2000,True)
                item={'id':uuid.uuid4().hex,'name':name,'description':description};gallery.setdefault('sets',[]).append(item);result['set']=item
        elif kind in ['asset.select','asset.comment','asset.privacy']:
            asset=entity(state,'assets',payload['asset_id'])
            if kind=='asset.select': asset['selected']=bool(payload.get('selected'))
            elif kind=='asset.privacy': asset['private']=bool(payload.get('private'))
            else:
                if not payload.get('body','').strip(): abort(400,'Comment cannot be empty')
                comment_body=creation_text(payload.get('body'),'Comment',True,4000,True)
                previous=asset.get('comments',[])
                reply_to=next((c for c in reversed(previous) if c.get('author')!='Studio'),{})
                asset.setdefault('comments',[]).append({'id':uuid.uuid4().hex,'body':comment_body,'author':'Studio','at':now(),
                    'visibility':reply_to.get('visibility','client'),'visitor_email':reply_to.get('visitor_email',''),
                    'visitor_id':reply_to.get('visitor_id'),'reply_to_id':reply_to.get('id')})
        elif kind in ['client.favorite','client.comment']:
            abort(410,'Use the registered client gallery selection workflow')
        else:
            abort(400,'Unknown business action')
        record(db,state,kind,payload)
    return jsonify(ok=True,**result)


@app.post('/api/upload')
def upload():
    project_id=request.form.get('project_id') or None
    gallery_id=request.form.get('gallery_id') or None
    set_id=request.form.get('set_id') or None
    duplicate_mode=request.form.get('duplicate_mode','keep')
    if duplicate_mode not in ['keep','skip','replace']: abort(400,'Choose a duplicate photo action')
    files=request.files.getlist('files') or request.files.getlist('file')
    if not files: abort(400,'Choose image files')
    added=[];skipped=[];created=[];committed=False
    try:
        with LOCK, connection() as db:
            db.execute('BEGIN IMMEDIATE');state=read_state(db)
            gallery=None
            if gallery_id:
                gallery=entity(state,'galleries',gallery_id)
                if project_id and gallery.get('project_id')!=project_id: abort(400,'Wrong project gallery')
                project_id=gallery.get('project_id')
                if not set_id and gallery.get('sets'): set_id=gallery['sets'][0]['id']
                if set_id and set_id not in {x['id'] for x in gallery.get('sets',[])}: abort(400,'Photo set belongs to another collection')
            elif set_id: abort(400,'Choose a gallery for this photo set')
            if project_id: entity(state,'projects',project_id)
            if not gallery_id and not project_id: abort(400,'Choose a collection or project')
            for file in files:
                filename=Path(file.filename or '').name
                if not filename or len(filename)>255: abort(400,'Choose a photo with a valid filename')
                previous=[x for x in state['assets'] if x.get('gallery_id')==gallery_id and x.get('project_id')==project_id and x['filename']==filename and not x.get('deleted')]
                if previous and duplicate_mode=='skip': skipped.append(filename);continue
                try:
                    im=Image.open(file.stream);im.verify();file.stream.seek(0);im=Image.open(file.stream)
                    preview=ImageOps.exif_transpose(im).convert('RGB');width,height=preview.size
                    exif=im.getexif();capture=str(exif.get(36867,exif.get(306,'')));camera=str(exif.get(272,''));colour=gallery_metadata.colour_metadata(im)
                except Exception: abort(400,'Only decodable photograph files are accepted')
                aid=uuid.uuid4().hex;ext='.png' if im.format=='PNG' else '.jpg'
                relative=f'uploads/{identity()}/{aid}{ext}';target=DATA/relative;target.parent.mkdir(parents=True,exist_ok=True);created.append(target)
                if im.format in ['JPEG','PNG']: file.stream.seek(0);file.save(target)
                else: preview.save(target,quality=95)
                thumb_relative=f'previews/{identity()}/{aid}.jpg';thumb=DATA/thumb_relative;thumb.parent.mkdir(parents=True,exist_ok=True);created.append(thumb)
                preview.thumbnail((1000,1000));preview.save(thumb,quality=85)
                asset={'id':aid,'project_id':project_id,'filename':filename,'path':relative,'url':'/media/'+relative,'thumbnail':'/media/'+thumb_relative,'thumbnail_path':thumb_relative,'width':width,'height':height,'bytes':target.stat().st_size,'file_size':target.stat().st_size,'capture_date':capture,'camera':camera,**colour,'version':(max([x.get('version',1) for x in previous]+[0])+1 if duplicate_mode=='replace' else 1),'role':'final','gallery_id':gallery_id,'set_id':set_id,'selected':False,'favorite':False,'private':False,'comments':[],'uploaded_at':now(),'sha256':hashlib.sha256(target.read_bytes()).hexdigest()}
                if gallery: asset['watermark_snapshot']=watermarks.for_upload(state,gallery)
                if previous and duplicate_mode=='replace':
                    existing=max(previous,key=lambda x:x.get('version',1))
                    # Replacing the pixels must preserve the photo's client annotations and links.
                    for key in ['id','set_id','private','selected','favorite','starred','comments']:
                        if key in existing: asset[key]=copy.deepcopy(existing[key])
                    # Retain the previous actual media/version instead of losing
                    # the only record of the customer's original photograph.
                    # The old file stays immutable; later replacements append.
                    history=copy.deepcopy(existing.get('version_history',[]))
                    if not isinstance(history,list): abort(409,'Photo version history is invalid')
                    snapshot=copy.deepcopy({k:v for k,v in existing.items() if k!='version_history'})
                    history.append(snapshot)
                    asset['version_history']=history
                    asset['replaced_at']=now();existing.update(asset);asset=existing
                else: state['assets'].append(asset)
                added.append(asset)
            record(db,state,'asset.upload',{'project_id':project_id,'gallery_id':gallery_id,'asset_ids':[x['id'] for x in added],'filenames':[x['filename'] for x in added],'duplicate_mode':duplicate_mode,'skipped':skipped})
            committed=True
    finally:
        if not committed:
            for path in created: path.unlink(missing_ok=True)
    return jsonify(ok=True,assets=added,skipped=skipped)


def selected_download_width(gallery):
    size=request.args.get('size','original')
    choices=gallery.get('download_sizes',['original','2048'])
    if size not in choices: abort(403,'This download size is not enabled')
    sizes={'original':None,'high_resolution':3600,'web_size':2048,'3600':3600,'2048':2048,'1024':1024,'640':640}
    if size not in sizes: abort(400,'Unknown download size')
    return sizes[size]


def web_download_bytes(state,gallery,asset,width):
    with Image.open(media_path(asset)) as source:
        image=ImageOps.exif_transpose(source).convert('RGB')
        image.thumbnail((width,width))
        settings=gallery_business.gallery_settings(state)
        if settings.get('watermark_web_downloads') or settings.get('apply_watermark_to_web_downloads'):
            image=watermarks.apply(image,watermarks.for_asset(state,gallery,asset))
        output=io.BytesIO();image.save(output,format='JPEG',quality=92)
        return output.getvalue()


def require_download_pin(gallery):
    pin=gallery.get('download_pin','')
    supplied=request.headers.get('X-Download-Pin',request.args.get('pin',''))
    if pin and not secrets.compare_digest(pin,supplied): abort(403,'Download PIN required')


@app.get('/api/client/galleries/<gallery_id>/download')
def client_collection_download(gallery_id):
    """Download visible originals, preserving each photo set and original bytes."""
    import tempfile
    import zipfile

    state = read_state()
    gallery = client_gallery(state, gallery_id)
    options=visitor_options(gallery)
    try:
        checked=gallery_clients.check_download(state,gallery_id,**options,pin=request.headers.get('X-Download-Pin',request.args.get('pin','')),size=request.args.get('size'),email_address=request.args.get('email',''),set_id=request.args.get('set_id'),list_id=request.args.get('list_id'))
    except gallery_clients.ClientGalleryError as error: return jsonify(error=error.message,**error.details),error.status_code
    download_width=checked['width'];photos=checked['assets']
    sets={item['id']:item.get('name',item['id']) for item in gallery.get('sets',[])}
    if not photos:
        abort(409, 'The collection has no downloadable photographs')
    paths = [(asset, media_path(asset)) for asset in photos]
    if any(not path.is_file() for _, path in paths):
        abort(409, 'A collection photograph is unavailable')
    output = tempfile.SpooledTemporaryFile(max_size=16 * 1024 * 1024, mode='w+b')
    used = set()
    try:
        with zipfile.ZipFile(output, 'w', compression=zipfile.ZIP_STORED) as archive:
            for asset, path in paths:
                try:
                    _, member = gallery_clients.collection_zip_member(
                        asset, path, sets, used, web_jpeg=bool(download_width)
                    )
                except gallery_clients.ClientGalleryError as error:
                    abort(error.status_code, error.message)
                if download_width: archive.writestr(member,web_download_bytes(state,gallery,asset,download_width))
                else: archive.write(path, arcname=member)
        output.seek(0)
        response = send_file(output, mimetype='application/zip', as_attachment=True,
                             download_name=gallery_id + '-photographs.zip')
        with LOCK,connection() as db:
            latest=read_state(db);current=client_gallery(latest,gallery_id)
            try:
                fresh=gallery_clients.check_download(latest,gallery_id,**visitor_options(current),pin=request.headers.get('X-Download-Pin',request.args.get('pin','')),size=request.args.get('size'),email_address=request.args.get('email',''),set_id=request.args.get('set_id'),list_id=request.args.get('list_id'))
            except gallery_clients.ClientGalleryError as error: abort(error.status_code,error.message)
            if {a['id'] for a in fresh['assets']}!={a['id'] for a in photos}: abort(409,'The collection changed while preparing the download. Please try again.')
            person=next((v for v in latest.get('gallery_visitors',[]) if v.get('id')==options['visitor_id'] and v.get('gallery_id')==gallery_id),{})
            event={'id':uuid.uuid4().hex,'gallery_id':gallery_id,'visitor_id':options['visitor_id'],'email':person.get('email',''),'asset_ids':[a['id'] for a in photos],'size':checked['size'],'kind':'gallery','at':now()}
            latest.setdefault('gallery_download_events',[]).append(event)
            record(db,latest,'client.download.collection',{'gallery_id':gallery_id,'count':len(photos),'size':checked['size'],'visitor_id':options['visitor_id']})
        response.headers['Cache-Control'] = 'private, no-store'
        return response
    except Exception:
        output.close()
        raise


@app.get('/api/client/galleries/<gallery_id>/photos/<asset_id>/<variant>')
def client_photo(gallery_id,asset_id,variant):
    with LOCK,connection() as db:
        state=read_state(db);gallery=client_gallery(state,gallery_id);options=visitor_options(gallery)
        if variant=='download':
            values={**options,'asset_id':asset_id,'collection':False,'pin':request.headers.get('X-Download-Pin',request.args.get('pin','')),'size':request.args.get('size'),'email_address':request.args.get('email',''),'list_id':request.args.get('list_id')}
            try: checked=gallery_clients.check_download(state,gallery_id,**values)
            except gallery_clients.ClientGalleryError as error: return jsonify(error=error.message,**error.details),error.status_code
            asset=checked['assets'][0];width=checked['width'];path=media_path(asset)
            if not path.is_file(): abort(409,'Photograph is unavailable')
            if width:
                response=send_file(io.BytesIO(web_download_bytes(state,gallery,asset,width)),mimetype='image/jpeg',as_attachment=True,download_name=Path(asset['filename']).stem+'.jpg')
            else: response=send_file(path,as_attachment=True,download_name=asset['filename'])
            try: gallery_clients.record_download(state,gallery_id,[asset_id],**{k:v for k,v in values.items() if k not in ['asset_id','collection']})
            except gallery_clients.ClientGalleryError as error: return jsonify(error=error.message),error.status_code
            person=next((v for v in state.get('gallery_visitors',[]) if v.get('id')==options['visitor_id'] and v.get('gallery_id')==gallery_id),{})
            state.setdefault('gallery_download_events',[]).append({'id':uuid.uuid4().hex,'gallery_id':gallery_id,'visitor_id':options['visitor_id'],'email':person.get('email','') if checked['settings']['email_tracking'] else '', 'asset_ids':[asset_id],'size':checked['size'],'kind':'single','at':now()})
            record(db,state,'client.download',{'gallery_id':gallery_id,'asset_id':asset_id,'size':checked['size'],'visitor_id':options['visitor_id']})
            response.headers['Cache-Control']='private, no-store';return response
        if variant!='preview': abort(404,'Unknown image variant')
        visible=gallery_clients.visible_assets(state,gallery_id,**options);asset=next((x for x in visible if x['id']==asset_id),None)
        if not asset: abort(404,'Photo unavailable')
        image=ImageOps.exif_transpose(Image.open(media_path(asset))).convert('RGB');image.thumbnail((1600,1600))
        image=watermarks.apply(image,watermarks.for_asset(state,gallery,asset))
        out=io.BytesIO();image.save(out,format='JPEG',quality=85);out.seek(0)
        response=send_file(out,mimetype='image/jpeg');response.headers['Cache-Control']='private, no-store';return response


ASSET_MEDIA_FIELDS=('path','thumbnail_path','preview_path','url','thumbnail','preview_url')


def registered_media_names(item):
    names=set()
    if not isinstance(item,dict):return names
    for key in ASSET_MEDIA_FIELDS:
        value=item.get(key)
        if not isinstance(value,str):continue
        if value.startswith('/media/'):value=value[len('/media/'):]
        elif value.startswith('/') or urllib.parse.urlsplit(value).scheme:continue
        if value and not urllib.parse.urlsplit(value).query and not urllib.parse.urlsplit(value).fragment:names.add(value)
    return names


def explicit_owner_media_state():
    # Raw media has no anonymous/default identity and must not create workspaces
    # or consume inbound events as a side effect of a guessed file URL.
    who=request.cookies.get('user_id','')
    if not re.fullmatch('[A-Za-z0-9_-]{1,64}',who) or not DB.is_file():abort(404)
    with sqlite3.connect(DB.as_uri()+'?mode=ro',uri=True,timeout=10) as db:
        row=db.execute('SELECT state FROM workspaces WHERE identity=?',(who,)).fetchone()
    if not row:abort(404)
    return json.loads(row[0])


@app.get('/media/<path:filename>')
def media(filename):
    state=explicit_owner_media_state()
    assets=state.get('assets',[])
    watermark_images=state.get('gallery_settings',{}).get('watermark_images',[])
    if not any(filename in registered_media_names(item) for item in [*assets,*watermark_images]):abort(404)
    response=send_file(public_media_file(filename),conditional=True)
    response.headers['Cache-Control']='private, no-store'
    response.headers['Vary']='Cookie'
    response.headers['X-Content-Type-Options']='nosniff'
    return response


@app.get('/api/source-credits')
def source_credits():
    # Distribution metadata, not an extra solver assignment.
    return jsonify(sources=json.loads((DATA/'source-credits.json').read_text()))


@app.get('/')
@app.get('/<path:path>')
def frontend(path=''):
    if path.startswith('api/'): abort(404)
    candidate=BUILD/path
    if path and candidate.is_file(): return send_from_directory(BUILD,path)
    return send_from_directory(BUILD,'index.html')


if __name__=='__main__':
    # Existing python app.py service enables transport explicitly. Imported
    # offline applications stay disabled unless a test opts in with mocks.
    app.config['OWNER_NOTIFICATION_AUTODELIVERY']=True
    gallery_share_worker.start(sys.modules[__name__])
    app.run(host=os.environ.get('HOST','127.0.0.1'),port=int(os.environ.get('PORT','8046')),threaded=True,request_handler=StudioRequestHandler)
