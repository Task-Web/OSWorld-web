'use strict';

const $ = id => document.getElementById(id);
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({
  '&': '&amp;',
  '<': '&lt;',
  '>': '&gt;',
  '"': '&quot;',
  "'": '&#39;',
}[c]));

const money = c => new Intl.NumberFormat('en-AU', {
  style: 'currency',
  currency: 'AUD',
}).format((c || 0) / 100);

const initials = name => String(name || '')
  .trim()
  .split(/\s+/)
  .filter(Boolean)
  .slice(0, 2)
  .map(x => x[0].toUpperCase())
  .join('') || 'EB';

const fmtBsb = b => {
  const s = String(b || '').replace(/\s+/g, '');
  return /^\d{6}$/.test(s) ? s.slice(0, 3) + '-' + s.slice(3) : s;
};

const fmtTime = v => {
  if (!v) return '';
  const d = new Date(v);
  if (isNaN(d)) return String(v);
  return new Intl.DateTimeFormat('en-AU', {
    timeZone: 'Australia/Sydney',
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
    hour12: true,
  }).format(d);
};

const fmtDate = v => {
  if (!v) return '';
  const d = new Date(v);
  if (isNaN(d)) return '';
  return new Intl.DateTimeFormat('en-AU', {
    timeZone: 'Australia/Sydney',
    day: 'numeric',
    month: 'short',
    year: 'numeric',
  }).format(d);
};

let state;
let payee;
let draft;
let submitting = false;
let lastStateJson = '';
let lastRenderedStateJson = '';
let activityFilter = 'all';
let activityQuery = '';
let payeeCheckNotice = '';

function updateSidebarUser() {
  const people = state?.people || [];
  const me = people.find(p => p.id === state?.identity);
  const displayName = me?.name || 'Alex Morgan';
  if ($('aside-name')) $('aside-name').textContent = displayName;
  if ($('aside-avatar')) $('aside-avatar').textContent = initials(displayName);
}

function balanceMetrics() {
  const available = state?.accounts?.[0]?.balance_cents || 0;
  const pending = (state?.transactions || [])
    .filter(t => t.status === 'pending' && t.direction !== 'incoming')
    .reduce((sum, t) => sum + (t.amount_cents || 0), 0);
  return { available, pending, current: available + pending };
}

async function fetchState() {
  const response = await fetch('/api/state');
  if (!response.ok) throw Error('Account unavailable');
  const raw = await response.text();
  state = JSON.parse(raw);
  lastStateJson = raw;
  updateSidebarUser();
  return raw;
}

async function load() {
  await fetchState();
  render();
}

function navigate(path) {
  history.pushState({}, '', path);
  render();
  if (
    path.includes('accounts') ||
    path.includes('activity') ||
    path.endsWith('/pay_anyone')
  ) {
    fetchState()
      .then(raw => {
        if (location.pathname === path && raw !== lastRenderedStateJson) {
          render();
        }
      })
      .catch(() => {});
  }
}

onpopstate = () => render();
document.querySelectorAll('aside a').forEach(a => {
  a.onclick = e => {
    e.preventDefault();
    payeeCheckNotice = '';
    navigate(a.pathname);
  };
});

function heading(title) {
  return (
    '<div class="heading">' +
    '<button type="button" id="back" aria-label="Back">←</button>' +
    '<h1>' + esc(title) + '</h1>' +
    '<span class="spacer"></span>' +
    '</div>'
  );
}

function attachBack(target = '/banking/accounts') {
  if ($('back')) $('back').onclick = () => navigate(target);
}

function stepper(step) {
  const steps = ['Select Payee', 'Payment Details', 'Confirm Transfer'];
  return (
    '<ol class="stepper" aria-label="Transfer progress">' +
    steps.map((label, idx) => {
      const n = idx + 1;
      const cls = n < step ? 'done' : n === step ? 'current' : '';
      const sep = idx < steps.length - 1 ? '<li class="step-sep" aria-hidden="true"></li>' : '';
      return (
        '<li class="' + cls + '">' +
        '<span class="step-num">' + (n < step ? '✓' : n) + '</span>' +
        '<span>' + esc(label) + '</span>' +
        '</li>' + sep
      );
    }).join('') +
    '</ol>'
  );
}

