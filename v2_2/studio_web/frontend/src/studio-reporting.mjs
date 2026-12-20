import {studioDate} from './studio-datetime.mjs';
// Reporting uses recorded receipts/refunds. Invoice balances are not transactions.
export const asRows = value => Array.isArray(value) ? value : [];
const numeric = v => typeof v === 'number' && Number.isFinite(v);
const explicitNumber = (obj, names) => {
  for (const name of names) if (numeric(obj?.[name])) return obj[name];
  return null;
};
export function isoDate(value, timezone='UTC') {
  if (typeof value !== 'string') return '';
  return studioDate(value, timezone);
}
export function reportingToday(data={}, now=new Date()) {
  const day=isoDate(data.workspace?.today);
  return day || studioDate(now, data.studio_settings?.timezone || 'America/Chicago');
}

export function periodBounds(period='all', today, start='', end='') {
  const value = isoDate(today) || new Date().toISOString().slice(0,10), d = new Date(value+'T00:00:00Z');
  const date = d => d.toISOString().slice(0,10);
  if (period==='month_to_date') return {start:value.slice(0,7)+'-01',end:value};
  if (period==='year_to_date') return {start:value.slice(0,4)+'-01-01',end:value};
  if (period==='last_month') return {start:date(new Date(Date.UTC(d.getUTCFullYear(),d.getUTCMonth()-1,1))),end:date(new Date(Date.UTC(d.getUTCFullYear(),d.getUTCMonth(),0)))};
  if (period==='last_year') return {start:(d.getUTCFullYear()-1)+'-01-01',end:(d.getUTCFullYear()-1)+'-12-31'};
  if (period==='custom') {
    const a=isoDate(start),b=isoDate(end);
    return {start:a,end:b,error:!a||!b?'Choose a valid start and end date.':a>b?'Start date must be before or equal to end date.':''};
  }
  return {start:'',end:''};
}
export function recordedTransactions(data={}) {
  const timezone=data.studio_settings?.timezone||'America/Chicago';
  const invoices=asRows(data.invoices), clients=asRows(data.clients),projects=asRows(data.projects), result=new Map();
  const add=(invoice, record, assumedType) => {
    if (!record || typeof record!=='object') return;
    const status=String(record.status||'').toLowerCase();
    if (status && !['recorded','cleared','settled','paid','refunded','succeeded','complete','completed'].includes(status)) return;
    const raw=explicitNumber(record,['amount','total_amount_paid','refunded_amount']);
    if (raw===null || raw===0) return;
    const type=assumedType==='refund'||record.type==='refund'||record.kind==='refund'||raw<0?'refund':'payment';
    const amount=Math.abs(raw),date=isoDate(record.date||record.post_date||record.charge_date||record.at||record.recorded_at||record.created_at,timezone);
    if (!record.id && !(date&&record.reference)) return;
    const cid=invoice.client_id,project=projects.find(p=>p.id===invoice.project_id),client=clients.find(c=>c.id===cid);
    const fee=explicitNumber(record,['processing_fee','transaction_fee','fee_amount','fee']);
    const explicitNet=explicitNumber(record,['net_amount','net']);
    const net=explicitNet!==null?(type==='refund'?-Math.abs(explicitNet):explicitNet):fee!==null?(type==='refund'?-(amount+fee):amount-fee):null;
    const id=[invoice.id,type,record.id||[date,record.reference,raw].join('|')].join(':');
    const tax=explicitNumber(record,['tax_amount','tax']);
    const tip=explicitNumber(record,['tip_amount','tip']);
    result.set(id,{id,invoice_id:invoice.id,invoice_number:invoice.number||invoice.id,client_name:client?.name||project?.client_name||invoice.client_name||'',client_email:client?.email||project?.client_email||invoice.client_email||'',type,status:type==='refund'?'refunded':'paid',date,amount,currency:record.currency||record.transaction_currency||invoice.currency||'USD',method:record.method||record.payment_method||'Not recorded',reference:record.reference||'',fee,net,tax,tip,source_id:record.id||'',source_record:record});
  };
  for (const invoice of invoices) {
    if (!invoice?.id) continue;
    for (const row of asRows(invoice.payments)) add(invoice,row,'payment');
    for (const row of asRows(invoice.refunds)) add(invoice,row,'refund');
  }
  // This is an optional explicit Studio payment feed, never arbitrary bank rows.
  for(const row of asRows(data.studio_transactions)) {
    const invoice=invoices.find(i=>i.id===row.invoice_id);
    if(invoice) add(invoice,row,row.type==='refund'?'refund':'payment');
  }
  return [...result.values()].sort((a,b)=>b.date.localeCompare(a.date)||a.id.localeCompare(b.id));
}
export function filterTransactions(rows, filters={}, today) {
  const bounds=periodBounds(filters.period,today,filters.start,filters.end);
  if(bounds.error) return [];
  return rows.filter(r=>(!filters.currency||filters.currency==='all'||r.currency===filters.currency)&&(!filters.status||filters.status==='all'||r.status===filters.status)&&(!bounds.start||r.date&&r.date>=bounds.start)&&(!bounds.end||r.date&&r.date<=bounds.end));
}
export function filterInvoices(invoices,filters={},today) {
  const bounds=periodBounds(filters.period,today,filters.start,filters.end);
  if(bounds.error)return [];
  return asRows(invoices).filter(i=>{
    if(i.deleted)return false;
    const at=isoDate(i.sent_at||i.issued_at||i.created_at,filters.timezone||'UTC');
    const status=filters.status;
    return (!filters.currency||filters.currency==='all'||i.currency===filters.currency)&&(!status||status==='all'||(status==='outstanding'?!['draft','paid','cancelled','void'].includes(i.status)&&Number(i.total||0)>Number(i.paid||0):i.status===status))&&(!bounds.start||at&&at>=bounds.start)&&(!bounds.end||at&&at<=bounds.end);
  });
}
export function summarizeTransactions(rows) {
  const payments=rows.filter(r=>r.type==='payment'), refunds=rows.filter(r=>r.type==='refund');
  const sum=(rs,k)=>rs.reduce((s,r)=>s+(numeric(r[k])?r[k]:0),0);
  const gross=sum(payments,'amount'),refunded=sum(refunds,'amount'),netKnown=rows.every(r=>r.net!==null);
  const methods={},months={};
  for(const row of rows){
    const sign=row.type==='refund'?-1:1;
    methods[row.method]=(methods[row.method]||0)+sign*row.amount;
    if(row.date){const month=row.date.slice(0,7);months[month]=(months[month]||0)+sign*row.amount;}
  }
  return {gross,refunded,after_refunds:gross-refunded,net:netKnown?sum(rows,'net'):null,fees_known_count:rows.filter(r=>r.fee!==null).length,net_known_count:rows.filter(r=>r.net!==null).length,tips:sum(payments,'tip'),tips_known_count:payments.filter(r=>r.tip!==null).length,tax:sum(payments,'tax'),tax_known_count:payments.filter(r=>r.tax!==null).length,methods,months};
}
export const CSV_HEADERS=['Client Name','Client Email','Invoice #','Type','Payment Method','Refunded Amount','Total Amount Paid','Transaction Fee','Net Amount','Tax Amount','Charge Date','Tip','Currency','Reference','Status'];
export function transactionCsvRecords(rows){return rows.map(r=>[r.client_name,r.client_email,r.invoice_number,r.type==='refund'?'Refund':'Payment',r.method,r.type==='refund'?r.amount:0,r.type==='payment'?r.amount:0,r.fee??'',r.net??'',r.tax??'',r.date,r.tip??'',r.currency,r.reference,r.status]);}
export function csvText(headers,records){const quote=v=>'"'+String(v??'').replaceAll('"','""')+'"';return '\ufeff'+[headers,...records].map(row=>row.map(quote).join(',')).join('\r\n');}
