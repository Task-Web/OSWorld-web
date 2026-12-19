"""Collection share and durable scheduled-delivery primitives.

Adapter requirements: isolate workspace, supply a trusted absolute client_url,
commit claim_due under a workspace write lock BEFORE sending, then run delivery
outside the lock and complete against the latest state under that same lock.
Sending jobs are never automatically reclaimed: an interrupted transport can
have delivered an unconfirmed email. Inspect native MailHub before any resend.
"""
from __future__ import annotations
import copy
import datetime as dt
import hashlib
import re
import uuid
from urllib.parse import urlsplit

SUPPORTED=frozenset({'gallery.share','gallery.share.schedule','gallery.share.cancel'})


class SharingError(ValueError):
    def __init__(self,message,status_code=400):
        super().__init__(message)
        self.message,self.status_code=message,status_code


def _now(value=None):
    if value is None:return dt.datetime.now(dt.timezone.utc)
    if isinstance(value,str):
        try:value=dt.datetime.fromisoformat(value.replace('Z','+00:00'))
        except ValueError:raise SharingError('Use a valid date and time with a timezone')
    if not isinstance(value,dt.datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise SharingError('Use a valid date and time with a timezone')
    return value.astimezone(dt.timezone.utc)


def _text(value,label,limit):
    if not isinstance(value,str) or not value.strip():raise SharingError(label+' is required')
    value=value.strip()
    if len(value)>limit or re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f]',value):raise SharingError(label+' is too long or contains invalid characters')
    return value


def recipients(value):
    if isinstance(value,str):value=value.split(',')
    if not isinstance(value,list) or not value:raise SharingError('Choose at least one recipient')
    result=[]
    for item in value:
        address=_text(item,'Recipient',254).casefold()
        if not re.fullmatch(r'[^\s@<>;,]+@[^\s@<>;,]+\.[^\s@<>;,]+',address):raise SharingError('Enter valid recipient email addresses')
        if address not in result:result.append(address)
    if len(result)>20:raise SharingError('Share with no more than 20 recipients at once')
    return result


def _url(value):
    value=_text(value,'Collection invitation URL',3000)
    parsed=urlsplit(value)
    if parsed.scheme not in {'http','https'} or not parsed.hostname or parsed.username or parsed.password or any(c.isspace() for c in value):
        raise SharingError('The server must supply a valid absolute collection invitation URL')
    return value


def _gallery(state,identifier):
    gallery=next((g for g in state.get('galleries',[]) if g.get('id')==identifier and not g.get('deleted')),None)
    if gallery is None:raise SharingError('Collection not found',404)
    if gallery.get('status')!='published':raise SharingError('Publish this collection before sharing it',409)
    return gallery


def _job(state,identifier):
    job=next((j for j in state.get('gallery_share_jobs',[]) if j.get('id')==identifier),None)
    if job is None:raise SharingError('Share job not found',404)
    return job


def _claim(job,at):
    job.update(status='sending',claimed_at=at.isoformat(),claim_token=uuid.uuid4().hex)
    return copy.deepcopy(job)


def _result(job):
    sent=job.get('sent',[])
    return {'status':job['status'],'job_id':job['id'],'sent_count':len(sent),
            'failed_count':len(job.get('recipients',[]))-len(sent) if job['status']=='failed' else 0,
            'mail_ids':[s['mail_id'] for s in sent], 'delivery_uncertain':job.get('delivery_uncertain',False), 'job':copy.deepcopy(job),
            **({'error':'Delivery was not fully confirmed. Review MailHub before sending again.'} if job['status']=='failed' else {})}


def handle(state,kind,payload,send_mail=None,*,now=None,client_url=None,persist=None):
    """Create/cancel a share; optionally persist immediate sending state first.

    send_mail(message,idempotency_key=key) returns confirmed native {'mail':...}.
    persist(state), when supplied, must commit immediate sending state before
    external delivery. Validation failures occur before any call or mutation.
    After a delivery attempt, return failed/partial receipts instead of raising
    away real delivery history. The adapter must save and present this status.
    """
    if kind not in SUPPORTED or not isinstance(payload,dict):raise SharingError('Unsupported sharing action')
    allowed={'type','job_id'} if kind=='gallery.share.cancel' else {'type','gallery_id','to','subject','body'}|({'send_at'} if kind.endswith('.schedule') else set())
    if set(payload)-allowed or payload.get('type',kind)!=kind:raise SharingError('Unsupported sharing fields')
    at=_now(now)
    if kind=='gallery.share.cancel':
        job=_job(state,payload.get('job_id'))
        if job['status']!='scheduled':raise SharingError('Only a scheduled share can be cancelled',409)
        job.update(status='cancelled',cancelled_at=at.isoformat())
        return _result(job)
    gallery=_gallery(state,payload.get('gallery_id'))
    to=recipients(payload.get('to'));subject=_text(payload.get('subject'),'Subject',200)
    if '\n' in subject or '\r' in subject:raise SharingError('Subject must be one line')
    body=_text(payload.get('body'),'Message',20000);url=_url(client_url)
    schedule=kind.endswith('.schedule')
    if schedule and not payload.get('send_at'):raise SharingError('Choose a future time with a timezone')
    send_at=_now(payload.get('send_at')) if schedule else at
    if schedule and send_at<=at:raise SharingError('Choose a future time for scheduled delivery')
    if not schedule and not callable(send_mail):raise SharingError('Mail service is unavailable',502)
    job={'id':'GS-'+uuid.uuid4().hex[:20],'gallery_id':gallery['id'],'project_id':gallery.get('project_id'),
         'recipients':to,'subject':subject,'body':body,'client_url':url,'send_at':send_at.isoformat(),
         'created_at':at.isoformat(),'status':'scheduled','sent':[]}
    state.setdefault('gallery_share_jobs',[]).append(job)
    if schedule:return _result(job)
    claimed=_claim(job,at)
    if persist is not None:persist(state)
    receipt=deliver_job(claimed,send_mail)
    result=complete_job(state,job['id'],receipt,claim_token=claimed['claim_token'],now=at)
    if persist is not None:persist(state)
    return result


