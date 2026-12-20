const expenseTypes=['Taxi','Hotel','Business Meal','Airfare','Parking','Office Supplies','Meeting Services','Other'];
let expenseSelection=new Set();

function expenseField(label, name, value = '', type = 'text', opts = {}) {
  const placeholder = opts.placeholder ? ` placeholder="${esc(opts.placeholder)}"` : '';
  const hint = opts.hint ? `<small class="expense-field-hint">${esc(opts.hint)}</small>` : '';
  const cls = opts.className ? ` ${opts.className}` : '';
  return `<label class="field${cls}"><span class="expense-field-label">${esc(label)}</span><input name="${name}" type="${type}" value="${esc(fieldValue(type, value ?? ''))}"${placeholder}>${hint}</label>`;
}

// Keep typed values as entered; selection only commits the explicitly chosen ID.
// Render suggestions in the page so native browser popups cannot swallow clicks.
let expenseCostSequence=0;
function expenseCostCenters(){return ''}
function expenseCostField(value=''){
 const id='expense-cost-'+(++expenseCostSequence);
 return expenseField('Cost center','department',value).replace('<input ',`<input data-cost-center role="combobox" aria-autocomplete="list" aria-expanded="false" aria-controls="${id}" autocomplete="off" `).replace('</label>',`<div id="${id}" class="cost-center-options" role="listbox" hidden></div></label>`)
}
function closeCostOptions(input){const list=document.getElementById(input.getAttribute('aria-controls'));if(list)list.hidden=true;input.setAttribute('aria-expanded','false');input.removeAttribute('aria-activedescendant')}
function showCostOptions(input){
 const list=document.getElementById(input.getAttribute('aria-controls'));if(!list)return;
 const query=input.value.trim().toLocaleLowerCase();
 const rows=S.departments.filter(d=>!query||(d.id+' '+d.name).toLocaleLowerCase().includes(query));
 list.innerHTML=rows.map((d,i)=>`<button type="button" role="option" aria-selected="false" id="${list.id}-${i}" data-cost-option="${esc(d.id)}">${esc(d.id)} <span>${esc(d.name)}</span></button>`).join('');
 list.hidden=!rows.length;input.setAttribute('aria-expanded',String(!!rows.length));input.removeAttribute('aria-activedescendant')
}
function commitCostOption(input,option){input.value=option.dataset.costOption;input.dispatchEvent(new Event('input',{bubbles:true}));input.dispatchEvent(new Event('change',{bubbles:true}));closeCostOptions(input);input.focus()}
document.addEventListener('focusin',e=>{if(e.target.matches('[data-cost-center]'))showCostOptions(e.target)});
document.addEventListener('input',e=>{if(e.target.matches('[data-cost-center]'))showCostOptions(e.target)});
document.addEventListener('focusout',e=>{if(e.target.matches('[data-cost-center]'))closeCostOptions(e.target)});
document.addEventListener('pointerdown',e=>{if(e.target.closest('[data-cost-option]'))e.preventDefault()});
document.addEventListener('click',e=>{const option=e.target.closest('[data-cost-option]');if(!option)return;const input=option.closest('.field').querySelector('[data-cost-center]');commitCostOption(input,option)});
document.addEventListener('keydown',e=>{
 const input=e.target;if(!input.matches('[data-cost-center]'))return;
 const list=document.getElementById(input.getAttribute('aria-controls'));
 if(e.key==='Escape'){e.preventDefault();closeCostOptions(input);return}
 if(e.key==='ArrowDown'||e.key==='ArrowUp'){
  e.preventDefault();if(list.hidden)showCostOptions(input);
  const options=[...list.querySelectorAll('[data-cost-option]')];if(!options.length)return;
  let i=options.findIndex(o=>o.id===input.getAttribute('aria-activedescendant'));
  i=e.key==='ArrowDown'?(i+1)%options.length:(i<=0?options.length-1:i-1);
  options.forEach((o,n)=>o.setAttribute('aria-selected',String(n===i)));input.setAttribute('aria-activedescendant',options[i].id);options[i].scrollIntoView({block:'nearest'});return
 }
 if(e.key==='Enter'&&!list.hidden){const option=list.querySelector('[aria-selected="true"]');if(option){e.preventDefault();commitCostOption(input,option)}}
});

