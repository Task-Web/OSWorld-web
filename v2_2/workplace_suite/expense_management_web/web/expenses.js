let expenseReportId = null;

(function injectExpenseStyles() {
  if (typeof document === 'undefined' || document.getElementById('expense-ui-styles')) return;
  const style = document.createElement('style');
  style.id = 'expense-ui-styles';
  style.textContent = `
.expenses .pagehead{margin-bottom:14px}
.expenses .pagehead .expense-section-title{margin-right:auto}
.expenses .expense-section{margin-top:28px}
.expense-section-head{display:flex;align-items:center;justify-content:space-between;gap:12px;margin:0 0 12px;flex-wrap:wrap}
.expense-section-title{display:flex;align-items:center;gap:10px;min-width:0}
.expense-section-head h1,.expense-section-head h2{margin:0;font-size:21px;font-weight:500;color:#1b2836;line-height:1.25}
.expenses .pagehead .expense-section-title h1{font-size:25px;font-weight:400;color:#1b2836;margin:0}
.expense-count-badge{display:inline-flex;align-items:center;justify-content:center;min-width:24px;height:22px;padding:0 8px;border-radius:999px;background:#e8eef3;color:#415466;font-size:12px;font-weight:600}
.expense-source-caption{font-size:12.5px;color:#5a6b7c}
.expense-table-card{background:#fff;border:1px solid #d9dfe3;border-radius:6px;overflow-x:auto;box-shadow:0 1px 2px rgba(15,23,42,.04)}
.expense-table-card table{width:100%;border-collapse:collapse;min-width:650px}
.expense-table-card thead th{background:#f3f6f8;color:#3d4d5c;font-size:12px;font-weight:600;padding:12px 16px;border-bottom:1px solid #dfe5ea}
.expense-table-card tbody td{padding:15px 16px;border-bottom:1px solid #edf1f4}
.expense-table-card tbody td button+button{margin-left:6px}
.expense-table-card tbody tr:last-child td{border-bottom:0}
.expense-table-card tbody td.expense-empty-cell,.concur-report-body tbody td.expense-empty-cell{padding:20px 20px;background:#fcfdfe}
.expense-empty-state{display:flex;align-items:flex-start;gap:14px;color:#475569;text-align:left}
.expense-empty-icon{width:36px;height:36px;border-radius:8px;background:#edf4fa;color:#0070b1;display:inline-flex;align-items:center;justify-content:center;flex-shrink:0;margin-top:1px}
.expense-empty-icon svg{width:18px;height:18px;display:block}
.expense-empty-copy{flex:1;min-width:0}
.expense-empty-title{font-size:14px;font-weight:600;color:#1e293b;margin:0 0 4px}
.expense-empty-desc{font-size:13px;line-height:1.48;color:#556575;margin:0}
.expense-empty-tip{font-size:12px;line-height:1.45;color:#6b7c8d;margin:5px 0 0}
.expense-empty-action{flex-shrink:0;align-self:center}
.expense-empty-action button{font-size:12.5px;padding:7px 12px;color:#0070b1;border-color:#b8cfe0;background:#fff;font-weight:500}
.expense-empty-action button:hover{background:#f0f7fc;border-color:#0070b1}
.account-query-log [data-account-query]:not([data-account-query=""]){margin-right:8px}
.expense-secondary-btn{background:#fff;color:#063b66;border:1px solid #b8c9d8;font-weight:500;padding:8px 14px;border-radius:4px}
.expense-secondary-btn:hover{background:#f0f6fb;border-color:#0070b1;color:#0070b1}
.adjustment-note-dialog{width:min(740px,94vw);max-width:740px}
.adjustment-note-dialog>form>header{padding:15px 24px}
.adjustment-note-dialog>form>section{max-height:min(76vh,690px);padding:16px 24px}
.adjustment-note-dialog>form>footer{padding:13px 24px}
.adjustment-note-dialog .field{margin-bottom:12px}
.adjustment-note-dialog .field input{margin-top:5px;padding:7px 10px}
.adjustment-note-dialog .field:last-of-type{margin-bottom:0}
.expense-form-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px 16px;margin-bottom:12px}
.expense-form-grid .field{margin:0}
.expense-field-label{display:block;font-weight:500;color:#2c3a47}
.expenses .field input::placeholder,.expenses .field textarea::placeholder,#app.expenses ~ dialog .field input::placeholder,#app.expenses ~ dialog .field textarea::placeholder{color:#8a97a6;opacity:1}
.expense-field-hint{display:block;margin-top:4px;font-size:11.5px;line-height:1.35;color:#5e6f80}
.expense-library-field{margin-bottom:12px}
.expense-library-head{display:flex;align-items:center;justify-content:space-between;gap:10px;margin-bottom:6px;flex-wrap:wrap}
.expense-library-head label{font-size:13px;font-weight:500;color:#2c3a47;margin:0}
.expense-library-meta{font-size:12px;color:#5a6b7c}
.expense-library-box{border:1px solid #b8c4cf;border-radius:6px;background:#fff;overflow:hidden}
.expense-library-searchbar{display:flex;align-items:center;gap:8px;padding:6px 10px;border-bottom:1px solid #e2e8ee;background:#f8fafc}
.expense-library-searchbar svg{width:15px;height:15px;color:#64748b;flex-shrink:0}
.expense-library-search{flex:1;min-width:0;border:0;background:transparent;padding:3px 2px;font-size:13px;color:#1e293b;outline:none}
.expense-library-search::placeholder{color:#8a97a6}
.expense-library-clear{border:0;background:transparent;color:#0070b1;font-size:12px;font-weight:500;padding:2px 6px;border-radius:4px}
.expense-library-clear:hover{background:#e7f2fa}
.expense-library-selected{display:flex;flex-wrap:wrap;gap:6px;padding:7px 10px;border-bottom:1px solid #e7edf2;background:#f4f9fd}
.expense-library-chip{display:inline-flex;align-items:center;gap:6px;max-width:100%;padding:3px 8px;border-radius:999px;background:#e1effa;color:#0b4b78;font-size:12px;font-weight:500}
.expense-library-chip span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:220px}
.expense-library-chip button{border:0;background:transparent;color:#0b4b78;padding:0 2px;font-size:14px;line-height:1;font-weight:600}
.expense-library-chip button:hover{background:transparent;color:#062c47}
.expense-library-list{max-height:154px;overflow-y:auto;padding:2px 0}
.expense-library-row{display:flex;align-items:center;gap:10px;padding:6px 12px;cursor:pointer;border-bottom:1px solid #f1f5f8;font-size:13px;color:#1e293b}
.expense-library-row:last-child{border-bottom:0}
.expense-library-row:hover{background:#f5f9fc}
.expense-library-row.is-selected{background:#edf6fc}
.expense-library-row input[type=checkbox]{width:15px;height:15px;margin:0;flex-shrink:0;accent-color:#0070b1}
.expense-file-ext{display:inline-flex;align-items:center;justify-content:center;min-width:36px;padding:2px 5px;border-radius:4px;background:#eef2f6;color:#475569;font-size:10.5px;font-weight:700;letter-spacing:.3px;text-transform:uppercase;flex-shrink:0}
.expense-file-ext.ext-pdf{background:#feeceb;color:#a82a23}
.expense-file-ext.ext-img{background:#e7f3ec;color:#1f6a41}
.expense-file-ext.ext-sheet{background:#e6f4ea;color:#1b6e35}
.expense-file-ext.ext-doc{background:#e7f0fb;color:#1b5698}
.expense-file-info{flex:1;min-width:0;display:flex;flex-direction:column;gap:2px}
.expense-file-name{font-weight:500;color:#1e293b;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.expense-file-folder{font-size:11.5px;color:#64748b;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.expense-file-size{font-size:11.5px;color:#64748b;white-space:nowrap;flex-shrink:0}
.expense-library-empty{padding:18px 14px;text-align:center;font-size:12.5px;color:#64748b}
.expense-modal-empty{padding:16px;border-radius:6px;background:#f7f9fb;border:1px solid #dfe6ec;color:#475569;font-size:13px;line-height:1.5;margin:0}
@media(max-width:640px){.expense-form-grid{grid-template-columns:1fr}.expense-empty-state{flex-direction:column}.expense-empty-action{align-self:flex-start}}
`;
  document.head.appendChild(style);
})();

