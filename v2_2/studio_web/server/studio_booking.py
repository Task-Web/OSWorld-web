"""Public booking availability and transactional customer reservation helpers."""
from __future__ import annotations
import copy
import datetime as dt
import uuid
from zoneinfo import ZoneInfo
import studio_business as studio


def session(state, sid):
    return next((s for s in state.get('session_types', []) if s['id']==sid and not s.get('deleted')),None)



def intake_template(state, kind):
    template_id = kind.get('questionnaire_template_id')
    if not template_id:
        return None
    row = next((r for r in state.get('studio_templates', []) if r.get('id') == template_id and not r.get('deleted')), None)
    if not row or row.get('type') != 'questionnaire' or not row.get('content', {}).get('questions'):
        raise studio.StudioError('This session intake form is temporarily unavailable. Please contact the studio.', 409)
    return row


def _moment(value, zone):
    """Owner datetime-local values belong to the studio timezone, never UTC."""
    try:
        value = dt.datetime.fromisoformat(value.replace('Z', '+00:00'))
        if value.tzinfo is None:
            value = value.replace(tzinfo=zone)
            # A nonexistent DST wall time must not create a fictitious slot.
            back = value.astimezone(dt.timezone.utc).astimezone(zone)
            if back.replace(tzinfo=None) != value.replace(tzinfo=None):
                raise ValueError('Nonexistent studio wall time')
        return value.astimezone(dt.timezone.utc)
    except (ValueError, TypeError, AttributeError) as exc:
        raise studio.StudioError('Enter a valid event date and time in the studio timezone') from exc


def _occupied_intervals(state, zone):
    types = {row['id']: row for row in state.get('session_types', [])}
    requests = {row.get('event_id'): row for row in state.get('booking_requests', [])}
    result = []
    for event in state.get('events', []):
        if event.get('deleted') or event.get('status') in {'cancelled', 'awaiting_client'}:
            continue
        request = requests.get(event.get('id'), {})
        kind = types.get(event.get('session_type_id') or request.get('session_type_id'), {})
        before = event.get('booking_buffer_before', request.get('buffer_before', kind.get('buffer_before', 0)))
        after = event.get('booking_buffer_after', request.get('buffer_after', kind.get('buffer_after', 0)))
        try:
            if isinstance(before, bool) or isinstance(after, bool) or not 0 <= float(before) <= 1440 or not 0 <= float(after) <= 1440:
                raise ValueError('Invalid booked buffer')
            start, end = _moment(event['start'], zone), _moment(event['end'], zone)
            if end <= start:
                raise ValueError('Event end must follow its start')
            result.append((start - dt.timedelta(minutes=float(before)), end + dt.timedelta(minutes=float(after))))
        except (ValueError, TypeError, KeyError) as exc:
            raise studio.StudioError('Stored booking interval is invalid', 409) from exc
    return result


def available(state, sid, now=None):
    kind=session(state,sid)
    if not kind: raise studio.StudioError('This booking page is unavailable',404)
    zone=ZoneInfo(studio.settings_view(state)['timezone']);now=now or dt.datetime.now(dt.timezone.utc)
    if now.tzinfo is None or now.utcoffset() is None: raise studio.StudioError('Booking clock requires a timezone')
    intake = intake_template(state, kind)
    occupied=_occupied_intervals(state,zone)
    first=now.astimezone(zone).date();days=[];duration=int(kind['duration_minutes'])
    for offset in range(31):
        day=first+dt.timedelta(days=offset);slots=[]
        for window in kind.get('availability',{}).get(day.strftime('%a').lower(),[]):
            start=dt.datetime.combine(day,dt.time.fromisoformat(window['start']),zone)
            end=dt.datetime.combine(day,dt.time.fromisoformat(window['end']),zone)
            while start+dt.timedelta(minutes=duration)<=end:
                finish=start+dt.timedelta(minutes=duration)
                if start>=now+dt.timedelta(hours=kind.get('minimum_notice_hours',0)):
                    try:
                        begin_utc=_moment(start.isoformat(),zone); finish_utc=_moment(finish.isoformat(),zone)
                        if begin_utc.astimezone(zone).replace(tzinfo=None)!=start.replace(tzinfo=None) or finish_utc.astimezone(zone).replace(tzinfo=None)!=finish.replace(tzinfo=None):
                            raise studio.StudioError('Nonexistent local booking time')
                    except studio.StudioError:
                        start+=dt.timedelta(minutes=max(15,duration));continue
                    candidate_start=begin_utc-dt.timedelta(minutes=kind.get('buffer_before',0))
                    candidate_end=finish_utc+dt.timedelta(minutes=kind.get('buffer_after',0))
                    if not any(candidate_start < busy_end and candidate_end > busy_start for busy_start,busy_end in occupied):
                        slots.append({'start':start.isoformat(),'end':finish.isoformat(),'label':start.strftime('%I:%M %p').lstrip('0')})
                start+=dt.timedelta(minutes=max(15,duration))
        if slots: days.append({'date':day.isoformat(),'slots':slots})
    return {'session_type':{k:copy.deepcopy(kind[k]) for k in ['id','name','description','duration_minutes','price','currency','location'] if k in kind},'questionnaire':({k:copy.deepcopy(intake['content'].get(k)) for k in ['title','introduction','questions']} if intake else None),'timezone':str(zone),'days':days,'business':{k:v for k,v in studio.settings_view(state).items() if k in ['business_name','contact_email','phone','website']}}


