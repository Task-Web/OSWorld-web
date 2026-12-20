"""Independent local-mock quotation workflow; client acceptance uses invitations.

Official behavior: Pixieset help articles6001193885325,25598702712717,
25623519236237,48685925115917. This module never records client acceptance via
an owner action and never takes payment. Accepted selections create a draft
invoice; sending/payment remain the existing invoice workflow.
"""
from __future__ import annotations
import copy
import datetime as dt
from decimal import Decimal

ACTIONS = frozenset('quote.'+value for value in ('create','update','send','cancel','delete','duplicate','revert','create_invoice'))
FIELDS = {'title','client_id','project_id','currency','items','tax_rate','tax_name','discount','notes','terms','auto_create_invoice','expires_at'}
ITEM_FIELDS = {'id','item_type','description','details','quantity','unit_price','taxable','allow_quantity','min_quantity','max_quantity','options'}


def core():
    import studio_business
    return studio_business


def flag(value, label):
    if not isinstance(value,bool):raise core().StudioError(label+' must be true or false')
    return value


def line_values(value, *, option=False):
    b=core();b.keys(value,ITEM_FIELDS-{'item_type','options'} if option else ITEM_FIELDS)
    kind='standard' if option else value.get('item_type','standard')
    if kind not in {'standard','optional','selection'}:raise b.StudioError('Choose a quote item type')
    allow=flag(value.get('allow_quantity',False),'Client quantity selection')
    minimum=b.number(value.get('min_quantity',1),'Minimum quantity',1,10000,True)
    maximum=b.number(value.get('max_quantity',10000),'Maximum quantity',minimum,10000,True)
    quantity=b.number(value.get('quantity',minimum),'Quantity',minimum,maximum,True)
    result={'id':b.text(value.get('id') or b.new_id('QI'),'Item ID',True,100),
            'description':b.text(value.get('description'),'Item description',True,500),
            'details':b.text(value.get('details'),'Item details',limit=2000,multiline=True),
            'quantity':int(quantity),'unit_price':float(b.money(b.number(value.get('unit_price',0),'Unit price',0,1000000))),
            'taxable':flag(value.get('taxable',True),'Taxable'),'allow_quantity':allow,
            'min_quantity':int(minimum),'max_quantity':int(maximum)}
    if not option:
        result['item_type']=kind
        options=value.get('options',[])
        if kind=='selection':
            if not isinstance(options,list) or not 2<=len(options)<=20:raise b.StudioError('A client selection needs2–20 options')
            result['options']=[line_values(row,option=True) for row in options]
            if len({row['id'] for row in result['options']})!=len(options):raise b.StudioError('Quote option IDs must be unique')
        elif options:raise b.StudioError('Only a client-selection item has options')
    return result


def values(incoming,current=None):
    b=core();v={**(current or {}),**incoming};currency=b.text(v.get('currency','USD'),'Currency',True,3).upper()
    if currency not in b.CURRENCIES:raise b.StudioError('Unsupported currency')
    items=v.get('items',[])
    if not isinstance(items,list) or len(items)>50:raise b.StudioError('Use up to50 quote items')
    clean=[line_values(row) for row in items]
    if len({row['id'] for row in clean})!=len(clean):raise b.StudioError('Quote item IDs must be unique')
    discount=v.get('discount') or {'type':'amount','value':0};b.keys(discount,{'type','value'})
    if discount.get('type') not in {'amount','percent'}:raise b.StudioError('Choose amount or percent discount')
    return {'title':b.text(v.get('title','Quote'),'Title',True,200),'currency':currency,'items':clean,
            'tax_rate':float(b.number(v.get('tax_rate',0),'Tax rate',0,100)),
            'tax_name':b.text(v.get('tax_name','Tax'),'Tax name',limit=80),
            'discount':{'type':discount['type'],'value':float(b.number(discount.get('value',0),'Discount',0,100 if discount['type']=='percent' else 10000000))},
            'notes':b.text(v.get('notes'),'Notes',limit=4000,multiline=True),'terms':b.text(v.get('terms'),'Terms',limit=10000,multiline=True),
            'auto_create_invoice':flag(v.get('auto_create_invoice',True),'Auto create invoice'),
            'expires_at':b.date(v.get('expires_at'),'Expiry date')}