function expenseValue(row,text='amount',numeric='cents'){return Object.hasOwn(row||{},text)?row[text]??'':typeof row?.[numeric]==='number'?(row[numeric]/100).toFixed(2):row?.[numeric]??''}

function reportHeader(id){
  const r=S.expenses.find(r=>r.id===id);
  modal(
    r?'Report details':'Create New Report',
    expenseField('Report name','name',r?.name||'','text',{placeholder:'e.g. Autumn workshop travel & supplies'})
    +expenseField('Report total (USD)','total_amount',expenseValue(r,'total_amount','total_cents'),'text',{placeholder:'e.g. 425.00'})
    +'<label class="field"><span class="expense-field-label">Business purpose</span><textarea name="purpose" placeholder="Summarize the event, trip, or operational purpose for this report">'+esc(r?.purpose??'')+'</textarea></label>',
    async f=>{
      const saved=await api('/api/action/expenses/'+(r?'header':'create'),{...(r?{id:r.id,version:r.version}:{}),name:f.get('name'),purpose:f.get('purpose'),total_amount:f.get('total_amount')});
      expenseReportId=saved.id;
      expenseSelection.clear();
    },
    r?'Save':'Create Report'
  );
}

function expenseEntry(r,item){
  const editable=r.owner===S.me.id&&['draft','returned'].includes(r.status);
  modal(
    item?'Expense details':'New Expense',
    `<div class="expense-entry-layout"><div class="expense-entry-fields">${expenseField('Expense type','category',item?.category??'','text',{placeholder:'e.g. Meeting Services'})}${expenseField('Transaction date','date',item?.date??'','date')}${expenseField('Vendor','vendor',item?.vendor??'','text',{placeholder:'e.g. Campus Print Shop'})}${expenseField('Business purpose','description',item?.description??'','text',{placeholder:'e.g. Printed handouts'})}${expenseField('Amount (USD)','amount',expenseValue(item),'text',{placeholder:'e.g. 85.00'})}</div><div class="expense-receipt-panel"><h3>Receipt</h3>${item?.receipt?links([item.receipt]):'<div class="receipt-drop-label">Attach a receipt to this expense</div>'}${editable?`<label class="field">Upload receipt${fileControl('files','','Choose receipt')}</label>`:''}</div></div>`,
    async(f,form)=>{
      if(!editable)return;
      const receipts=await files(form);
      await api('/api/action/expenses/entry',{id:r.id,version:r.version,item:{...(item?.id?{id:item.id}:{}),description:f.get('description'),vendor:f.get('vendor'),category:f.get('category'),date:f.get('date'),amount:f.get('amount'),receipt:receipts[0]||item?.receipt||null}});
    },
    editable?'Save Expense':'Close'
  );
  const d=$('dialog');
  d.classList.add('expense-entry-dialog');
  if(!editable)d.querySelectorAll('input,select,textarea').forEach(el=>el.disabled=true);
}