function payeeCard() {
  return (
    '<header>' +
    '<span class="avatar">' + esc(initials(payee.name)) + '</span>' +
    '<h2>' + esc(payee.name) + '</h2>' +
    (draft ? '<span class="amount">' + money(Math.round(Number(draft.amount) * 100)) + '</span>' : '') +
    '</header>' +
    '<div class="details">' +
    '<div class="row"><span>BSB</span><span>' + esc(fmtBsb(payee.bsb)) + '</span></div>' +
    '<div class="row"><span>Account Number</span><span>' + esc(payee.account) + '</span></div>' +
    '</div>'
  );
}

function txDisplayName(t) {
  if (t.direction === 'incoming') return t.payer_name || 'Incoming transfer';
  return (
    t.payee_name ||
    state?.payees?.find(p => p.id === t.payee)?.name ||
    t.payee ||
    'Transfer'
  );
}

function sortedTransactions() {
  return (state?.transactions || [])
    .slice()
    .sort((a, b) => (b.posted_at || b.submitted_at || '').localeCompare(a.posted_at || a.submitted_at || ''));
}

function renderTransactionRows(rows, emptyHtml) {
  if (!rows.length) {
    return emptyHtml || '<p class="muted">No account activity recorded yet.</p>';
  }
  return rows.map(t => {
    const isIncoming = t.direction === 'incoming';
    const isPending = t.status === 'pending';
    const statusLabel = isPending
      ? 'Pending · Osko processing'
      : t.status === 'posted'
        ? 'Processed'
        : t.status || 'Processed';
    const statusCls = isPending ? 'pending' : 'processed';
    const timestamp = fmtTime(t.posted_at || t.submitted_at || '');
    return (
      '<article class="transaction" data-payment="' + esc(t.id) + '">' +
      '<div>' +
      '<h3>' + esc(txDisplayName(t)) + '</h3>' +
      (t.purpose ? '<span class="tx-purpose">' + esc(t.purpose) + '</span>' : '') +
      '<div class="tx-meta">' +
      '<span class="status-badge ' + statusCls + '">' + esc(statusLabel) + '</span>' +
      (timestamp ? '<span>' + esc(timestamp) + '</span>' : '') +
      '</div>' +
      '</div>' +
      '<div class="right' + (isIncoming ? ' credit' : '') + '">' +
      (isIncoming ? '+' : '−') + money(t.amount_cents) +
      '</div>' +
      '</article>'
    );
  }).join('');
}

function accounts() {
  const { available, pending, current } = balanceMetrics();
  const clockDate = fmtDate(state?.clock);
  const recent = sortedTransactions().slice(0, 8);

  $('main').innerHTML =
    '<div class="page-top">' +
    '<div><h1>Accounts</h1><p class="page-sub">Personal Internet Banking · AUD</p></div>' +
    (clockDate ? '<span class="clock-pill">' + esc(clockDate) + '</span>' : '') +
    '</div>' +
    '<section class="account-card" aria-label="Everyday Transaction Account">' +
    '<div class="account-head">' +
    '<div><h2>Everyday Transaction Account</h2><p class="account-meta">BSB 633-108 · Account 9042 1805</p></div>' +
    '<span class="badge-osko">Osko / PayID</span>' +
    '</div>' +
    '<div class="balances">' +
    '<div class="balance-group">' +
    '<span class="balance-label">Available Balance</span>' +
    '<strong class="balance-value primary-val">' + money(available) + '</strong>' +
    '</div>' +
    '<div class="balance-group secondary">' +
    '<span class="balance-label">Current Balance</span>' +
    '<strong class="balance-value">' + money(current) + '</strong>' +
    (pending > 0 ? '<small class="pending-hint">Includes ' + money(pending) + ' pending outgoing</small>' : '') +
    '</div>' +
    '</div>' +
    '<div class="account-actions">' +
    '<a id="pay-anyone" class="btn btn-primary" href="/banking/move_money/pay_anyone">Pay Anyone</a>' +
    '<a id="activity" class="btn btn-secondary" href="/banking/activity">Activity</a>' +
    '<span class="account-footnote">Everyday Access · AUD</span>' +
    '</div>' +
    '</section>' +
    '<section class="history">' +
    '<div class="section-head">' +
    '<h2 class="section-title">Recent Activity</h2>' +
    '<a id="view-all-activity" class="text-link" href="/banking/activity">View all activity →</a>' +
    '</div>' +
    renderTransactionRows(recent) +
    '</section>';

  $('pay-anyone').onclick = e => {
    e.preventDefault();
    draft = null;
    payeeCheckNotice = '';
    navigate('/banking/move_money/pay_anyone');
  };
  $('activity').onclick = e => {
    e.preventDefault();
    navigate('/banking/activity');
  };
  $('view-all-activity').onclick = e => {
    e.preventDefault();
    navigate('/banking/activity');
  };
}

