function expenseSourceTypes(item){return (item.combined_originals||[item]).map(i=>i.source||'manual')}
function canCombine(items){const entries=items.flatMap(i=>i.combined_originals||[i]),types=entries.map(i=>i.source||'manual');return items.length>1&&new Set(types).size===types.length&&new Set(entries.map(i=>[i.cents,i.date,(i.vendor||'').trim().toLowerCase()].join('|'))).size===1}
function updateExpenseToolbar(){if(app!=='expenses')return;const r=S.expenses.find(r=>r.id===expenseReportId);if(!r)return;const items=r.items.filter(i=>expenseSelection.has(i.id));const all=document.querySelector('#select-all-expenses');if(all){all.checked=r.items.length>0&&items.length===r.items.length;all.indeterminate=items.length>0&&items.length<r.items.length}document.querySelectorAll('[data-expense-op]').forEach(b=>{const op=b.dataset.expenseOp;if(op==='combine')b.disabled=!canCombine(items);if(op==='edit')b.disabled=items.length!==1;if(['remove','allocate','move'].includes(op))b.disabled=!items.length;if(op==='copy')b.disabled=!items.length||items.some(i=>expenseSourceTypes(i).some(t=>t!=='manual'))})}

function availableExpensesPage() {
  const rows = (S.available_expenses || []).map(a =>
    `<tr><td>${esc(a.source === 'card' ? 'Corporate Card' : a.source === 'ereceipt' ? 'E-Receipt' : 'Cash')}</td><td>${esc(a.item.vendor)}</td><td>${esc(a.item.date)}</td><td>USD ${esc(expenseValue(a.item))}</td><td><button data-available-add="${a.id}">Move to report</button>${a.item.receipt ? links([a.item.receipt]) : ''}</td></tr>`
  );
  const empty = {
    icon: 'card',
    title: 'No unassigned expenses waiting to be claimed',
    description: 'Imported corporate card charges, synced e-receipts, and expenses moved out of a draft report appear here automatically until you assign them to a report.',
    tip: 'For manual cash or personal card purchases, open a draft report and choose Add Expense.',
  };
  return `<section class="available-expenses expense-section"><div class="expense-section-head"><div class="expense-section-title"><h2>Available Expenses</h2><span class="expense-count-badge">${rows.length}</span></div><span class="expense-source-caption">Corporate card feeds, e-receipts &amp; unassigned items</span></div>${expenseTable(['Expense source', 'Vendor', 'Date', 'Amount', 'Actions'], rows, empty)}</section>`;
}

function addAvailable(r) {
  const list = S.available_expenses || [];
  modal(
    'Available Expenses',
    list.length
      ? `<p>Select expenses to add to ${esc(r.name)}.</p>${list.map(a => `<label class="available-row"><input type="checkbox" name="items" value="${a.id}"> ${esc(a.item.vendor)} · ${esc(a.source === 'card' ? 'Corporate Card' : a.source === 'ereceipt' ? 'E-Receipt' : a.source)} · USD ${esc(expenseValue(a.item))} · ${esc(a.item.date)}</label>`).join('')}`
      : '<p class="expense-modal-empty">No unassigned corporate card transactions or e-receipts are waiting right now. Imported charges and items released from draft reports appear here automatically.</p>',
    async f => {
      await api('/api/action/expenses/add_available', { id: r.id, version: r.version, items: f.getAll('items') });
    },
    'Add to Report'
  );
  if (!list.length) {
    const submit = $('dialog [type=submit]');
    if (submit) submit.disabled = true;
  }
}

document.addEventListener('change', e => {
  if (e.target.matches('[data-select-expense],#select-all-expenses')) updateExpenseToolbar();
});

document.addEventListener('click', async e => {
  const b = e.target.closest('button');
  if (!b) return;
  try {
    if (b.dataset.expenseOp === 'available-list') addAvailable(S.expenses.find(r => r.id === expenseReportId));
    if (b.dataset.expenseOp === 'combine') {
      const r = S.expenses.find(r => r.id === expenseReportId), items = r.items.filter(i => expenseSelection.has(i.id));
      if (!canCombine(items)) throw Error('Select matching expenses from different sources');
      modal('Combine Expenses', `<p>Match these ${items.length} records as one transaction of USD ${(items[0].cents / 100).toFixed(2)}. The corporate card amount takes precedence; receipt information is retained.</p>`, async () => {
        await api('/api/action/expenses/combine', { id: r.id, version: r.version, items: items.map(i => i.id) });
        expenseSelection.clear();
      }, 'Combine');
    }
    if (b.dataset.availableAdd) {
      const a = S.available_expenses.find(x => x.id === b.dataset.availableAdd);
      const reports = S.expenses.filter(r => r.owner === S.me.id && ['draft', 'returned'].includes(r.status));
      modal(
        'Move to Report',
        reports.length
          ? choose('Report', 'report', reports)
          : '<p class="expense-modal-empty">No draft or returned expense reports are available. Create a report first, then move this expense into it.</p>',
        async f => {
          const r = reports.find(r => r.id === f.get('report'));
          if (!r) throw Error('Create a report first');
          await api('/api/action/expenses/add_available', { id: r.id, version: r.version, items: [a.id] });
        },
        'Move'
      );
      if (!reports.length) {
        const submit = $('dialog [type=submit]');
        if (submit) submit.disabled = true;
      }
    }
  } catch (e) { toast(e.message); }
});
