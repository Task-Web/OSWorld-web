"""Studio Inbox attachment contracts; bytes remain in native identity-scoped MailHub."""
from __future__ import annotations
import copy
import json
import re
import secrets
import urllib.request
import urllib.error

import studio_mailhub

LIMIT=25*1024*1024
EXTENSIONS={'doc','docx','pdf','ppt','pptx','rtf','key','numbers','pages','xls','xlsx','csv','txt','html','htm','xml','bmp','gif','jpeg','jpg','png','svg','tiff','tif','psd','avi','mkv','mp4','mov','wmv','aac','mp3','ogg','wav','ics','zip','rar','tar'}
FIELDS={'id','name','size','type','url','filename'}
class AttachmentError(ValueError):
    def __init__(self,message,status_code=400):super().__init__(message);self.status_code=status_code

def upload(files,identity,*,open_request=None):
    if not files:raise AttachmentError('Choose at least one file')
    blobs=[];size=0
    for file in files:
        name=file.filename or ''
        if not name or len(name)>240 or any(x in name for x in ('/','\\','\r','\n','\0','"')) or name.rsplit('.',1)[-1].lower() not in EXTENSIONS:raise AttachmentError('Choose a supported document, media, archive or calendar file')
        data=file.stream.read(LIMIT+1);size+=len(data)
        if size>LIMIT:raise AttachmentError('Attachments cannot exceed25 MB per message',413)
        blobs.append((name,data,file.mimetype or 'application/octet-stream'))
    boundary='StudioAttachment'+secrets.token_hex(16);parts=[]
    for name,data,mime in blobs:
        parts += [(('--'+boundary+'\r\nContent-Disposition: form-data; name="files"; filename="'+name+'"\r\nContent-Type: '+mime+'\r\n\r\n').encode()),data,b'\r\n']
    parts.append(('--'+boundary+'--\r\n').encode())
    req=urllib.request.Request((studio_mailhub.require_origin()+'/api/files'),data=b''.join(parts),headers={'Content-Type':'multipart/form-data; boundary='+boundary,'Cookie':'user_id='+identity},method='POST')
    try:
        with (open_request or urllib.request.urlopen)(req,timeout=30) as response:result=json.load(response)
    except (OSError,ValueError,urllib.error.URLError) as exc:raise AttachmentError('Attachments could not be uploaded. Try again.',502) from exc
    if not isinstance(result,dict) or result.get('user_id')!=identity or not isinstance(result.get('files'),list) or len(result['files'])!=len(blobs):raise AttachmentError('MailHub did not confirm the uploaded files',502)
    records=[]
    for meta,(name,data,_) in zip(result['files'],blobs):
        if not isinstance(meta,dict) or not FIELDS<=meta.keys() or any(not isinstance(meta.get(k),str) for k in FIELDS):raise AttachmentError('Invalid upload receipt',502)
        filename=meta['filename']
        if meta['name']!=name or not re.fullmatch(r'[A-Za-z0-9_-]+__[^/\\\r\n]+',filename) or meta['url']!='/api/files/'+filename or not filename.startswith(meta['id']+'__'):raise AttachmentError('Upload receipt does not match file',502)
        records.append({**{k:meta[k] for k in FIELDS},'bytes':len(data)})
    return records

def values(state,incoming):
    if incoming is None:incoming=[]
    if not isinstance(incoming,list) or len(incoming)>100:raise AttachmentError('Choose up to100 attachments')
    result=[];ids=set();size=0
    for requested in incoming:
        if not isinstance(requested,dict) or set(requested)-FIELDS-{'bytes'}:raise AttachmentError('Invalid attachment')
        identifier=requested.get('id');row=next((r for r in state.get('studio_attachments',[]) if r.get('id')==identifier),None)
        if not row or identifier in ids:raise AttachmentError('Upload each attachment in this workspace before sending',409)
        if any(requested.get(k)!=row[k] for k in FIELDS if k in requested):raise AttachmentError('Attachment receipt does not match its upload',409)
        size+=row['bytes'];ids.add(identifier);result.append({k:copy.deepcopy(row[k]) for k in FIELDS})
    if size>LIMIT:raise AttachmentError('Attachments cannot exceed25 MB per message',413)
    return result
