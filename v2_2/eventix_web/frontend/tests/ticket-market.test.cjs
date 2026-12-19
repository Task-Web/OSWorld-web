const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');

test('a preloaded page waits for server start and adopts the new countdown without entering',async()=>{
  const elements=new Map();
  const el=id=>{
    if(!elements.has(id))elements.set(id,{value:'',textContent:'',disabled:false,replaceChildren(){},setAttribute(){},options:[]});
    return elements.get(id);
  };
  let snapshot={phase:'ready',now:1000,opens_at:300,closes_at:7200,active:false,requests:[]};
  const calls=[];
  class Service {
    constructor(account){this.account=account;}
    async api(path){calls.push(path);return {...snapshot,event:'Bruno Mars',account_limit:2};}
    async recover(){return null;}
  }
  let timer;
  const context=vm.createContext({document:{getElementById:el,body:{dataset:{}}},location:{pathname:'/tickets.html'},
    localStorage:{getItem:()=>null},SaleService:Service,Date:{now:()=>1000000},
    setInterval:fn=>timer=fn});
  context.window=context;
  vm.runInContext(fs.readFileSync(__dirname+'/../public/js/ticket-brand.js','utf8'),context);
  vm.runInContext(fs.readFileSync(__dirname+'/../public/js/ticket-market.js','utf8'),context);
  await new Promise(setImmediate);
  assert.match(el('saleStatus').textContent,/Waiting for/);
  assert.equal(el('enter').disabled,true);
  snapshot={...snapshot,phase:'running',opens_at:1300,closes_at:8200};
  await timer();
  assert.match(el('saleStatus').textContent,/opens in 300 seconds/);
  assert.equal(el('enter').disabled,true);
  snapshot={...snapshot,now:1301};
  await vm.runInContext('session()',context);
  assert.match(el('saleStatus').textContent,/Official sale is open/);
  assert.equal(el('enter').disabled,false);
  assert.equal(el('error').textContent,'');
  assert.equal(context.document.body.dataset.brand,'eventix');
  assert.equal(calls.filter(p=>p.includes('/enter')).length,0);
});
