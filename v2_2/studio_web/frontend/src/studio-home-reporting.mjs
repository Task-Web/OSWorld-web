import {recordedTransactions,filterTransactions,summarizeTransactions} from './studio-reporting.mjs';
export function homePaymentSummary(data,currency,filters,today) {
 const receipts=filterTransactions(recordedTransactions(data),{...filters,currency},today);
 const summary=summarizeTransactions(receipts);
 const invoices=(Array.isArray(data.invoices)?data.invoices:[]).filter(i=>!i.deleted&&i.currency===currency&&!['draft','cancelled','void'].includes(i.status));
 const balance=i=>Math.max(0,Number(i.total||0)-Number(i.paid||0));
 return {...summary, receipts, outstanding:invoices.reduce((sum,i)=>sum+balance(i),0), past_due:invoices.filter(i=>i.due_date&&i.due_date<today).reduce((sum,i)=>sum+balance(i),0)};
}