function allocateExpenses(r,report=false){const items=report?[]:r.items.filter(i=>expenseSelection.has(i.id));if(!report&&!items.length)throw Error('Select expenses to allocate');const initial=report?r.allocations:items.length===1?items[0].allocations:[];const row=(a={})=>`<div class="allocation">${expenseCostField(a.department??'')}${expenseField('Value','allocation',Object.hasOwn(a,'percent')?a.percent:Object.hasOwn(a,'basis_points')?a.basis_points/100:expenseValue(a))}<button type="button" class="remove-allocation">Remove</button></div>`;modal(report?'Report allocations':'Allocate Expenses',expenseCostCenters()+`<label class="field">Allocate by<select name="mode"><option value="amount">Amount</option><option value="percent">Percentage</option></select></label><div id="entry-allocations">${(initial?.length?initial:[{}]).map(row).join('')}</div><button type="button" id="add-entry-allocation">Add Allocation</button>`,async(f,form)=>{const mode=f.get('mode'),rows=[...form.querySelectorAll('.allocation')].map(el=>({department:el.querySelector('[name=department]').value,[mode==='percent'?'percent':'amount']:el.querySelector('[name=allocation]').value}));await api('/api/action/expenses/'+(report?'report_allocations':'allocate'),{id:r.id,version:r.version,items:items.map(i=>i.id),mode,allocations:rows})});const d=$('dialog');d.querySelector('[name=mode]').value=(report?r.allocation_mode:items[0]?.allocation_mode)||'amount';const bind=()=>d.querySelectorAll('.remove-allocation').forEach(b=>b.onclick=()=>b.parentElement.remove());bind();d.querySelector('#add-entry-allocation').onclick=()=>{d.querySelector('#entry-allocations').insertAdjacentHTML('beforeend',row());bind()}}
function selectedExpenses(r){const ids=r.items.filter(i=>expenseSelection.has(i.id)).map(i=>i.id);if(!ids.length)throw Error('Select expense items first');return ids}
document.addEventListener('change',e=>{if(e.target.matches('[data-select-expense]')){if(e.target.checked)expenseSelection.add(e.target.dataset.selectExpense);else expenseSelection.delete(e.target.dataset.selectExpense)}if(e.target.id==='select-all-expenses'){const r=S.expenses.find(r=>r.id===expenseReportId);expenseSelection=e.target.checked?new Set(r.items.map(i=>i.id)):new Set();draw()}});
document.addEventListener('click',async e=>{const b=e.target.closest('[data-expense-op]');if(!b)return;try{const r=S.expenses.find(r=>r.id===expenseReportId),op=b.dataset.expenseOp;if(op==='add')return expenseEntry(r);if(op==='header')return reportHeader(r.id);if(op==='allocate')return allocateExpenses(r);if(op==='combine'||op==='available-list')return;const items=selectedExpenses(r);if(op==='move')return moveExpenses(r,items);if(op==='edit'){if(items.length!==1)throw Error('Select one expense to edit');return expenseEntry(r,r.items.find(i=>i.id===items[0]))}if(op==='copy'){await act('expenses/copy',{id:r.id,version:r.version,items});expenseSelection.clear();draw()}if(op==='remove')modal('Delete Expenses',`<p>Delete ${items.length} selected expense(s) from this report?</p>`,async()=>{await api('/api/action/expenses/remove',{id:r.id,version:r.version,items});expenseSelection.clear()},'Delete')}catch(err){toast(err.message)}});

function moveExpenses(r,items){const targets=S.expenses.filter(x=>x.id!==r.id&&x.owner===S.me.id&&['draft','returned'].includes(x.status));modal('Move Expenses',choose('Move to','target',[{id:'new',name:'New Report'},{id:'available',name:'Available Expenses'},...targets])+field('New report name','new_name'),async(f,form)=>{if(f.get('target')==='available'){await api('/api/action/expenses/available',{id:r.id,version:r.version,items});expenseSelection.clear();return}const target=targets.find(x=>x.id===f.get('target'));await api('/api/action/expenses/move',{id:r.id,version:r.version,items,...(target?{target:target.id,target_version:target.version}:{new_name:f.get('new_name')})});expenseSelection.clear() },'Move');const select=$('dialog [name=target]'),input=$('dialog [name=new_name]');select.onchange=()=>{input.parentElement.hidden=select.value!=='new'}}

function libraryFolderMap() {
  const items = S.drive || [];
  const byId = new Map(items.map(i => [i.id, i]));
  const folderPath = parentId => {
    const parts = [];
    const seen = new Set();
    let cur = parentId ? byId.get(parentId) : null;
    while (cur && !seen.has(cur.id)) {
      seen.add(cur.id);
      parts.unshift(cur.name);
      cur = cur.parent ? byId.get(cur.parent) : null;
    }
    return parts.join(' / ');
  };
  const map = new Map();
  for (const item of items) {
    if (item.type !== 'file' || item.deleted) continue;
    const folder = folderPath(item.parent);
    if (!folder) continue;
    for (const v of (item.versions || [])) {
      if (v.file && !map.has(v.file)) map.set(v.file, folder);
    }
  }
  return map;
}