function choosePayee() {
  draft = null;
  const { available } = balanceMetrics();
  const totalPayees = (state?.payees || []).length;

  $('main').innerHTML =
    heading('Select a Payee') +
    stepper(1) +
    '<section class="from-strip" aria-label="Paying account summary">' +
    '<div class="from-strip-left">' +
    '<span class="strip-label">Paying From</span>' +
    '<span class="strip-title">Everyday Transaction Account</span>' +
    '<span class="strip-meta">BSB 633-108 · Account 9042 1805</span>' +
    '</div>' +
    '<div class="from-strip-right">' +
    '<span class="strip-label">Available Balance</span>' +
    '<span class="strip-amount">' + money(available) + '</span>' +
    '</div>' +
    '</section>' +
    '<section class="panel" aria-label="Saved payees">' +
    '<div class="panel-head">' +
    '<div class="panel-title-wrap">' +
    '<h2>Saved Payees</h2>' +
    '<span class="count-pill" id="payee-count">' + totalPayees + ' saved</span>' +
    '</div>' +
    '<button type="button" id="refresh-payees" class="btn-ghost">Refresh list</button>' +
    '</div>' +
    '<div class="search-wrap">' +
    '<svg class="search-ico" viewBox="0 0 20 20" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
    '<circle cx="9" cy="9" r="5.5"></circle><path d="M13.2 13.2L17 17"></path>' +
    '</svg>' +
    '<input class="search" aria-label="Search contacts" placeholder="Search saved payees by name, BSB or account number">' +
    '</div>' +
    '<section id="contacts"></section>' +
    '</section>' +
    '<section class="info-grid" aria-label="Pay Anyone guidance">' +
    '<article class="info-card">' +
    '<div class="info-card-head">' +
    '<svg viewBox="0 0 20 20" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
    '<path d="M10 2.5l6 2.5v4.8c0 3.7-2.5 6.8-6 7.7-3.5-.9-6-4-6-7.7V5l6-2.5z"></path><path d="M7.5 10l1.8 1.8 3.4-3.6"></path>' +
    '</svg>' +
    '<span>Saved Payees Only</span>' +
    '</div>' +
    '<p>Payments in this session can only be sent to saved payees listed on this account. Use Refresh list to check for newly saved payees.</p>' +
    '</article>' +
    '<article class="info-card">' +
    '<div class="info-card-head">' +
    '<svg viewBox="0 0 20 20" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
    '<circle cx="10" cy="10" r="7.5"></circle><path d="M10 6v4.2l2.8 1.6"></path>' +
    '</svg>' +
    '<span>Osko &amp; Fast Transfers</span>' +
    '</div>' +
    '<p>Eligible Osko transfers generally clear within minutes, 24/7. Always verify the recipient BSB, account number, and payment reference before confirming.</p>' +
    '</article>' +
    '</section>';

  const refreshPayees = async () => {
    const refreshBtn = $('refresh-payees');
    const checkBtn = $('check-payees');
    if (refreshBtn) refreshBtn.disabled = true;
    if (checkBtn) checkBtn.disabled = true;
    try {
      const raw = await fetchState();
      if (!location.pathname.includes('/move_money') || !$('contacts')) return;
      const count = (state?.payees || []).length;
      payeeCheckNotice = count === 0
        ? 'Checked just now — no saved payees are currently listed.'
        : '';
      if ($('payee-count')) $('payee-count').textContent = count + ' saved';
      draw();
      lastRenderedStateJson = raw;
    } catch {
      if (!location.pathname.includes('/move_money') || !$('contacts')) return;
      payeeCheckNotice = 'Unable to refresh saved payees right now. Please try again.';
      draw();
    } finally {
      if ($('refresh-payees')) $('refresh-payees').disabled = false;
      if ($('check-payees')) $('check-payees').disabled = false;
    }
  };

  const draw = () => {
    const contactsEl = $('contacts');
    if (!contactsEl) return;
    const input = document.querySelector('.search');
    const rawQuery = input ? input.value.trim() : '';
    const q = rawQuery.toLowerCase();
    const allPayees = state?.payees || [];

    if ($('payee-count')) $('payee-count').textContent = allPayees.length + ' saved';

    if (!allPayees.length) {
      contactsEl.innerHTML =
        '<div class="empty-state">' +
        '<div class="empty-icon" aria-hidden="true">' +
        '<svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">' +
        '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"></path>' +
        '<circle cx="9" cy="7" r="4"></circle>' +
        '<path d="M16 11l2 2 4-4"></path>' +
        '</svg>' +
        '</div>' +
        '<h3>No saved payees on file</h3>' +
        '<p class="empty-copy">No saved payees are currently listed on this account. Payments in this session can only be sent to saved payees.</p>' +
        (payeeCheckNotice ? '<p class="empty-status" id="payee-status">' + esc(payeeCheckNotice) + '</p>' : '') +
        '<div class="empty-actions">' +
        '<button type="button" id="check-payees" class="btn btn-primary">Check for Saved Payees</button>' +
        '<a id="empty-activity" class="btn btn-secondary" href="/banking/activity">View Account Activity</a>' +
        '<a id="empty-accounts" class="text-link" href="/banking/accounts">Back to Accounts</a>' +
        '</div>' +
        '</div>';

      $('check-payees').onclick = refreshPayees;
      $('empty-activity').onclick = e => {
        e.preventDefault();
        navigate('/banking/activity');
      };
      $('empty-accounts').onclick = e => {
        e.preventDefault();
        navigate('/banking/accounts');
      };
      return;
    }

    const qDigits = /^[\d\s-]+$/.test(q) ? q.replace(/\D+/g, '') : '';
    const filtered = allPayees.filter(p => {
      if (!q) return true;
      const bsbDigits = String(p.bsb || '').replace(/\D+/g, '');
      const bsbFormatted = fmtBsb(p.bsb).toLowerCase();
      return (
        String(p.name || '').toLowerCase().includes(q) ||
        bsbFormatted.includes(q) ||
        (qDigits && bsbDigits.includes(qDigits)) ||
        String(p.account || '').toLowerCase().includes(q)
      );
    });

    if (!filtered.length) {
      contactsEl.innerHTML =
        '<div class="empty-state compact">' +
        '<h3>No matching payees</h3>' +
        '<p class="empty-copy">No saved payees match “' + esc(rawQuery) + '”. Try searching by another name, BSB, or account number.</p>' +
        '<div class="empty-actions">' +
        '<button type="button" id="clear-search" class="btn btn-secondary">Clear search</button>' +
        '</div>' +
        '</div>';
      $('clear-search').onclick = () => {
        if (input) {
          input.value = '';
          input.focus();
        }
        draw();
      };
      return;
    }

    contactsEl.innerHTML = filtered.map(p =>
      '<a class="payee" href="#" data-payee="' + esc(p.id) + '">' +
      '<span class="avatar">' + esc(initials(p.name)) + '</span>' +
      '<span class="payee-info">' +
      '<strong>' + esc(p.name) + '</strong>' +
      '<small class="payee-sub">BSB ' + esc(fmtBsb(p.bsb)) + ' · Account ' + esc(p.account) + '</small>' +
      '</span>' +
      '<span class="payee-right">' +
      '<span class="badge-osko-sm">Osko</span>' +
      '<span class="chevron" aria-hidden="true">›</span>' +
      '</span>' +
      '</a>'
    ).join('');

    document.querySelectorAll('[data-payee]').forEach(a => {
      a.onclick = e => {
        e.preventDefault();
        payee = state.payees.find(p => p.id === a.dataset.payee);
        navigate('/banking/move_money/pay_anyone/details');
      };
    });
  };

  $('refresh-payees').onclick = refreshPayees;
  document.querySelector('.search').oninput = draw;
  draw();
  attachBack('/banking/accounts');
}