function expenseIcon(kind) {
  const icons = {
    report: '<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 3.5h7l3 3v10a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1v-12a1 1 0 0 1 1-1Z"/><path d="M12 3.5v3h3"/><path d="M7 10h6M7 13h4"/></svg>',
    card: '<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="2.5" y="4.5" width="15" height="11" rx="2"/><path d="M2.5 8.5h15"/><path d="M6 12.5h3.5"/></svg>',
    adjustment: '<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4.5 3.5h11a1 1 0 0 1 1 1v11a1 1 0 0 1-1 1h-11a1 1 0 0 1-1-1v-11a1 1 0 0 1 1-1Z"/><path d="M7 7.5h6M7 10.5h6M7 13.5h3.5"/></svg>',
    receipt: '<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 3.5h10v13l-2-1.3-1.5 1.3L10 15.2l-1.5 1.3L7 15.2 5 16.5v-13Z"/><path d="M7.5 7.5h5M7.5 10.5h3.5"/></svg>',
    search: '<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="9" cy="9" r="5.5"/><path d="m13.2 13.2 3.3 3.3"/></svg>',
  };
  return icons[kind] || icons.report;
}

function expenseEmptyBlock({ icon = 'report', title, description, tip = '', action = '' }) {
  return `<div class="expense-empty-state"><span class="expense-empty-icon">${expenseIcon(icon)}</span><div class="expense-empty-copy"><p class="expense-empty-title">${esc(title)}</p><p class="expense-empty-desc">${esc(description)}</p>${tip ? `<p class="expense-empty-tip">${esc(tip)}</p>` : ''}</div>${action ? `<div class="expense-empty-action">${action}</div>` : ''}</div>`;
}

