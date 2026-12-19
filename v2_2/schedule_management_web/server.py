"""Local creator-facing portfolio. Exposes inputs only, not reference solutions/scores."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
from pathlib import Path
from io import BytesIO
from zipfile import ZipFile,ZIP_DEFLATED
import json
if __package__:
    from .presentation import CALENDARS,BY_SLUG,display_error
else:
    from presentation import CALENDARS,BY_SLUG,display_error

ROOT=Path(__file__).resolve().parent

CLUBS=('Albion','Athletic','Borough','City','County','Docks','Dynamo','Forest',
       'Harriers','Heath','Lakeside','Locomotive','Mariners','Olympic','Rangers',
       'Rovers','Sporting','Town','United','Wanderers')

def make_server(board,port=0,*,bind="127.0.0.1",origin=None,operator=None):
    public_config={item['slug']:{**item,**{k:board.cases[key][k] for k in ('teams','slots','phased')}}
                   for key,item in sorted(CALENDARS.items(),key=lambda pair:pair[1]['slug'])}
    bundle=BytesIO()
    with ZipFile(bundle,'w',ZIP_DEFLATED) as z:
        for alias,key in sorted(BY_SLUG.items()):
            z.write(board.public/board.cases[key]['file'],alias+'.xml')
    bundle=bundle.getvalue()

    def display_row(row):
        result={**row}
        if result.get('case') in CALENDARS: result['case']=CALENDARS[result['case']]['slug']
        if result.get('error'):result['error']=display_error(result['error'])
        return result

    def status():
        with board.lock:
            best={CALENDARS[k]['slug']:display_row(v) for k,v in board.best.items()}
            last=sorted(board.submissions.values(),key=lambda v:v['elapsed'],reverse=True)[:45]
        import time
        return {'cases':public_config,'best':best,'activity':[display_row(r) for r in last],
                'feasible_count':sum(r['hard']==0 for r in best.values()),'elapsed':board.elapsed(),'limit':board.limit}

    def calendar(alias):
        import xml.etree.ElementTree as ET
        k=BY_SLUG[alias]
        with board.lock:
            latest=board.best.get(k)
        # This is the canonical retained receipt, not a filesystem path supplied by the client.
        matches=[]
        if latest:
            xml=ET.parse(board.receipts/k/(latest['sha256']+'.xml'))
            matches=[{'round':int(g.attrib['slot'])+1,'home':CLUBS[int(g.attrib['home'])],
                      'away':CLUBS[int(g.attrib['away'])]} for g in xml.findall('Games/ScheduledMatch')]
        return {**public_config[alias],'best':display_row(latest) if latest else None,'matches':matches,
                'clubs':list(CLUBS[:public_config[alias]['teams']])}

    def resource(path):
        fixed={'/':(ROOT/'index.html','text/html; charset=utf-8'),'/app.js':(ROOT/'app.js','application/javascript'),
               '/style.css':(ROOT/'style.css','text/css'),
               '/fonts/noto-sans-variable.ttf':(ROOT/'fonts/noto-sans-variable.ttf','font/ttf'),
               '/download/rules.pdf':(board.public/'original-rules.pdf','application/pdf')}
        rules = board.public / 'publication-rules.html'
        if path == '/publication-rules' and rules.is_file():
            return rules, 'text/html; charset=utf-8'
        if path in fixed:return fixed[path]
        if path.startswith('/instances/'):
            name=path[len('/instances/'):]
            if name in BY_SLUG:name=BY_SLUG[name]
            if name in board.cases:return board.public/board.cases[name]['file'],'application/xml'
        return None
    class Handler(BaseHTTPRequestHandler):
        def send(self,status,data,content='application/json; charset=utf-8',filename=None):
            if not isinstance(data,bytes):data=json.dumps(data).encode()
            self.send_response(status);self.send_header('Content-Type',content)
            self.send_header('Content-Length',str(len(data)));self.send_header('Cache-Control','no-store')
            self.send_header('X-Content-Type-Options','nosniff')
            if filename:self.send_header('Content-Disposition',f'attachment; filename="{filename}"')
            self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self'; style-src 'self'; frame-ancestors 'none'")
            self.end_headers();self.wfile.write(data)
        def log_message(self,*args):pass
        def local(self):
            host=self.headers.get('Host','')
            expected=origin or 'http://'+host
            return (expected.split('://',1)[-1]==host
                    and (origin is not None or host.split(':')[0] in {'localhost','127.0.0.1'})
                    and self.headers.get('Origin',expected)==expected)
        def do_GET(self):
            if self.path=='/_osworld/healthz':return self.send(200,{'status':'ready'})
            if not self.local():return self.send(403,{'error':'Local workbench only.'})
            path=urlsplit(self.path).path
            if path=='/api/status':return self.send(200,status())
            if path=='/download/instances.zip':return self.send(200,bundle,'application/zip','fixture-input-pack.zip')
            if path.startswith('/api/calendars/') and path.rsplit('/',1)[-1] in BY_SLUG:
                return self.send(200,calendar(path.rsplit('/',1)[-1]))
            entry=resource(path)
            if entry:
                f,content=entry
                alias=path.rsplit('/',1)[-1]
                filename=alias+'.xml' if alias in BY_SLUG else 'fixture-rules.pdf' if path=='/download/rules.pdf' else None
                return self.send(200,f.read_bytes(),content,filename)
            self.send(404,{'error':'Not found.'})
        def do_POST(self):
            if self.path in ('/_osworld/start','/_osworld/seal') and operator:
                return operator(self)
            if not self.local():return self.send(403,{'error':'Local workbench only.'})
            endpoints={'/api/batch-check':False,'/api/batch-submit':True}
            if self.path not in endpoints:return self.send(404,{'error':'Not found.'})
            try:
                if self.headers.get_content_type()!='application/json':raise ValueError('Expected JSON.')
                size=int(self.headers.get('Content-Length','0'))
                if not 0<size<=4_500_000:raise ValueError('Batch too large or empty.')
                body=json.loads(self.rfile.read(size))
                if not isinstance(body,dict):raise ValueError('Expected object with files array.')
                files=body.get('files')
                if not isinstance(files,list) or not 1<=len(files)<=45:raise ValueError('Send 1 to 45 XML documents.')
                ok=[];result=[None]*len(files)
                for i,item in enumerate(files):
                    if isinstance(item,dict) and 'id' in item and not isinstance(item['id'],str):
                        result[i]={'submitted':False,'error':'Optional instance ID must be a string.'}
                    elif isinstance(item,dict) and item.get('id') in BY_SLUG:
                        ok.append((i,{**item,'id':BY_SLUG[item['id']]}))
                    else:ok.append((i,item))
                if ok:
                    rows=board.batch([item for _,item in ok],submit=endpoints[self.path])
                    for (i,_),row in zip(ok,rows):result[i]=row
                self.send(200,{'results':[display_row(row) for row in result],**status()})
            except (ValueError,UnicodeError) as exc:self.send(400,{'error':str(exc)})
    return ThreadingHTTPServer((bind,port),Handler)