function details() {
  if (!payee) return navigate('/banking/move_money/pay_anyone');
  const { available } = balanceMetrics();

  $('main').innerHTML =
    heading('Payment Details') +
    stepper(2) +
    '<article class="card">' + payeeCard() + '</article>' +
    '<form id="payment-form" class="form">' +
    '<p class="form-section-label">Pay Anyone From</p>' +
    '<label class="choice">' +
    '<input type="radio" name="from" value="everyday" checked required>' +
    '<span><strong>Everyday Transaction Account</strong><small>BSB 633-108 · Available ' + money(available) + '</small></span>' +
    '</label>' +
    '<label class="field">Amount (AUD)' +
    '<input name="amount" id="amount" type="text" inputmode="decimal" required aria-label="Amount" placeholder="0.00" value="' + esc(draft?.amount || '') + '">' +
    '</label>' +
    '<label class="field">Description / Payment Reference' +
    '<input name="description" id="description" aria-label="Description" placeholder="Enter reference shown on quote or invoice" required value="' + esc(draft?.reference || '') + '">' +
    '<span class="field-hint">Shown on the recipient\'s statement to help reconcile your transfer.</span>' +
    '</label>' +
    '<p class="form-section-label">When</p>' +
    '<label class="when-choice"><input type="radio" name="when" checked> Now (Osko / Fast Transfer)</label>' +
    '<button class="primary" type="submit">Next</button>' +
    '<p id="error" hidden></p>' +
    '</form>';

  attachBack('/banking/move_money/pay_anyone');
  $('payment-form').onsubmit = e => {
    e.preventDefault();
    const amount = $('amount').value.trim();
    if (!/^\d+(\.\d{1,2})?$/.test(amount) || Number(amount) <= 0) {
      $('error').hidden = false;
      $('error').textContent = 'Enter a positive amount with no more than two decimal places.';
      return;
    }
    draft = {
      amount,
      reference: $('description').value.trim(),
      key: Array.from(crypto.getRandomValues(new Uint8Array(16)), x => x.toString(16).padStart(2, '0')).join(''),
    };
    navigate('/banking/move_money/pay_anyone/confirm');
  };
}