function expenseTable(headers, rows, emptyOptions, wrapped = true) {
  const emptyHtml = `<tr><td class="expense-empty-cell" colspan="${headers.length}">${expenseEmptyBlock(emptyOptions)}</td></tr>`;
  const markup = `<table><thead><tr>${headers.map(h => `<th>${h}</th>`).join('')}</tr></thead><tbody>${rows.join('') || emptyHtml}</tbody></table>`;
  return wrapped ? `<div class="expense-table-card">${markup}</div>` : markup;
}

function expenseFinalSubmission(r){return r.final_submission??(!!r.project_id&&S.project?.lifecycle_policy==='three-milestone-v1'&&['funding_changed','closing'].includes(S.project?.phase))}
function expenseSubmissionLocked(r){return r.submission_locked??(expenseFinalSubmission(r)&&['submitted','approved','paid'].includes(r.status))}
function expenseButtons(r,detail=false){return (r.owner===S.me.id?(['draft','returned'].includes(r.status)?(detail?`<button data-report-delete="${r.id}">Delete Report</button>`:btn('Edit','expense',r.id))+btn(detail?'Submit Report':'Submit','expense-submit',r.id):r.status==='submitted'&&!expenseSubmissionLocked(r)?btn('Recall','expense-withdraw',r.id):''):'')+(r.owner!==S.me.id&&r.status==='submitted'&&r.allocations.some(a=>!r.approvals.includes(a.department)&&S.departments.find(d=>d.id===a.department)?.approvers.includes(S.me.id))?btn('Approve','expense-approve',r.id):'')+(r.owner!==S.me.id&&!expenseSubmissionLocked(r)&&['submitted','approved','payment_hold'].includes(r.status)?btn('Return','expense-return',r.id):'')+(S.me.roles.includes('finance')&&r.status==='approved'?btn('Pay','expense-pay',r.id):'')}

