"""Local photographic print store. No external payments or lab submission."""
import copy
import datetime as dt
from decimal import Decimal, InvalidOperation
import re
import uuid

class StoreError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message); self.message=message; self.status=status

def now(): return dt.datetime.now(dt.timezone.utc).isoformat()
def fail(message,status=400): raise StoreError(message,status)
def text(value,name,required=False,limit=500):
    if not isinstance(value,str): fail(name+' must be text')
    value=value.strip()
    if required and not value: fail(name+' is required')
    if len(value)>limit or re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f]',value): fail(name+' is invalid')
    return value

def amount(value):
    if isinstance(value,bool): fail('Enter a valid price')
    try: result=Decimal(str(value))
    except (InvalidOperation,ValueError): fail('Enter a valid price')
    if not result.is_finite() or result<0 or result>100000: fail('Enter a valid price')
    return int((result.quantize(Decimal('.01')))*100)

def default_products():
    return [
      {'id':'print','name':'Print','category':'Prints','kind':'physical','description':'Photographic prints, fulfilled by this studio.','active':True,'variants':[{'id':s.replace(' ','').replace('×','x')+'-'+f.lower(),'size':s,'finish':f,'price_cents':p} for s,p in [('4 × 6',400),('5 × 7',600),('8 × 10',1200)] for f in ['Lustre','Glossy','Deep Matte']]},
      {'id':'fine-art','name':'Fine Art Print','category':'Prints','kind':'physical','description':'Archival matte paper. Studio fulfilment.','active':True,'variants':[{'id':'8x10-matte','size':'8 × 10','finish':'Matte','price_cents':2400},{'id':'12x18-matte','size':'12 × 18','finish':'Matte','price_cents':4000}]},
      {'id':'digital-single','name':'Single Photo Download','category':'Digital','kind':'digital','description':'Original-resolution image file. Download access follows studio payment policy.','active':True,'variants':[{'id':'original','size':'Original','finish':'Digital file','price_cents':1500}]},
      {'id':'canvas','name':'Canvas','category':'Wall Art','kind':'physical','description':'Canvas print. Studio fulfilment.','active':True,'variants':[{'id':'12x18-wrap','size':'12 × 18','finish':'Gallery wrap','price_cents':9900}]}
    ]

def store(state):
    result=state.setdefault('gallery_store',{})
    result.setdefault('settings',{'currency':'USD','shipping_cents':800,'free_shipping_above_cents':10000,'enabled':True})
    result.setdefault('products',default_products());result.setdefault('carts',[]);result.setdefault('orders',[])
    return result

def find(items,identifier,name):
    row=next((r for r in items if r.get('id')==identifier),None)
    if row is None: fail(name+' not found',404)
    return row

def gallery(state,gid): return find(state.get('galleries',[]),gid,'Collection')
def products(state): return copy.deepcopy(store(state)['products'])
def cart(state,gid,visitor_id):
    if not visitor_id: fail('A store session is required',401)
    value=store(state)
    result=next((c for c in value['carts'] if c['gallery_id']==gid and c['visitor_id']==visitor_id),None)
    if result is None:
        result={'id':uuid.uuid4().hex,'gallery_id':gid,'visitor_id':visitor_id,'items':[],'updated_at':now()};value['carts'].append(result)
    return result

def totals(state,items):
    subtotal=sum(i['unit_price_cents']*i['quantity'] for i in items)
    settings=store(state)['settings'];physical=any(i['kind']=='physical' for i in items)
    shipping=int(settings['shipping_cents']) if physical and subtotal<int(settings['free_shipping_above_cents']) else 0
    return {'subtotal_cents':subtotal,'shipping_cents':shipping,'total_cents':subtotal+shipping,'currency':settings['currency']}

def customer_orders(state,gid,visitor_id):
    orders=[copy.deepcopy(o) for o in store(state)['orders'] if o['gallery_id']==gid and o['visitor_id']==visitor_id]
    for order in orders:
        for item in order['items']:item['preview_url']='/api/client/galleries/'+gid+'/store/orders/'+order['id']+'/photos/'+item['asset_id']+'/preview'
    return orders


def public_view(state,gid,visitor_id,visible_ids):
    g=gallery(state,gid);value=store(state)
    if not value['settings'].get('enabled',True) or not g.get('store_enabled',False): fail('The print store is not available',404)
    current=cart(state,gid,visitor_id)
    # Revoke removed or newly private photos without disclosing their metadata.
    current['items']=[i for i in current['items'] if i['asset_id'] in visible_ids]
    return {'enabled':True,'products':[copy.deepcopy(p) for p in value['products'] if p.get('active')],
      'cart':copy.deepcopy(current),'totals':totals(state,current['items']),
      'orders':customer_orders(state,gid,visitor_id),
      'checkout_mode':'local_simulation','payment_notice':'Software demonstration. No money is charged and no order is sent to a laboratory.'}