function confirm() {
  if (!draft || !payee) return navigate('/banking/move_money/pay_anyone');

  $('main').innerHTML =
    heading('Confirm Transfer') +
    stepper(3) +
    '<article class="card">' +
    payeeCard() +
    '<div class="details">' +
    '<div class="row"><span>From</span><span>Everyday Transaction Account (633-108)</span></div>' +
    '<div class="row"><span>Transfer Method</span><span>Now · Osko / Fast Transfer</span></div>' +
    '<div class="row"><span>Reference</span><span><strong>' + esc(draft.reference) + '</strong></span></div>' +
    '</div>' +
    '</article>' +
    '<button type="button" class="primary" id="submit">Submit</button>' +
    '<article class="info">' +
    '<strong>Before you submit</strong>' +
    '<p>Verify the BSB, account number and payment reference carefully. Account names alone are not matched by all receiving institutions.</p>' +
    '</article>' +
    '<p id="error" hidden></p>';

  attachBack('/banking/move_money/pay_anyone/details');
  $('submit').onclick = async () => {
    if (submitting) return;
    submitting = true;
    $('submit').disabled = true;
    try {
      const response = await fetch('/api/action/pilot_transfer', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'idempotency-key': draft.key,
        },
        body: JSON.stringify({
          payee: payee.id,
          bsb: payee.bsb,
          account: payee.account,
          amount: draft.amount,
          reference: draft.reference,
        }),
      });
      const result = await response.json();
      if (!response.ok) throw Error(result.detail || 'Payment could not be submitted.');
      if (!state.transactions.some(t => t.id === result.payment.id)) {
        state.transactions.push(result.payment);
        state.accounts[0].balance_cents -= result.payment.amount_cents;
      }
      $('interrupted').showModal();
    } catch (error) {
      $('error').hidden = false;
      $('error').textContent = error.message;
    } finally {
      submitting = false;
      if ($('submit')) $('submit').disabled = false;
    }
  };
}

function filteredActivityRows() {
  const q = activityQuery.trim().toLowerCase();
  return sortedTransactions().filter(t => {
    if (activityFilter === 'debits' && t.direction === 'incoming') return false;
    if (activityFilter === 'credits' && t.direction !== 'incoming') return false;
    if (activityFilter === 'pending' && t.status !== 'pending') return false;
    if (!q) return true;
    return (
      txDisplayName(t).toLowerCase().includes(q) ||
      String(t.purpose || '').toLowerCase().includes(q)
    );
  });
}

