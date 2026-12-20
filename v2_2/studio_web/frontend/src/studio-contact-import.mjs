/** Documented CSV contacts import. Source: Pixieset Help 13649905611789. */
export const CONTACT_TEMPLATE_HEADERS=['First name','Last name','Email','Phone','Address','Company','Website','Notes'];
const key=value=>String(value??'').replace(/^\ufeff/,'').trim().toLowerCase().replace(/[_-]/g,' ').replace(/\s+/g,' ');
export function contactRowsFromCsv(records){
 if(!Array.isArray(records)||records.length<2||!Array.isArray(records[0]))throw new Error('Choose a CSV with an Email column and at least one contact.');
 const headers=records[0].map(key),emailColumns=headers.map((h,i)=>['email','email address','e mail'].includes(h)?i:-1).filter(i=>i>=0);
 if(emailColumns.length!==1)throw new Error('The CSV needs exactly one Email column.');
 if(records.length>1001)throw new Error('Import at most 1000 contacts at a time.');
 return records.slice(1).map((row,index)=>{
  if(!Array.isArray(row)||row.length>headers.length)throw new Error('Check the number of columns on CSV row '+(index+2)+'.');
  const get=(...names)=>{for(const name of names){const i=headers.indexOf(name);if(i>=0&&String(row[i]??'').trim())return String(row[i]).trim()}return ''};
  const email=String(row[emailColumns[0]]??'').trim();if(!/^[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+$/.test(email))throw new Error('Enter a valid email on CSV row '+(index+2)+'.');
  const name=get('name','full name','contact name')||[get('first name','firstname','given name'),get('last name','lastname','surname','family name')].filter(Boolean).join(' ');
  const address=get('address','mailing address','full address')||[get('street address','address line 1','address 1'),get('address line 2','address 2'),get('city'),get('state','province'),get('postal code','zip code','zip'),get('country')].filter(Boolean).join(', ');
  return {name,email,phone:get('phone','phone number','mobile'),address,type:(get('type','contact type')||'client').toLowerCase(),company:get('company','company name'),website:get('website','website url'),notes:get('notes','private notes')};
 });
}
export function contactImportSummary(result){const imported=result?.imported_count??result?.clients?.length??0,skipped=result?.skipped_count??0;return `Imported ${imported} contact${imported===1?'':'s'}${skipped?`; skipped ${skipped} duplicate email address${skipped===1?'':'es'}`:''}.`}