def owner_view(state):
    value=store(state);result={**{k:copy.deepcopy(value[k]) for k in ['settings','products','orders']},'collections':[{k:g.get(k) for k in ['id','title','store_enabled']} for g in state.get('galleries',[])]}
    for order in result['orders']:
        for item in order['items']:item['preview_url']='/api/store/orders/'+order['id']+'/photos/'+item['asset_id']+'/preview'
    return result

def owner_action(state,kind,payload):
    value=store(state)
    if kind=='settings.save':
        changes=payload.get('changes',{})
        if not isinstance(changes,dict) or set(changes)-{'enabled','currency','shipping','free_shipping_above'}:fail('Unsupported store settings')
        result=copy.deepcopy(value['settings'])
        if 'enabled' in changes:
            if not isinstance(changes['enabled'],bool):fail('Enabled must be true or false')
            result['enabled']=changes['enabled']
        if 'currency' in changes:
            if changes['currency'] not in ['USD','CAD','GBP','EUR']:fail('Choose a supported currency')
            if value['orders'] and changes['currency']!=result['currency']:fail('Currency cannot change after the first order',409)
            result['currency']=changes['currency']
        for key in ['shipping','free_shipping_above']:
            if key in changes:result[key+'_cents']=amount(changes[key])
        value['settings']=result
    elif kind=='collection.enable':
        g=gallery(state,payload.get('gallery_id'))
        if not isinstance(payload.get('enabled'),bool):fail('Enabled must be true or false')
        g['store_enabled']=payload['enabled']
    elif kind=='product.save':
        p=payload.get('product')
        if not isinstance(p,dict) or set(p)-{'id','name','category','kind','description','active','variants'}:fail('Unsupported product fields')
        variants=p.get('variants')
        if not isinstance(variants,list) or not 1<=len(variants)<=100:fail('Add one to one hundred variants')
        rows=[]
        for v in variants:
            if not isinstance(v,dict) or set(v)-{'id','size','finish','price','price_cents'}:fail('Unsupported variant fields')
            price=amount(v['price']) if 'price' in v else v.get('price_cents')
            if isinstance(price,bool) or not isinstance(price,int) or not 0<=price<=10000000:fail('Invalid variant price')
            rows.append({'id':text(v.get('id') or uuid.uuid4().hex,'Variant ID',True,100),'size':text(v.get('size',''),'Size',True,100),'finish':text(v.get('finish',''),'Finish',True,100),'price_cents':price})
        if len({v['id'] for v in rows})!=len(rows):fail('Variant identifiers must be unique')
        kind_value=p.get('kind','physical')
        if kind_value not in ['physical','digital']:fail('Choose a physical or digital product')
        if not isinstance(p.get('active',True),bool):fail('Active must be true or false')
        result={'id':p.get('id') or uuid.uuid4().hex,'name':text(p.get('name',''),'Product name',True,100),'category':text(p.get('category','Prints'),'Category',True,100),'kind':kind_value,'description':text(p.get('description',''),'Description',False,2000),'active':p.get('active',True),'variants':rows}
        if p.get('id'):
            old=find(value['products'],p['id'],'Product');old.clear();old.update(result)
        else:value['products'].append(result)
    elif kind=='product.delete':
        p=find(value['products'],payload.get('id'),'Product');value['products'].remove(p)
    elif kind=='order.status':
        o=find(value['orders'],payload.get('order_id'),'Order');status=payload.get('status')
        if status not in ['processing','ready','shipped','completed']:fail('Choose a fulfilment status')
        if o['status'] in ['cancelled','refunded']:fail('Closed orders cannot be fulfilled',409)
        if status=='shipped' and not any(i['kind']=='physical' for i in o['items']):fail('Digital orders cannot be shipped')
        o.update(status=status,tracking=text(payload.get('tracking',''),'Tracking reference',False,300),updated_at=now());o.setdefault('history',[]).append({'status':status,'at':now()})
    elif kind in ['order.cancel','order.refund']:
        o=find(value['orders'],payload.get('order_id'),'Order');reason=text(payload.get('reason',''),'Reason',True,1000)
        if o['status'] in ['cancelled','refunded']:fail('This order is already closed',409)
        if kind=='order.cancel' and o['status'] not in ['received','processing']:fail('A fulfilled order must be refunded, not cancelled',409)
        status='cancelled' if kind=='order.cancel' else 'refunded';o.update(status=status,payment_status='simulation_voided' if status=='cancelled' else 'simulation_refunded',updated_at=now());o.setdefault('history',[]).append({'status':status,'reason':reason,'at':now()})
    else:fail('Unsupported store action')
    return {'store':owner_view(state)}