def choose(row,selections=None,*,preview=False):
    b=core();selections=selections or {}
    if not isinstance(selections,dict) or set(selections)-{x['id'] for x in row['items']}:raise b.StudioError('Unknown quote item selection')
    selected=[];checked={}
    for item in row['items']:
        response=selections.get(item['id'],{})
        if not isinstance(response,dict):raise b.StudioError('Choose valid quote options')
        b.keys(response,{'selected','option_id','quantity'})
        kind=item['item_type'];source=item
        if kind=='optional':
            enabled=flag(response.get('selected',False),'Optional item selection')
            if not enabled:
                if response.get('quantity',0) not in {0,None}:raise b.StudioError('Unselected optional items cannot have a quantity')
                checked[item['id']]={'selected':False};continue
        elif response.get('selected') is False:raise b.StudioError('Required items cannot be omitted')
        if kind=='selection':
            oid=response.get('option_id')
            if not oid and preview:oid=item['options'][0]['id']
            source=next((x for x in item['options'] if x['id']==oid),None)
            if source is None:raise b.StudioError('Choose one option for '+item['description'])
        elif response.get('option_id'):raise b.StudioError('This item has no selectable alternatives')
        qty=response.get('quantity',source['quantity'])
        qty=b.number(qty,'Quantity',source['min_quantity'],source['max_quantity'],True)
        if not source['allow_quantity'] and int(qty)!=source['quantity']:raise b.StudioError('Quantity is fixed for '+source['description'])
        checked[item['id']]={'selected':True,'quantity':int(qty),**({'option_id':source['id']} if kind=='selection' else {})}
        selected.append({'description':source['description'],'details':source.get('details',''),
                         'quantity':int(qty),'unit_price':source['unit_price'],'taxable':source['taxable'],
                         'amount':float(b.money(qty*b.money(source['unit_price']))),'quote_item_id':item['id'],
                         **({'quote_option_id':source['id']} if kind=='selection' else {})})
    subtotal=sum((b.money(x['amount']) for x in selected),Decimal('0'))
    discount=row['discount'];discount_amount=b.money(subtotal*b.money(discount['value'])/100) if discount['type']=='percent' else b.money(discount['value'])
    if discount_amount>subtotal:raise b.StudioError('Discount exceeds the selected subtotal')
    taxable=sum((b.money(x['amount']) for x in selected if x['taxable']),Decimal('0'))
    taxable_discount=(discount_amount*taxable/subtotal) if subtotal else Decimal('0')
    tax=b.money((taxable-taxable_discount)*b.money(row['tax_rate'])/100)
    return {'selections':checked,'selected_items':selected,'subtotal':float(subtotal),'discount_amount':float(discount_amount),
            'tax_amount':float(tax),'total':float(b.money(subtotal-discount_amount+tax)),'currency':row['currency']}


def get(state,identifier):
    return core().find(state,'quotes',identifier)


def expired(row):
    return bool(row.get('expires_at') and dt.date.fromisoformat(row['expires_at'])<dt.datetime.now(dt.timezone.utc).date())


def public_view(state,identifier,client_id):
    b=core();row=get(state,identifier)
    if row['client_id']!=client_id:raise b.StudioError('Invitation belongs to another contact',403)
    if row['status']=='draft' and row.get('delivery_status') not in {'sending','unknown'}:raise b.StudioError('Quote has not been sent',404)
    allowed={'id','kind','number','title','currency','items','tax_rate','tax_name','discount','notes','terms','status','expires_at','accepted_at','accepted_selections','accepted_totals','auto_create_invoice'}
    output={key:copy.deepcopy(row[key]) for key in allowed if key in row};output['expired']=expired(row);output['version']=row.get('version',1)
    if row['status'] in {'draft','sent','viewed'} and row.get('delivery_status') in {'sending','unknown','delivered_conflict'}:output['status']=row['delivery_status']
    if output['expired'] and row['status'] not in {'accepted','cancelled'}:output['status']='cancelled'
    if row['status']!='accepted':output['preview_totals']=choose(row,preview=True)
    return output


def make_invoice(state,row):
    b=core()
    if row['status']!='accepted':raise b.StudioError('Only an accepted quote can create an invoice',409)
    existing=next((x for x in state.get('invoices',[]) if x.get('source_quote_id')==row['id'] and not x.get('deleted')),None)
    if existing:return existing
    selected=row['accepted_totals']['selected_items']
    if row['accepted_totals']['total']<=0:raise b.StudioError('A zero-total quote does not need an invoice',409)
    result=b._handle(state,'invoice.create',{'client_id':row['client_id'],'project_id':row.get('project_id'),
        'items':[{key:value for key,value in item.items() if key in {'description','details','quantity','unit_price','taxable'}} for item in selected],
        'currency':row['currency'],'tax_rate':row['tax_rate'],'discount':copy.deepcopy(row['discount']),
        'notes':row.get('notes',''),'terms':row.get('terms',''),'due_date':None,'payment_methods':['bank_transfer','card','cash']},None)
    invoice=result['invoice'];invoice['source_quote_id']=row['id'];row['invoice_id']=invoice['id']
    if b.money(invoice['total'])!=b.money(row['accepted_totals']['total']):raise b.StudioError('Selected quote and invoice totals disagree')
    return invoice


