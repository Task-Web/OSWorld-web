"""Normalize native MailHub state responses into an actual new sent receipt."""
import json
import urllib.request

import studio_mailhub


def rows(value):
    if not isinstance(value,dict):return []
    if isinstance(value.get('emails'),list):return value['emails']
    mail=value.get('mail')
    if isinstance(mail,dict) and mail.get('id'):return [mail]
    return rows(mail)


def normalize(before,after,message):
    previous={m.get('id') for m in rows(before)}
    addresses=message['to'] if isinstance(message.get('to'),list) else [message.get('to')]
    wanted=[str(a).casefold() for a in addresses]
    candidates=[]
    for mail in rows(after):
        if not mail.get('id') or mail['id'] in previous or mail.get('folder')!='sent':continue
        received=mail.get('to',[]);received=received if isinstance(received,list) else [received]
        received=[str(a.get('email','') if isinstance(a,dict) else a).casefold() for a in received]
        if received!=wanted or mail.get('subject')!=message['subject'] or mail.get('body')!=message['body']:continue
        if mail.get('cc') or mail.get('bcc'):continue
        candidates.append(mail)
    if len(candidates)!=1:raise RuntimeError('MailHub did not confirm one new matching sent message')
    return {'mail':candidates[0]}


def send(service,message,workspace_identity):
    request=urllib.request.Request((studio_mailhub.require_origin()+'/api/mail/state'),headers={'Cookie':'user_id='+workspace_identity})
    with service.urllib.request.urlopen(request,timeout=15) as response:before=json.load(response)
    # Failure to read the previous sent IDs stops before any transmission.
    if not isinstance(before,dict):raise RuntimeError('MailHub delivery history is unavailable')
    native_message={key:value for key,value in message.items() if key in {'to','cc','bcc','subject','body','attachments','draft_id'}}
    addresses=message.get('to')
    if isinstance(addresses,list):
        if len(addresses)!=1:raise RuntimeError('Collection shares send one native message per recipient')
        native_message['to']=addresses[0]
    # Official MailHub MailSendRequest.to is a string, not a list.
    delivered=service.native_mail(native_message,workspace_identity=workspace_identity)
    return normalize(before,delivered,message)