def client_action(state,gid,visitor_id,kind,payload,visible_assets,*,balance_due=0):
    g=gallery(state,gid);value=store(state)
    if not value['settings'].get('enabled',True) or not g.get('store_enabled',False):fail('The print store is not available',404)
    visible={a['id']:a for a in visible_assets};current=cart(state,gid,visitor_id)
    if kind=='cart.add':
        a=visible.get(payload.get('asset_id'))
        if not a:fail('Choose a photo visible in this collection',404)
        p=find(value['products'],payload.get('product_id'),'Product')
        if not p.get('active'):fail('This product is unavailable',409)
        v=find(p['variants'],payload.get('variant_id'),'Variant');quantity=payload.get('quantity',1)
        if isinstance(quantity,bool) or not isinstance(quantity,int) or not 1<=quantity<=100:fail('Quantity must be between one and one hundred')
        if p['kind']=='digital' and quantity!=1:fail('A digital photo is purchased once')
        crop=payload.get('crop',{'x':.5,'y':.5,'zoom':1})
        if not isinstance(crop,dict) or set(crop)-{'x','y','zoom'}:fail('Invalid crop')
        for k,lo,hi in [('x',0,1),('y',0,1),('zoom',1,5)]:
            x=crop.get(k,1 if k=='zoom' else .5)
            if isinstance(x,bool) or not isinstance(x,(int,float)) or not lo<=x<=hi:fail('Invalid crop')
        item={'id':uuid.uuid4().hex,'asset_id':a['id'],'filename':a.get('filename',a['id']),'source_width':a.get('width'),'source_height':a.get('height'),'product_id':p['id'],'product_name':p['name'],'kind':p['kind'],'variant_id':v['id'],'size':v['size'],'finish':v['finish'],'unit_price_cents':v['price_cents'],'quantity':quantity,'crop':copy.deepcopy(crop)}
        if len(current['items'])>=100:fail('Cart is full')
        current['items'].append(item)
    elif kind in ['cart.update','cart.remove']:
        item=find(current['items'],payload.get('item_id'),'Cart item')
        if kind=='cart.remove':current['items'].remove(item)
        else:
            n=payload.get('quantity')
            if isinstance(n,bool) or not isinstance(n,int) or not 1<=n<=100:fail('Quantity must be between one and one hundred')
            if item['kind']=='digital' and n!=1:fail('A digital photo is purchased once')
            item['quantity']=n
    elif kind=='checkout':
        if not current['items']:fail('Your cart is empty')
        # Re-evaluate live catalogue pricing, access and variants at checkout.
        fresh=[]
        for item in current['items']:
            if item['asset_id'] not in visible:fail('A photo in your cart is no longer available',409)
            p=find(value['products'],item['product_id'],'Product')
            if not p.get('active'):fail('A product in your cart is no longer available',409)
            v=find(p['variants'],item['variant_id'],'Variant')
            if v['price_cents']!=item['unit_price_cents']:fail('A price changed. Remove and add this item again before checkout.',409)
            if p['kind']!=item['kind'] or v['size']!=item['size'] or v['finish']!=item['finish']:fail('Product options changed. Remove and add this item again before checkout.',409)
            if p['kind']=='digital' and balance_due>0:fail('Original files remain unavailable until the photography invoice is paid',403)
            fresh.append(copy.deepcopy(item))
        customer=payload.get('customer')
        if not isinstance(customer,dict) or set(customer)-{'name','email','address','city','region','postal_code','country','phone'}:fail('Invalid customer details')
        customer={k:text(customer.get(k,''),k,k in ['name','email'],500) for k in ['name','email','address','city','region','postal_code','country','phone']}
        if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',customer['email']):fail('Enter a valid email address')
        if any(i['kind']=='physical' for i in fresh) and any(not customer[k] for k in ['address','city','postal_code','country']):fail('Complete the shipping address')
        order={'id':'ORDER-'+uuid.uuid4().hex[:12].upper(),'gallery_id':gid,'gallery_title':g.get('title',''),'visitor_id':visitor_id,'items':fresh,'customer':customer,**totals(state,fresh),'status':'received','payment_status':'simulation_only','created_at':now(),'history':[{'status':'received','at':now()}],'mode':'local_simulation'}
        value['orders'].append(order);current['items']=[];current['updated_at']=now()
        return {'order':next(o for o in customer_orders(state,gid,visitor_id) if o['id']==order['id']),**public_view(state,gid,visitor_id,set(visible))}
    else:fail('Unsupported store action')
    current['updated_at']=now()
    return public_view(state,gid,visitor_id,set(visible))
