'use strict';
// A browser reload observes or resubmits the same request, never a new payment.
window.SaleService = class {
  constructor(account, notice) { this.account=account; this.notice=notice; this.waiting=false; }
  static requestId() {
    // getRandomValues also works on the task's ordinary HTTP origins.
    const bytes=crypto.getRandomValues(new Uint8Array(16));
    bytes[6]=(bytes[6]&15)|64;bytes[8]=(bytes[8]&63)|128;
    const hex=Array.from(bytes,b=>b.toString(16).padStart(2,'0')).join('');
    return `${hex.slice(0,8)}-${hex.slice(8,12)}-${hex.slice(12,16)}-${hex.slice(16,20)}-${hex.slice(20)}`;
  }
  async api(path, body) {
    const controller=new AbortController(), timer=setTimeout(()=>controller.abort(),10000);
    try {
      const r=await fetch(path,{signal:controller.signal,method:body?'POST':'GET',headers:{'Content-Type':'application/json'},body:body?JSON.stringify(body):undefined});
      const d=await r.json();if(!r.ok){const e=new Error(d.detail||'Unable to complete the request');e.code=r.status;throw e;}return d;
    } finally { clearTimeout(timer); }
  }
  key(){return 'official-request:'+this.account;}
  saved(){try{return JSON.parse(localStorage.getItem(this.key()));}catch{return null;}}
  async recover(){
    const saved=this.saved();
    if(saved) return this.execute(saved.kind,saved.payload);
    const session=await this.api('/api/tickets/session?account='+encodeURIComponent(this.account));
    const pending=session.requests.find(r=>r.status==='pending');
    if(pending)return this.watch(pending.id);
    return null;
  }
  async execute(kind,payload={}) {
    if(this.waiting)throw Error('A request is already being processed.');
    let saved=this.saved();
    if(saved&&(saved.kind!==kind||JSON.stringify(saved.payload)!==JSON.stringify(payload)))throw Error('Check the previous request before submitting another.');
    saved ||= {id:SaleService.requestId(),kind,payload};localStorage.setItem(this.key(),JSON.stringify(saved));
    this.waiting=true;this.notice('Submitting your request…');
    let r;
    try {r=await this.api('/api/tickets/requests',{account:this.account,request_id:saved.id,kind,payload});}
    catch(e){this.waiting=false;if(e.code){localStorage.removeItem(this.key());}throw e;}
    // The server may coalesce another tab's identical pending request.
    saved.id=r.id;localStorage.setItem(this.key(),JSON.stringify(saved));
    return this.watch(r.id,r);
  }
  async watch(id,initial) {
    this.waiting=true;const start=Date.now();let r=initial;
    try {
      while(!r||r.status==='pending') {
        if(Date.now()-start>=8000){this.notice('This request is still being processed. Its result is not confirmed. Check request status before trying again.');return {status:'pending',id};}
        this.notice('Processing your request…');
        await new Promise(resolve=>setTimeout(resolve,500));
        r=await this.api('/api/tickets/requests/'+encodeURIComponent(id)+'?account='+encodeURIComponent(this.account));
      }
      localStorage.removeItem(this.key());
      this.notice('');
      if(r.status==='failed'){const e=new Error(r.error);e.code=r.code;throw e;}
      return r;
    } finally {this.waiting=false;}
  }
};