def claim_due(state,now=None,*,limit=20):
    """Return claimed copies; adapter MUST commit this state before transport.

    A gallery deleted or unpublished since scheduling fails without sending.
    Existing sending/sent/cancelled/failed jobs are never automatically retried.
    """
    at=_now(now)
    if isinstance(limit,bool) or not isinstance(limit,int) or not 1<=limit<=100:raise SharingError('Invalid worker batch size')
    due=sorted((j for j in state.get('gallery_share_jobs',[]) if j.get('status')=='scheduled' and _now(j['send_at'])<=at),key=lambda j:(j['send_at'],j['id']))
    claimed=[]
    for job in due[:limit]:
        try:_gallery(state,job['gallery_id'])
        except SharingError:
            job.update(status='failed',completed_at=at.isoformat(),failure_kind='collection_unavailable',delivery_uncertain=False)
            _history(state,job)
            continue
        claimed.append(_claim(job,at))
    return claimed


def deliver_job(job,send_mail):
    """Send only a claimed immutable job; return a restricted receipt, not state.

    The caller provides its already workspace-bound transport. Stable keys are
    passed to that transport, but native idempotency is not presumed if absent.
    """
    if job.get('status')!='sending' or not job.get('claim_token'):raise SharingError('Claim this share before sending',409)
    if not callable(send_mail):raise SharingError('Mail service is unavailable',502)
    to=recipients(job.get('recipients'));url=_url(job.get('client_url'))
    sent=[];failed=[];ids=set();remaining=[]
    body=job['body'].rstrip()+'\n\nView your collection: '+url
    for index,address in enumerate(to):
        key=job['id']+':'+hashlib.sha256(address.encode()).hexdigest()[:20]
        try:
            receipt=send_mail({'to':[address],'subject':job['subject'],'body':body,'project_id':job.get('project_id')},idempotency_key=key)
            mail=receipt.get('mail') if isinstance(receipt,dict) and not receipt.get('error') else None
            mid=mail.get('id') if isinstance(mail,dict) else None
            if not isinstance(mid,str) or not mid or mid in ids or mail.get('folder','sent')!='sent':raise SharingError('Mail service did not confirm delivery',502)
            if mail.get('to'):
                received=mail['to'] if isinstance(mail['to'],list) else [mail['to']]
                received=[r.get('email') if isinstance(r,dict) else r for r in received]
                if recipients(received)!=[address]:raise SharingError('Mail receipt recipient does not match',502)
            sent.append({'to':address,'mail_id':mid,'idempotency_key':key});ids.add(mid)
        except Exception as exc:
            failed.append({'to':address,'failure_kind':type(exc).__name__,'delivery_uncertain':True})
            remaining=to[index+1:]
            break
    return {'sent':sent,'failed':failed,'not_attempted':remaining,'delivery_uncertain':bool(failed)}


def _history(state,job):
    rows=state.setdefault('gallery_share_history',[])
    if not any(r.get('job_id')==job['id'] for r in rows):
        rows.append({'job_id':job['id'],'gallery_id':job['gallery_id'],'project_id':job.get('project_id'),
                     'status':job['status'],'recipients':copy.deepcopy(job['recipients']),
                     'subject':job['subject'],'completed_at':job.get('completed_at'),
                     'sent':copy.deepcopy(job.get('sent',[])),'failure_kind':job.get('failure_kind'),
                     'delivery_uncertain':job.get('delivery_uncertain',False)})


def complete_job(state,job_id,receipt=None,error=None,*,claim_token,now=None):
    """Commit a restricted receipt against the exact claimed job, once only."""
    job=_job(state,job_id);at=_now(now)
    if not claim_token or job.get('claim_token')!=claim_token:raise SharingError('Share claim does not match',409)
    if job.get('status')!='sending':raise SharingError('This share is no longer sending',409)
    receipt=receipt or {'sent':[],'failed':[],'not_attempted':job['recipients'],'delivery_uncertain':True}
    if not isinstance(receipt,dict) or not isinstance(receipt.get('sent'),list):raise SharingError('Invalid delivery receipt')
    sent=receipt['sent'];addresses=[];ids=[]
    for item in sent:
        if not isinstance(item,dict) or set(item)-{'to','mail_id','idempotency_key'}:raise SharingError('Invalid delivery receipt')
        if item.get('to') not in job['recipients'] or not isinstance(item.get('mail_id'),str) or not item['mail_id']:raise SharingError('Invalid delivery receipt')
        expected_key=job['id']+':'+hashlib.sha256(item['to'].encode()).hexdigest()[:20]
        if item.get('idempotency_key')!=expected_key:raise SharingError('Delivery receipt belongs to a different share',409)
        addresses.append(item['to']);ids.append(item['mail_id'])
    if len(set(addresses))!=len(addresses) or len(set(ids))!=len(ids):raise SharingError('Duplicate delivery receipt')
    fully_sent=len(sent)==len(job['recipients']) and not error and not receipt.get('failed') and not receipt.get('not_attempted') and not receipt.get('delivery_uncertain')
    job.update(status='sent' if fully_sent else 'failed',sent=copy.deepcopy(sent),completed_at=at.isoformat(),
               delivery_uncertain=not fully_sent and bool(error or receipt.get('delivery_uncertain')))
    if not fully_sent:job['failure_kind']='transport_not_fully_confirmed'
    _history(state,job)
    return _result(job)
