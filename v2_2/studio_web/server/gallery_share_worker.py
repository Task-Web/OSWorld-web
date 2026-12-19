"""Durable local share/campaign dispatcher; never reclaims uncertain sends."""
import copy
import json
import threading
import datetime as dt
import gallery_expiry
from urllib.parse import urlsplit
import gallery_sharing
import gallery_marketing
import gallery_share_transport

import studio_mailhub


def run_once(service, now=None):
    shares=[];campaigns=[]
    with service.LOCK, service.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        for who,raw in db.execute('SELECT identity,state FROM workspaces').fetchall():
            state=json.loads(raw)
            expiry_now=now or dt.datetime.now(dt.timezone.utc)
            if isinstance(expiry_now,str):expiry_now=dt.datetime.fromisoformat(expiry_now.replace('Z','+00:00'))
            expired=gallery_expiry.apply_due(state,expiry_now)
            if expired:service.record(db,state,'gallery.auto_expiry',{'gallery_ids':expired},workspace_identity=who)
            if not studio_mailhub.configured_origin():
                continue
            if any(j.get('status')=='scheduled' for j in state.get('gallery_share_jobs',[])):
                previous=copy.deepcopy(state.get('gallery_share_jobs',[]));jobs=gallery_sharing.claim_due(state,now)
                if state.get('gallery_share_jobs',[])!=previous:service.record(db,state,'gallery.share.claim',{'job_ids':[j['id'] for j in jobs]},workspace_identity=who)
                shares.extend((who,j) for j in jobs)
            if any(c.get('status')=='scheduled' for c in state.get('marketing',{}).get('campaigns',[])):
                jobs=gallery_marketing.claim_due_campaigns(state,now)
                if jobs:service.record(db,state,'marketing.campaign.claim',{'campaign_ids':[j['id'] for j in jobs]},workspace_identity=who)
                campaigns.extend((who,j) for j in jobs)
    results=[]
    for who,job in shares:
        origin=urlsplit(job['client_url']);base=origin.scheme+'://'+origin.netloc
        with service.app.test_request_context('/',base_url=base,headers={'Cookie':'user_id='+who}):
            receipt=gallery_sharing.deliver_job(job,lambda message,idempotency_key=None:gallery_share_transport.send(service,message,who))
        with service.LOCK,service.connection() as db:
            db.execute('BEGIN IMMEDIATE');row=db.execute('SELECT state FROM workspaces WHERE identity=?',(who,)).fetchone()
            if row is None:continue
            state=json.loads(row[0]);result=gallery_sharing.complete_job(state,job['id'],receipt,claim_token=job['claim_token'],now=now)
            service.record(db,state,'gallery.share.delivered',{'job_id':job['id'],'status':result['status'],'mail_ids':result['mail_ids']},workspace_identity=who);results.append(result)
    for who,claim in campaigns:
        with service.LOCK,service.connection() as db:
            row=db.execute('SELECT state FROM workspaces WHERE identity=?',(who,)).fetchone()
            if row is None:continue
            work=json.loads(row[0])
        base=claim.get('delivery_origin') or service.studio_mail_links.DEFAULT_ORIGIN
        with service.app.test_request_context('/',base_url=base,headers={'Cookie':'user_id='+who}):
            def unsubscribe_url(address):
                with service.LOCK,service.connection() as db:return service.marketing_unsubscribe_url(db,address,base,who)
            def find_sent(key,address):
                request=service.urllib.request.Request((studio_mailhub.require_origin()+'/api/mail/state'),headers={'Cookie':'user_id='+who})
                with service.urllib.request.urlopen(request,timeout=15) as response:return json.load(response)
            delivery=gallery_marketing.dispatch_campaign(work,claim['id'],claim_token=claim['claim_token'],now=now,
                send_mail=lambda message:gallery_share_transport.send(service,message,who),find_sent=find_sent,
                collection_url=lambda gid:base+'/client/gallery/'+gid,unsubscribe_url=unsubscribe_url)
        with service.LOCK,service.connection() as db:
            db.execute('BEGIN IMMEDIATE');row=db.execute('SELECT state FROM workspaces WHERE identity=?',(who,)).fetchone()
            if row is None:continue
            state=json.loads(row[0]);result=gallery_marketing.complete_campaign(state,claim['id'],delivery,claim_token=claim['claim_token'],now=now)
            service.record(db,state,'marketing.campaign.delivered',{'campaign_id':claim['id'],'status':result['campaign']['status']},workspace_identity=who)
            results.append({'campaign_id':claim['id'],'status':result['campaign']['status'],'send_summary':delivery.get('send_summary')})
    return results


def start(service,interval=2):
    stop=threading.Event()
    def loop():
        while not stop.wait(interval):
            try:run_once(service)
            except Exception:service.app.logger.exception('Gallery dispatch failed; uncertain sends require review')
    threading.Thread(target=loop,name='gallery-mail-dispatch',daemon=True).start()
    return stop