function expensesPage() {
  const r = S.expenses.find(r => r.id === expenseReportId);
  if (!r) {
    const activeReports = S.expenses.filter(item => item.status !== 'deleted');
    const filteredReports = activeReports.filter(match);
    const hasSearch = Boolean(query && query.trim());
    const reportRows = filteredReports.map(item =>
      `<tr><td><button class="report-name" data-report-open="${item.id}">${esc(item.name || '(Untitled report)')}</button><small class="cell-secondary">${esc(name(item.owner))}</small></td><td>USD ${esc(expenseValue(item, 'total_amount', 'total_cents'))}</td><td>${pill(item.status)}</td><td>${esc(item.note)}</td><td>${expenseButtons(item)}</td></tr>`
    );
    const reportEmpty = hasSearch && activeReports.length
      ? {
          icon: 'search',
          title: 'No matching expense reports',
          description: `No reports match “${query.trim()}”. Clear the top search box or try another report name, owner, or status.`,
        }
      : {
          icon: 'report',
          title: 'No expense reports yet',
          description: 'Use Create report above to start a draft report, group receipts or imported transactions, and route cost-center allocations for departmental approval.',
          tip: 'Draft reports remain editable until you submit them for review.',
        };
    return '<nav class="concur-nav"><strong>Manage Expenses</strong></nav>'
      + `<section class="expense-reports-section"><div class="pagehead"><div class="expense-section-title"><h1>Expense reports</h1><span class="expense-count-badge">${filteredReports.length}</span></div>${btn('Create report', 'expense')}</div>`
      + expenseTable(['Report name', 'Report total', 'Approval status', 'Comment', 'Actions'], reportRows, reportEmpty)
      + '</section>'
      + availableExpensesPage()
      + accountQueryPanel();
  }
  const editable = r.owner === S.me.id && ['draft', 'returned'].includes(r.status);
  const itemRows = r.items.map((item, i) =>
    `<tr><td><input type="checkbox" data-select-expense="${esc(item.id)}" aria-label="Select ${esc(item.description)}" ${expenseSelection.has(item.id) ? 'checked' : ''}></td><td>${item.receipt ? links([item.receipt]) : '<span class="receipt-missing">Missing receipt</span>'}</td><td>${esc(item.payment_type || 'Cash / Personal Card')}</td><td><button class="report-name" data-expense-item="${i}">${esc(item.category || item.description || '(Untitled expense)')}</button></td><td>${esc(item.vendor || '—')}<small class="cell-secondary">${esc(item.description)}</small></td><td>${esc(item.date)}</td><td>USD ${esc(expenseValue(item))}</td></tr>`
  );
  const itemEmpty = {
    icon: 'receipt',
    title: 'No expense items on this report yet',
    description: editable
      ? 'Select Add Expense to record an out-of-pocket receipt, or open Available Expenses to attach imported corporate card charges and e-receipts.'
      : 'No line items were recorded on this expense report.',
  };
  return `<nav class="concur-nav"><button data-report-back>‹ Manage Expenses</button></nav><header class="concur-report-header"><div><h1>${esc(r.name)} <span class="report-total-title">${esc(expenseValue(r, 'total_amount', 'total_cents'))}</span></h1><p class="report-purpose">${esc(r.purpose || '')}</p><p><span>${pill(r.status)}</span></p></div><div>${expenseButtons(r, true)}</div></header><div class="concur-report-tools">${editable ? '<button data-expense-op=add>Add Expense</button><button data-expense-op=available-list>Available Expenses</button><button data-expense-op=edit>Edit</button><button data-expense-op=remove>Delete</button><button data-expense-op=copy>Copy</button><button data-expense-op=allocate>Allocate</button><button data-expense-op=combine>Combine Expenses</button><button data-expense-op=move>Move to</button><button data-expense-op=header>Report Details</button>' : ''}<button data-report-allocations="${r.id}">Allocations</button><button data-report-status="${r.id}">Report status</button></div><div class="concur-report-body">${expenseTable(['<input type=checkbox id=select-all-expenses aria-label="Select all expenses">', 'Receipt', 'Payment Type', 'Expense Type', 'Vendor Details', 'Date', 'Requested'], itemRows, itemEmpty, false)}<div class="concur-total">Total requested <strong>USD ${esc(expenseValue(r, 'total_amount', 'total_cents'))}</strong></div>${r.note ? `<div class="report-comment"><strong>Comment</strong><p>${esc(r.note)}</p></div>` : ''}</div>`;
}

document.addEventListener('click', async e => {
  const b = e.target.closest('button');
  if (!b) return;
  try {
    if (b.dataset.reportOpen) { expenseReportId = b.dataset.reportOpen; draw(); }
    if (b.hasAttribute('data-report-back')) { expenseReportId = null; draw(); }
    const r = S.expenses.find(r => r.id === expenseReportId);
    if (b.dataset.reportAllocations && r.owner === S.me.id && ['draft', 'returned'].includes(r.status)) return allocateExpenses(r, true);
    if (b.dataset.reportAllocations) modal('Allocations', expenseTable(['Cost center', 'Amount', 'Approval'], r.allocations.map(a => `<tr><td>${esc(S.departments.find(d => d.id === a.department)?.name ?? a.department)}</td><td>USD ${esc(Object.hasOwn(a, 'percent') ? a.percent + '%' : Object.hasOwn(a, 'basis_points') ? a.basis_points / 100 + '%' : expenseValue(a))}</td><td>${r.approvals.includes(a.department) ? 'Approved' : 'Pending'}</td></tr>`), { icon: 'report', title: 'No cost-center allocations', description: 'No departmental allocations are assigned to this report.' }, false), async () => {}, 'Close');
    if (b.dataset.reportStatus) modal('Report status', `<p>${pill(r.status)}</p><p>Owner: ${esc(name(r.owner))}</p><p>Business purpose: ${esc(r.purpose || '—')}</p><p>${esc(r.note)}</p>${r.payment_id ? '<p>Payment reference: ' + esc(r.payment_id) + '</p>' : ''}`, async () => {}, 'Close');
    if (b.hasAttribute('data-expense-item')) { const item = r.items[Number(b.dataset.expenseItem)]; expenseEntry(r, item); }
    if (b.dataset.reportDelete) modal('Delete report', `<p>Delete “${esc(r.name)}”? This removes the draft from your active reports.</p>`, async () => { await act('expenses/action', { id: r.id, version: r.version, action: 'delete' }); expenseReportId = null; draw(); }, 'Delete report');
  } catch (e) { toast(e.message); }
});