def owner_handle(state,kind,payload,send_mail):
    b=core();command=kind.split('.')[1]
    if command=='create':
        b.keys(payload,FIELDS|{'template_id'})
        template=b.find(state,'studio_templates',payload['template_id']) if payload.get('template_id') else None
        if template and template['type']!='quote':raise b.StudioError('Choose a quote template')
        incoming={**(template.get('content',{}) if template else {}),**payload}
        contact,project=b.assigned(state,incoming)
        row={'id':b.new_id('QUO'),'kind':'quote','number':'QUO-'+b.new_id('N')[-8:].upper(),
             'client_id':contact['id'],'project_id':project['id'] if project else None,
             **values(incoming),'version':1,'status':'draft','created_at':b.now()}
        state.setdefault('quotes',[]).append(row)
    else:
        row=get(state,payload.get('quote_id'))
        if command=='update':
            if row['status']!='draft':raise b.StudioError('Only a draft quote can be edited',409)
            incoming=b.patch(payload,'quote_id',FIELDS);contact,project=b.assigned(state,incoming,row)
            row.update(values(incoming,row),version=row.get('version',1)+1,client_id=contact['id'],project_id=project['id'] if project else None,updated_at=b.now())
        elif command=='delete':
            b.keys(payload,{'quote_id'})
            if row['status']!='draft':raise b.StudioError('Only a draft quote can be deleted',409)
            row.update(deleted=True,deleted_at=b.now())
        elif command=='duplicate':
            b.keys(payload,{'quote_id'});row={key:copy.deepcopy(value) for key,value in row.items() if key in FIELDS|{'kind'}}
            row.update(id=b.new_id('QUO'),number='QUO-'+b.new_id('N')[-8:].upper(),title=row['title']+' (copy)',status='draft',version=1,created_at=b.now())
            state.setdefault('quotes',[]).append(row)
        elif command=='revert':
            b.keys(payload,{'quote_id'})
            if row['status']!='cancelled' and not expired(row):raise b.StudioError('Only a cancelled quote can return to draft',409)
            row.update(status='draft',version=row.get('version',1)+1,updated_at=b.now());row.pop('sent_at',None);row.pop('delivery_status',None);row.pop('delivery_pending_id',None)
            # A resent draft gets a fresh HTTP capability; old cancelled links
            # remain non-editable while the quote is draft.
        elif command=='cancel':
            b.keys(payload,{'quote_id','notify'})
            if row['status'] not in {'sent','viewed'}:raise b.StudioError('Only an unaccepted sent quote can be cancelled',409)
            notify=flag(payload.get('notify',False),'Notify client')
            if notify:
                owner=b.contact(state,row['client_id']);b.send({'to':owner['email'],'subject':'Quote cancelled: '+row['title'],'body':'Your quote has been cancelled. It remains available for reference but cannot be accepted.'},send_mail)
            row.update(status='cancelled',cancelled_at=b.now())
        elif command=='create_invoice':
            b.keys(payload,{'quote_id'});return {'quote':row,'document':row,'invoice':make_invoice(state,row)}
        elif command=='send':
            b.keys(payload,{'quote_id','mode','to','subject','body'})
            if row['status'] not in {'draft','sent','viewed'} or expired(row):raise b.StudioError('This quote cannot be sent',409)
            if not row['items']:raise b.StudioError('Add quote items before sending')
            choose(row,preview=True);mode=payload.get('mode','link')
            if mode not in {'link','email'}:raise b.StudioError('Choose email or link')
            url='/client/documents/'+row['id']
            if mode=='email':
                owner=b.contact(state,row['client_id']);message=b.mail_values(payload,owner['email'],row['title'],'Please review your quote: '+url)
                if message['to']!=b.email(owner['email']):raise b.StudioError('Send this quote to its assigned contact')
                b.send(message,send_mail)
            row.update(status='sent',sent_at=b.now());return {'quote':row,'document':row,'client_url':url,'mail_sent':mode=='email'}
        else:raise b.StudioError('Unknown quote action')
    return {'quote':row,'document':row}


def client_review(state,identifier,client_id,payload):
    if get(state,identifier).get('delivery_status') in {'sending','unknown','delivered_conflict'}:raise core().StudioError('Quote delivery is unresolved; this invitation is read-only',409)
    b=core();work=copy.deepcopy(state);row=get(work,identifier)
    if row['client_id']!=client_id:raise b.StudioError('Invitation belongs to another contact',403)
    if row['status'] not in {'sent','viewed'} or expired(row):raise b.StudioError('This quote cannot be accepted',409)
    b.keys(payload,{'selections','accept','name','version'})
    if payload.get('version') != row.get('version',1) or isinstance(payload.get('version'),bool):raise b.StudioError('This quote changed. Reload it before accepting.',409)
    if payload.get('accept') is not True:raise b.StudioError('Explicitly accept this quote')
    selected=choose(row,payload.get('selections',{}))
    row.update(status='accepted',accepted_at=b.now(),accepted_by={'client_id':client_id,'name':b.text(payload.get('name'),'Your name',True,200)},
               accepted_selections=selected['selections'],accepted_totals=selected)
    result={'document':None}
    if row['auto_create_invoice'] and selected['total']>0:result['invoice_created']=bool(make_invoice(work,row))
    result['document']=public_view(work,identifier,client_id)
    state.clear();state.update(work);return result