def prepare_reservation(state,sid,payload,*,now=None):
    """Validate and reserve on caller state without any external delivery."""
    studio.keys(payload,{'start','name','email','phone','notes','questionnaire_answers'})
    work=copy.deepcopy(state);public=available(work,sid,now);kind=session(work,sid)
    slot=next((s for day in public['days'] for s in day['slots'] if s['start']==payload.get('start')),None)
    if not slot: raise studio.StudioError('This time is no longer available. Please choose another time.',409)
    name=studio.text(payload.get('name'),'Your name',True,160);address=studio.email(payload.get('email'))
    # A public form cannot claim an existing contact just by typing their email.
    contact=studio.handle(work,'client.create',{'name':name,'email':address,'phone':payload.get('phone',''),'contact_type':'lead'})['client']
    intake = intake_template(work, kind)
    questionnaire = None
    if intake:
        questionnaire = studio.handle(work, 'questionnaire.create', {'client_id': contact['id'], 'template_id': intake['id']})['document']
        # This branch runs only inside the actual customer booking POST. Owner
        # actions still cannot manufacture client answers or submitted status.
        questionnaire = studio.document(work, questionnaire['id'], 'questionnaire')
        questionnaire.update(status='sent', sent_at=studio.now(), source_template_id=intake['id'])
        studio.client_review(work, questionnaire['id'], contact['id'], {'answers': payload.get('questionnaire_answers', {}), 'submit': True})
        questionnaire = studio.document(work, questionnaire['id'], 'questionnaire')
    elif payload.get('questionnaire_answers'):
        raise studio.StudioError('This session has no intake questionnaire')
    note=studio.text(payload.get('notes'),'Your message',False,4000,True)
    result=studio.handle(work,'event.save',{'title':kind['name']+' · '+name,'start':slot['start'],'end':slot['end'],'client_id':contact['id'],'event_type':'session','location':kind.get('location',''),'notes':note,'status':'confirmed'})
    studio.find(work,'events',result['event']['id']).update(session_type_id=sid,booking_buffer_before=kind.get('buffer_before',0),booking_buffer_after=kind.get('buffer_after',0))
    row={'id':'BOOK-'+uuid.uuid4().hex[:16],'session_type_id':sid,'client_id':contact['id'],'event_id':result['event']['id'],'buffer_before':kind.get('buffer_before',0),'buffer_after':kind.get('buffer_after',0),'start':slot['start'],'end':slot['end'],'name':name,'email':address,'status':'scheduled','price':kind.get('price',0),'currency':kind.get('currency','USD'),'created_at':studio.now()}
    if questionnaire:
        row['questionnaire_id'] = questionnaire['id']
    work.setdefault('booking_requests',[]).append(row)
    message={'to':address,'subject':'Your appointment: '+kind['name'],'body':name+',\n\nYour appointment is scheduled for '+slot['start']+' ('+public['timezone']+').\nLocation: '+kind.get('location','To be arranged')+'\n\n'+('The studio will send your invoice separately. No payment has been taken.\n' if kind.get('price') else '')+'Please contact the studio if you need to change this appointment.'}
    state.clear();state.update(work)
    return {'booking':{k:row[k] for k in ['id','start','end','name','status','price','currency']},'session_type':public['session_type'],'timezone':public['timezone'],'business':public['business']}, message


def reserve(state,sid,payload,*,sender,now=None):
    """Compatibility wrapper: callers may retain delivery-before-commit behavior."""
    work=copy.deepcopy(state)
    result,message=prepare_reservation(work,sid,payload,now=now)
    studio.send(message,sender)
    state.clear();state.update(work)
    return result
