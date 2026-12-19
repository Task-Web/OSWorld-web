const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const {webcrypto}=require('node:crypto');

function browser(storage=new Map()) {
  const context=vm.createContext({
    crypto:{getRandomValues:bytes=>webcrypto.getRandomValues(bytes)},
    Uint8Array, setTimeout, clearTimeout, AbortController,
    localStorage:{getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v),removeItem:k=>storage.delete(k)},
  });
  context.window=context;
  vm.runInContext(fs.readFileSync(__dirname+'/../public/js/sale-service.js','utf8'),context);
  return {Service:context.SaleService,storage};
}

test('ordinary HTTP crypto supports inventory, reservation and payment identifiers',async()=>{
  const {Service}=browser(), ids=new Set();
  const service=new Service('lee',()=>{});
  service.api=async(path,body)=>{
    assert.match(body.request_id,/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
    ids.add(body.request_id);
    return {id:body.request_id,kind:body.kind,status:'succeeded',result:{}};
  };
  for(const kind of ['inventory','reserve','pay'])await service.execute(kind);
  assert.equal(ids.size,3);
});

test('reload recovers a payment using the identifier saved before a lost response',async()=>{
  const {Service,storage}=browser();
  const first=new Service('lee',()=>{});
  let accepted;
  first.api=async(path,body)=>{accepted=body;throw new TypeError('connection lost');};
  await assert.rejects(first.execute('pay',{quote_id:'held-pair'}),/connection lost/);
  const reloaded=new (browser(storage).Service)('lee',()=>{});
  reloaded.api=async(path,body)=>{
    assert.equal(body.request_id,accepted.request_id);
    assert.equal(body.payload.quote_id,'held-pair');
    return {id:body.request_id,kind:'pay',status:'succeeded',result:{order:'one-order'}};
  };
  assert.equal((await reloaded.recover()).result.order,'one-order');
  assert.equal(storage.size,0);
});

test('explicit rejection clears the attempt so retry uses a new identifier',async()=>{
  const {Service}=browser(), ids=[];
  const service=new Service('lee',()=>{});
  service.api=async(path,body)=>{
    ids.push(body.request_id);
    if(ids.length===1)throw Object.assign(new Error('queue full'),{code:503});
    return {id:body.request_id,kind:'inventory',status:'succeeded',result:{}};
  };
  await assert.rejects(service.execute('inventory'),/queue full/);
  await service.execute('inventory');
  assert.notEqual(ids[0],ids[1]);
});

test('a slow submission displays progress and blocks overlapping clicks before its response',async()=>{
  const {Service}=browser();let respond,notice;
  const service=new Service('lee',text=>notice=text);
  service.api=(path,body)=>new Promise(resolve=>respond=()=>resolve({id:body.request_id,status:'succeeded',kind:body.kind,result:{}}));
  const first=service.execute('inventory');
  assert.equal(service.waiting,true);
  assert.match(notice,/Submitting/);
  await assert.rejects(service.execute('inventory'),/already being processed/);
  respond();await first;
  assert.equal(service.waiting,false);
});