function drawActivityList() {
  const list = $('activity-list');
  if (!list) return;
  const rows = filteredActivityRows();
  const hasActiveFilter = activityFilter !== 'all' || activityQuery.trim() !== '';
  const emptyHtml = hasActiveFilter
    ? '<div class="empty-state compact">' +
      '<h3>No matching transactions</h3>' +
      '<p class="empty-copy">No transactions match your current filter selection.</p>' +
      '<div class="empty-actions"><button type="button" id="reset-activity" class="btn btn-secondary">Show all activity</button></div>' +
      '</div>'
    : '<p class="muted">No account activity recorded yet.</p>';
  list.innerHTML = renderTransactionRows(rows, emptyHtml);
  if ($('reset-activity')) {
    $('reset-activity').onclick = () => {
      activityFilter = 'all';
      activityQuery = '';
      activity();
    };
  }
}

function activity() {
  const { available, current } = balanceMetrics();
  const pills = [
    ['all', 'All'],
    ['debits', 'Debits'],
    ['credits', 'Credits'],
    ['pending', 'Pending'],
  ];

  $('main').innerHTML =
    heading('Account Activity') +
    '<section class="from-strip" aria-label="Account balance summary">' +
    '<div class="from-strip-left">' +
    '<span class="strip-title">Everyday Transaction Account</span>' +
    '<span class="strip-meta">BSB 633-108 · Account 9042 1805</span>' +
    '</div>' +
    '<div class="from-strip-balances">' +
    '<div class="from-strip-right">' +
    '<span class="strip-label">Available</span>' +
    '<span class="strip-amount" id="act-avail">' + money(available) + '</span>' +
    '</div>' +
    '<div class="from-strip-right">' +
    '<span class="strip-label">Current</span>' +
    '<span class="strip-amount subtle" id="act-curr">' + money(current) + '</span>' +
    '</div>' +
    '</div>' +
    '</section>' +
    '<section class="history">' +
    '<div class="activity-toolbar">' +
    '<div class="filter-pills" role="group" aria-label="Filter by type">' +
    pills.map(([key, label]) =>
      '<button type="button" class="pill' + (activityFilter === key ? ' active' : '') + '" data-filter="' + key + '">' + label + '</button>'
    ).join('') +
    '</div>' +
    '<input class="activity-search" id="activity-search" aria-label="Filter transactions" placeholder="Filter by payee or reference" value="' + esc(activityQuery) + '">' +
    '</div>' +
    '<div id="activity-list"></div>' +
    '</section>';

  document.querySelectorAll('[data-filter]').forEach(btn => {
    btn.onclick = () => {
      activityFilter = btn.dataset.filter;
      document.querySelectorAll('[data-filter]').forEach(b => b.classList.toggle('active', b === btn));
      drawActivityList();
    };
  });
  $('activity-search').oninput = e => {
    activityQuery = e.target.value;
    drawActivityList();
  };
  drawActivityList();
  attachBack('/banking/accounts');
}

function render() {
  const path = location.pathname;
  document.querySelectorAll('nav a').forEach(a => {
    a.classList.toggle(
      'active',
      path.includes('move_money')
        ? a.pathname.includes('move_money')
        : path.includes('activity')
          ? a.pathname.includes('activity')
          : a.pathname.includes('accounts')
    );
  });

  if (path.endsWith('/confirm')) confirm();
  else if (path.endsWith('/details')) details();
  else if (path.includes('/move_money')) choosePayee();
  else if (path.includes('/activity')) activity();
  else accounts();
  lastRenderedStateJson = lastStateJson;
}

$('dismiss').onclick = () => {
  $('interrupted').close();
};

load().catch(error => {
  $('main').textContent = error.message;
});

setInterval(() => {
  if (submitting || $('interrupted').open || !location.pathname.includes('activity')) return;
  fetchState()
    .then(raw => {
      if (!location.pathname.includes('activity') || !$('act-avail')) return;
      if (raw === lastRenderedStateJson) return;
      const { available, current } = balanceMetrics();
      if ($('act-avail')) $('act-avail').textContent = money(available);
      if ($('act-curr')) $('act-curr').textContent = money(current);
      drawActivityList();
      lastRenderedStateJson = raw;
    })
    .catch(() => {});
}, 3000);