function formatLibrarySize(bytes) {
  if (typeof bytes !== 'number' || Number.isNaN(bytes)) return '';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function libraryExtInfo(fileName) {
  const ext = (String(fileName || '').split('.').pop() || '').toLowerCase();
  const label = ext && ext.length <= 5 ? ext.toUpperCase() : 'FILE';
  if (ext === 'pdf') return { label, cls: 'ext-pdf' };
  if (['png', 'jpg', 'jpeg', 'webp', 'gif', 'svg'].includes(ext)) return { label, cls: 'ext-img' };
  if (['xlsx', 'xls', 'csv', 'ods'].includes(ext)) return { label, cls: 'ext-sheet' };
  if (['doc', 'docx', 'txt', 'md'].includes(ext)) return { label, cls: 'ext-doc' };
  return { label, cls: '' };
}

function libraryPickerMarkup(selectedIds) {
  const selected = new Set(selectedIds || []);
  const folders = libraryFolderMap();
  const list = [...(S.files || [])].sort((a, b) => String(a.name || '').localeCompare(String(b.name || ''), undefined, { sensitivity: 'base' }));
  const rows = list.map(file => {
    const folder = folders.get(file.id) || '';
    const ext = libraryExtInfo(file.name);
    const size = formatLibrarySize(file.size);
    const searchText = `${file.name || ''} ${folder}`.toLocaleLowerCase();
    const isChecked = selected.has(file.id);
    return `<label class="expense-library-row${isChecked ? ' is-selected' : ''}" data-library-row data-file-name="${esc(file.name)}" data-search-text="${esc(searchText)}"><input type="checkbox" name="existing_files" value="${esc(file.id)}"${isChecked ? ' checked' : ''}><span class="expense-file-ext ${ext.cls}">${esc(ext.label)}</span><span class="expense-file-info"><span class="expense-file-name">${esc(file.name)}</span>${folder ? `<span class="expense-file-folder">${esc(folder)}</span>` : ''}</span>${size ? `<span class="expense-file-size">${esc(size)}</span>` : ''}</label>`;
  }).join('');
  const emptyList = list.length
    ? '<div class="expense-library-empty" data-library-empty hidden>No library files match your filter.</div>'
    : '<div class="expense-library-empty" data-library-empty>No files are currently in your library. Upload supporting files below instead.</div>';
  return `<div class="expense-library-field" data-library-picker><div class="expense-library-head"><label for="library-file-search">Supporting files in your library</label><span class="expense-library-meta" data-library-meta>${list.length} files · ${selected.size} selected</span></div><div class="expense-library-box"><div class="expense-library-searchbar">${expenseIcon('search')}<input id="library-file-search" type="search" class="expense-library-search" data-library-search placeholder="Filter by file name or folder…" aria-label="Filter supporting files in your library" autocomplete="off"><button type="button" class="expense-library-clear" data-library-clear hidden>Clear</button></div><div class="expense-library-selected" data-library-selected hidden></div><div class="expense-library-list" role="group" aria-label="Library files">${rows}${emptyList}</div></div></div>`;
}

function bindLibraryPicker(dialogEl) {
  const picker = dialogEl.querySelector('[data-library-picker]');
  if (!picker) return;
  const search = picker.querySelector('[data-library-search]');
  const clearBtn = picker.querySelector('[data-library-clear]');
  const meta = picker.querySelector('[data-library-meta]');
  const selectedBar = picker.querySelector('[data-library-selected]');
  const emptyEl = picker.querySelector('[data-library-empty]');
  const rows = [...picker.querySelectorAll('[data-library-row]')];

  const sync = () => {
    const term = search.value.trim().toLocaleLowerCase();
    const tokens = term ? term.split(/\s+/).filter(Boolean) : [];
    let visibleCount = 0;
    const chosen = [];
    for (const row of rows) {
      const text = row.dataset.searchText || '';
      const matched = !tokens.length || tokens.every(t => text.includes(t));
      row.hidden = !matched;
      if (matched) visibleCount += 1;
      const box = row.querySelector('input[type="checkbox"]');
      row.classList.toggle('is-selected', Boolean(box?.checked));
      if (box?.checked) chosen.push({ id: box.value, name: row.dataset.fileName || box.value, box });
    }
    clearBtn.hidden = !search.value.length;
    if (rows.length) {
      emptyEl.hidden = visibleCount > 0;
      if (visibleCount === 0) emptyEl.textContent = `No library files match “${search.value.trim()}”.`;
    }
    const countLabel = tokens.length ? `${visibleCount} of ${rows.length} shown` : `${rows.length} ${rows.length === 1 ? 'file' : 'files'}`;
    meta.textContent = `${countLabel} · ${chosen.length} selected`;
    selectedBar.hidden = chosen.length === 0;
    selectedBar.innerHTML = chosen.map(item =>
      `<span class="expense-library-chip"><span title="${esc(item.name)}">${esc(item.name)}</span><button type="button" data-library-remove="${esc(item.id)}" aria-label="Remove ${esc(item.name)}">×</button></span>`
    ).join('');
  };

  search.addEventListener('input', sync);
  search.addEventListener('keydown', e => {
    if (e.key === 'Enter') e.preventDefault();
  });
  clearBtn.addEventListener('click', () => {
    search.value = '';
    sync();
    search.focus();
  });
  picker.addEventListener('change', e => {
    if (e.target.matches('input[name="existing_files"]')) sync();
  });
  selectedBar.addEventListener('click', e => {
    const btn = e.target.closest('[data-library-remove]');
    if (!btn) return;
    const id = btn.dataset.libraryRemove;
    const row = rows.find(r => r.querySelector('input[name="existing_files"]')?.value === id);
    const box = row?.querySelector('input[name="existing_files"]');
    if (box) {
      box.checked = false;
      sync();
    }
  });
  sync();
}

function accountQueryPanel() {
  if (!S.account_enquiry_available) return '';
  const rows = (S.account_queries || []).map(q =>
    `<tr><td>${esc(q.account_reference)}</td><td>${esc(q.item_reference)}</td><td>USD ${esc(q.amount)}</td><td>${pill(q.status)}</td><td>${q.status !== 'reconciled' ? `<button data-account-query="${q.id}">Open</button>` : ''}${q.response_file ? links([q.response_file]) : ''}</td></tr>`
  );
  const empty = {
    icon: 'adjustment',
    title: 'No billing adjustment notes submitted',
    description: 'Submitted billing adjustment notes will appear here.',
  };
  return `<section class="account-query-log expense-section"><div class="expense-section-head"><div class="expense-section-title"><h2>Billing adjustments</h2><span class="expense-count-badge">${rows.length}</span></div><button class="expense-secondary-btn" data-account-query>New adjustment note</button></div>${expenseTable(['Invoice / statement', 'Line or docket ref', 'Amount', 'Status', 'Actions'], rows, empty)}</section>`;
}

document.addEventListener('click', e => {
  const button = e.target.closest('[data-account-query]');
  if (!button) return;
  const q = (S.account_queries || []).find(q => q.id === button.dataset.accountQuery);
  const body =
    '<div class="expense-form-grid">'
    + expenseField('Invoice or statement reference', 'account_reference', q?.account_reference || '', 'text', {
        placeholder: 'Reference number',
      })
    + expenseField('Line item or docket reference', 'item_reference', q?.item_reference || '', 'text', {
        placeholder: 'Line or item reference',
      })
    + expenseField('Supporting voucher or ledger reference', 'payment_reference', q?.payment_reference || '', 'text', {
        placeholder: 'Voucher or ledger reference',
      })
    + expenseField('Adjustment amount (USD)', 'amount', q?.amount || '', 'text', {
        placeholder: '0.00',
      })
    + '</div>'
    + expenseField('Accounting note', 'note', q?.note || '', 'text', {
        placeholder: 'Optional note',
      })
    + libraryPickerMarkup(q?.attachments || [])
    + attachment();

  modal('Billing adjustment note', body, async (f, form) => {
    const uploaded = await files(form);
    const attachments = [...new Set([...f.getAll('existing_files'), ...uploaded])];
    await act('account_queries/submit', {
      ...(q ? { id: q.id, version: q.version } : {}),
      account_reference: f.get('account_reference'),
      item_reference: f.get('item_reference'),
      payment_reference: f.get('payment_reference'),
      amount: f.get('amount'),
      note: f.get('note'),
      attachments,
    });
  }, 'Submit note');

  const d = $('dialog');
  d.classList.add('adjustment-note-dialog');
  bindLibraryPicker(d);
});
