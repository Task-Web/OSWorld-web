let visitorTab = 'invites', visitorDate = '', visitorStatusFilter = { log: 'all', invites: 'all' };

const visitorStatus = {
  invited: 'Not registered',
  preregistered: 'Ready to sign in',
  checked_in: 'Signed in',
  checked_out: 'Signed out',
  cancelled: 'Canceled',
};

const VISITOR_ICONS = {
  log: '<svg class="v-nav-icon" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="4" y="3" width="12" height="14" rx="2"/><path d="M7.5 3V2.5a1.5 1.5 0 0 1 1.5-1.5h2a1.5 1.5 0 0 1 1.5 1.5V3"/><path d="M7.5 9.5l1.7 1.7 3.3-3.4"/><path d="M7.5 13.8h5"/></svg>',
  invites: '<svg class="v-nav-icon" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="2.5" y="4" width="15" height="12" rx="2"/><path d="M3.5 5.5L10 10.5l6.5-5"/></svg>',
  pin: '<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M10 17.5s5.5-4.7 5.5-9.2a5.5 5.5 0 1 0-11 0c0 4.5 5.5 9.2 5.5 9.2Z"/><circle cx="10" cy="8.3" r="2"/></svg>',
  emptyLog: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="5" y="4" width="14" height="17" rx="2"/><path d="M9 4V3a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v1"/><path d="M9 12l2 2 4-4"/><path d="M9 17h6"/></svg>',
  emptyInvites: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="5" width="18" height="14" rx="2"/><path d="M4 6.5l8 6 8-6"/><path d="M16 14.5h3"/></svg>',
};

function ensureVisitorsStyles() {
  if (typeof document === 'undefined' || document.getElementById('visitors-css')) return;
  const link = document.createElement('link');
  link.id = 'visitors-css';
  link.rel = 'stylesheet';
  link.href = '/static/visitors.css';
  document.head.appendChild(link);
}

if (typeof app !== 'undefined' && app === 'visitors') {
  ensureVisitorsStyles();
}

function visitorTimestamp(raw) {
  const s = String(raw || '');
  return { date: s.slice(0, 10), time: s.length >= 16 ? s.slice(11, 16) : '' };
}

function visitorPartyLine(v) {
  return [v.company, v.email].filter(Boolean).map(esc).join(' · ');
}

function visitorDocSummary(v) {
  const req = Array.isArray(v.required_documents) ? v.required_documents : [];
  if (!req.length) return '';
  const approved = req.filter(t => v.document_reviews?.[t]?.status === 'approved').length;
  return `<small class="cell-secondary">${approved}/${req.length} documents approved</small>`;
}

function isLogVisitor(v) {
  return v.status === 'checked_in' || v.status === 'checked_out';
}

function isUpcomingInvite(v) {
  return v.status === 'invited' || v.status === 'preregistered';
}

function visitorsSidebar() {
  ensureVisitorsStyles();
  return `<h3>Visitors</h3>` +
    `<div class="v-nav-group" role="navigation" aria-label="Visitors sections">` +
      `<button type="button" class="navitem ${visitorTab === 'log' ? 'active' : ''}" data-visitor-tab="log"${visitorTab === 'log' ? ' aria-current="page"' : ''}>${VISITOR_ICONS.log}<span>Visitor log</span></button>` +
      `<button type="button" class="navitem ${visitorTab === 'invites' ? 'active' : ''}" data-visitor-tab="invites"${visitorTab === 'invites' ? ' aria-current="page"' : ''}>${VISITOR_ICONS.invites}<span>Invites</span></button>` +
    `</div>`;
}

function visitorEmptyState(isLog, totalInTab, otherTabCount) {
  const hasFilter = Boolean(visitorDate || query || visitorStatusFilter[visitorTab] !== 'all');
  if (hasFilter && totalInTab > 0) {
    return `<tr class="v-empty-row"><td colspan="5"><div class="v-empty-inner">` +
      `<div class="v-empty-icon ${isLog ? 'log' : 'invites'}">${isLog ? VISITOR_ICONS.emptyLog : VISITOR_ICONS.emptyInvites}</div>` +
      `<h2>${isLog ? 'No matching visits' : 'No matching invitations'}</h2>` +
      `<p>${isLog
        ? 'No visitor log entries match the current arrival date, status, or search filter.'
        : 'No invitations match the current arrival date, status, or search filter.'}</p>` +
      `<div class="v-empty-actions"><button type="button" class="v-btn-secondary" data-visitor-clear-filters="1">Clear filters</button></div>` +
    `</div></td></tr>`;
  }
  if (isLog) {
    const upcomingHint = otherTabCount > 0
      ? `<span class="v-empty-hint">${otherTabCount} upcoming ${otherTabCount === 1 ? 'invitation is' : 'invitations are'} waiting in Invites</span>`
      : '';
    return `<tr class="v-empty-row"><td colspan="5"><div class="v-empty-inner">` +
      `<div class="v-empty-icon log">${VISITOR_ICONS.emptyLog}</div>` +
      `<h2>No signed-in visitors yet</h2>` +
      `<p>Visitors appear here once reception signs them in upon arrival. Guests who have been invited but have not arrived yet are tracked in Invites.</p>` +
      upcomingHint +
      `<div class="v-empty-actions"><button type="button" class="v-btn-secondary" data-visitor-goto="invites">Go to Invites</button></div>` +
    `</div></td></tr>`;
  }
  const logHint = otherTabCount > 0
    ? `<span class="v-empty-hint">${otherTabCount} completed or active ${otherTabCount === 1 ? 'visit is' : 'visits are'} recorded in Visitor log</span>`
    : '';
  return `<tr class="v-empty-row"><td colspan="5"><div class="v-empty-inner">` +
    `<div class="v-empty-icon invites">${VISITOR_ICONS.emptyInvites}</div>` +
    `<h2>No invitations scheduled</h2>` +
    `<p>Send an invitation to alert reception and email your guest a pre-registration link. Once a visitor arrives and signs in, their visit moves to the Visitor log.</p>` +
    logHint +
  `</div></td></tr>`;
}

function visitorRow(v, isLog) {
  const arrival = visitorTimestamp(v.arrival);
  const checkIn = visitorTimestamp(v.check_in);
  const checkOut = visitorTimestamp(v.check_out);
  const isReception = S.me.roles.includes('reception');
  const isUpcoming = isUpcomingInvite(v);

  let timeCell;
  if (isLog) {
    const primaryTime = checkIn.date
      ? `In: ${esc(checkIn.date)}${checkIn.time ? ' ' + esc(checkIn.time) + ' UTC' : ''}`
      : `${esc(arrival.date)}${arrival.time ? ' ' + esc(arrival.time) + ' UTC' : ''}`;
    const secondaryTime = checkOut.date
      ? `Out: ${esc(checkOut.date === checkIn.date ? checkOut.time + ' UTC' : checkOut.date + ' ' + checkOut.time + ' UTC')}`
      : (v.status === 'checked_in' ? 'Currently on site' : 'Visit completed');
    timeCell = `<span class="v-cell-primary v-nowrap">${primaryTime}</span><small class="cell-secondary">${secondaryTime}</small>`;
  } else {
    timeCell = `<span class="v-cell-primary v-nowrap">${esc(arrival.date || '—')}</span><small class="cell-secondary v-nowrap">${arrival.time ? esc(arrival.time) + ' UTC' : 'Time not set'}</small>`;
  }

  let statusExtra = visitorDocSummary(v);
  if (!isLog && !statusExtra) {
    if (v.registration_complete && v.status === 'preregistered') {
      statusExtra = '<small class="cell-secondary">Pre-registration complete</small>';
    } else if (v.status === 'invited') {
      statusExtra = '<small class="cell-secondary">Awaiting registration</small>';
    }
  }

  const actionsHtml = `<div class="v-actions-cell">` +
    `${isUpcoming ? btn('Edit', 'visitor-edit', v.id) : ''}` +
    `${isReception ? (isUpcoming ? btn('Sign in', 'visitor-check_in', v.id) : v.status === 'checked_in' ? btn('Sign out', 'visitor-check_out', v.id) : '') : ''}` +
    `<details class="row-menu"><summary aria-label="More actions">•••</summary><div>` +
      `${btn('Details', 'visitor-details', v.id)}` +
      `${btn('Reinvite', 'visitor-reinvite', v.id)}` +
      `${isUpcoming ? btn('Cancel invite', 'visitor-cancel', v.id) : ''}` +
    `</div></details>` +
  `</div>`;

  return `<tr>` +
    `<td><button type="button" class="text-link" data-action="visitor-details" data-id="${esc(v.id)}">${esc(v.name)}</button><small class="cell-secondary">${visitorPartyLine(v)}</small></td>` +
    `<td><span class="v-cell-primary">${esc(name(v.host))}</span><small class="cell-secondary">${esc(v.visitor_type || 'Business meeting')}</small></td>` +
    `<td>${timeCell}</td>` +
    `<td><span class="pill ${esc(v.status)}">${esc(visitorStatus[v.status] || v.status)}</span>${statusExtra}</td>` +
    `<td>${actionsHtml}</td>` +
  `</tr>`;
}

function visitorsPage() {
  ensureVisitorsStyles();
  const isLog = visitorTab === 'log';
  const allVisitors = S.visitors || [];
  const allInTab = allVisitors.filter(v => (isLog ? isLogVisitor(v) : !isLogVisitor(v)));
  const otherTabCount = isLog
    ? allVisitors.filter(isUpcomingInvite).length
    : allVisitors.filter(isLogVisitor).length;
  const searchAndDateMatched = allInTab.filter(v => {
    const dateVal = String(v.arrival || '').slice(0, 10);
    return match(v) && (!visitorDate || dateVal === visitorDate);
  });

  const activeStatus = visitorStatusFilter[visitorTab] || 'all';
  const statusDefs = isLog
    ? [
        { key: 'all', label: 'All visits', count: searchAndDateMatched.length },
        { key: 'checked_in', label: 'Signed in', count: searchAndDateMatched.filter(v => v.status === 'checked_in').length },
        { key: 'checked_out', label: 'Signed out', count: searchAndDateMatched.filter(v => v.status === 'checked_out').length },
      ]
    : [
        { key: 'all', label: 'All invites', count: searchAndDateMatched.length },
        { key: 'invited', label: 'Not registered', count: searchAndDateMatched.filter(v => v.status === 'invited').length },
        { key: 'preregistered', label: 'Ready to sign in', count: searchAndDateMatched.filter(v => v.status === 'preregistered').length },
        { key: 'cancelled', label: 'Canceled', count: searchAndDateMatched.filter(v => v.status === 'cancelled').length },
      ];

  const rows = searchAndDateMatched
    .filter(v => activeStatus === 'all' || v.status === activeStatus)
    .sort((a, b) => String(a.arrival || '').localeCompare(String(b.arrival || '')));

  const headers = isLog
    ? ['Visitor', 'Host & type', 'Sign-in / Sign-out', 'Visit status', 'Actions']
    : ['Invited guest', 'Host & type', 'Expected arrival', 'Registration status', 'Actions'];

  const countLabel = isLog
    ? `${rows.length} ${rows.length === 1 ? 'visit' : 'visits'}`
    : `${rows.length} ${rows.length === 1 ? 'invite' : 'invites'}`;

  const bodyHtml = rows.length
    ? rows.map(v => visitorRow(v, isLog)).join('')
    : visitorEmptyState(isLog, allInTab.length, otherTabCount);

  return `<div class="visitor-location">${VISITOR_ICONS.pin}<span>${esc(S?.reception_label || campusName() + ' · Front desk reception')}</span></div>` +
    `<div class="pagehead">` +
      `<div class="v-pagehead-copy">` +
        `<h1>${isLog ? 'Visitor log' : 'Invites'}</h1>` +
        `<p class="v-page-subtitle">${isLog
          ? 'Signed-in visitors on campus and completed reception check-ins.'
          : 'Upcoming guest invitations, pre-registration status, and required document checks.'}</p>` +
      `</div>` +
      `${btn('Invite visitor', 'visitor')}` +
    `</div>` +
    `<div class="v-status-tabs" role="tablist" aria-label="${isLog ? 'Visit status filter' : 'Invitation status filter'}">` +
      statusDefs.map(s => `<button type="button" role="tab" aria-selected="${activeStatus === s.key}" data-visitor-status="${s.key}" class="${activeStatus === s.key ? 'active' : ''}">${esc(s.label)} <span class="v-tab-count">${s.count}</span></button>`).join('') +
    `</div>` +
    `<div class="visitor-filters">` +
      `<label>Arrival date <input type="date" id="visitor-date" value="${esc(visitorDate)}"></label>` +
      `<button type="button" id="visitor-clear-date" class="${visitorDate ? '' : 'v-filter-active'}" aria-pressed="${!visitorDate}">All dates</button>` +
      `<span class="v-count-summary">${countLabel}</span>` +
    `</div>` +
    `<div class="v-table-card">` +
      `<table><thead><tr>${headers.map(h => `<th>${esc(h)}</th>`).join('')}</tr></thead><tbody>${bodyHtml}</tbody></table>` +
    `</div>`;
}

function visitorForm(id, edit = false) {
  ensureVisitorsStyles();
  let old = S.visitors.find(v => v.id === id);
  const identityBlock = edit
    ? `<div class="visitor-detail-meta"><p><b>Visitor</b> ${esc(old.name)}</p><p><b>Email</b> ${esc(old.email)}</p></div>`
    : choose('Visitor type', 'visitor_type', [
        { id: 'Business meeting', name: 'Business meeting' },
        { id: 'Contractor', name: 'Contractor — insurance and induction required' },
      ]) +
      `<div class="v-form-grid">` +
        field('Full name', 'name', 'text', old?.name || '') +
        field('Email', 'email', 'email', old?.email || '') +
      `</div>`;

  modal(
    edit ? 'Edit invite' : old ? 'Reinvite ' + old.name : 'Invite visitor',
    identityBlock +
      `<div class="v-form-grid">` +
        choose('Host', 'host', S.users) +
        field('Company', 'company', 'text', old?.company || '') +
      `</div>` +
      field(
        'Arrival date and time (UTC)',
        'arrival',
        'datetime-local',
        edit
          ? rawTime(old.arrival)
          : S.clock.slice(0, 10) + (directEntry() ? 'T10:00Z' : 'T10:00')
      ) +
      '<label class="field">Private note<textarea name="private_note" placeholder="Visible to your workplace team, not the visitor">' +
        esc(edit ? old.private_note || '' : '') +
      '</textarea></label>' +
      (!edit ? '<label class="v-check-row"><input name="send_email" type="checkbox" checked> Send an invite email</label>' : ''),
    f => edit
      ? act('visitor/action', {
          id: old.id,
          version: old.version,
          action: 'edit',
          host: f.get('host'),
          company: f.get('company'),
          arrival: inputTime(f.get('arrival')),
          private_note: f.get('private_note'),
        })
      : act('visitor/invite', {
          visitor_type: f.get('visitor_type'),
          name: f.get('name'),
          email: f.get('email'),
          host: f.get('host'),
          company: f.get('company'),
          arrival: inputTime(f.get('arrival')),
          private_note: f.get('private_note'),
          send_email: f.has('send_email'),
        }),
    edit ? 'Save changes' : 'Invite'
  );
  $('dialog').className = 'visitor-dialog';
  $('dialog [name=host]').value = old?.host || S.me.id;
  if (old && !edit) $('dialog [name=visitor_type]').value = old.visitor_type || 'Business meeting';
}

function visitorDetails(id) {
  ensureVisitorsStyles();
  let v = S.visitors.find(x => x.id === id);
  const reqDocs = Array.isArray(v.required_documents) ? v.required_documents : [];
  modal(
    v.name,
    `<div class="visitor-detail-meta">` +
      `<p><b>Email</b> ${esc(v.email)}</p>` +
      `<p><b>Company</b> ${esc(v.company || '—')}</p>` +
      `<p><b>Host</b> ${esc(name(v.host))}</p>` +
      `<p><b>Type</b> ${esc(v.visitor_type || 'Business meeting')}</p>` +
      `<p><b>Arrival</b> ${esc(fmtUtc(v.arrival))}</p>` +
      `<p><b>Status</b> <span class="pill ${esc(v.status)}">${esc(visitorStatus[v.status] || v.status)}</span></p>` +
      `${v.check_in ? `<p><b>Signed in</b> ${esc(fmtUtc(v.check_in))}</p>` : ''}` +
      `${v.check_out ? `<p><b>Signed out</b> ${esc(fmtUtc(v.check_out))}</p>` : ''}` +
      `<p class="v-detail-wide"><b>Private note</b> ${esc(v.private_note || 'None')}</p>` +
    `</div>` +
    `<h3>Registration</h3>` +
    `${v.registration_token ? `<p><a href="${esc(S.guest_origin)}/register/${esc(v.registration_token)}" target="_blank" rel="noreferrer">Open registration link</a></p>` : ''}` +
    `<p>${v.registration_complete ? 'Visitor has completed registration' : 'Awaiting visitor registration'}</p>` +
    `<h3>Documents</h3>` +
    `${reqDocs.length
      ? table(
          ['Document', 'Status', 'Review notes', 'Actions'],
          reqDocs.map(t => {
            let r = v.document_reviews?.[t];
            return `<tr><td>${esc(t)}${r ? links([r.file]) : ''}</td><td>${pill(r?.status || 'Missing')}</td><td>${esc(r?.note || '')}</td><td>${['invited', 'preregistered'].includes(v.status) ? `<button type="button" data-document-upload="${esc(t)}">${r ? 'Replace' : 'Upload'}</button>` : ''}${S.me.roles.includes('reception') && r && ['invited', 'preregistered'].includes(v.status) ? `<button type="button" data-document-review="${esc(t)}" data-decision="approved">Approve</button><button type="button" data-document-review="${esc(t)}" data-decision="rejected">Reject</button>` : ''}</td></tr>`;
          })
        )
      : '<p>No document requirements for this visitor type.</p>'}`,
    async () => {},
    'Close'
  );
  $('dialog').className = 'visitor-dialog';
  document.querySelectorAll('[data-document-upload]').forEach(b => (b.onclick = () => {
    const type = b.dataset.documentUpload;
    $('dialog').close();
    modal('Upload ' + type, attachment(), async (f, form) => {
      let ids = await files(form);
      if (ids.length !== 1) throw Error('Select exactly one file for this requirement');
      await act('visitor/action', { id, version: v.version, action: 'attach_document', document_type: type, file: ids[0] });
    }, 'Upload');
    $('dialog').className = 'visitor-dialog';
  }));
  document.querySelectorAll('[data-document-review]').forEach(b => (b.onclick = () => {
    const type = b.dataset.documentReview, decision = b.dataset.decision;
    $('dialog').close();
    modal(
      (decision === 'approved' ? 'Approve ' : 'Reject ') + type,
      decision === 'rejected' ? field('Reason for rejection', 'note') : '<p>Confirm that you have reviewed the uploaded document.</p>',
      f => act('visitor/action', { id, version: v.version, action: 'review_document', document_type: type, decision, note: f.get('note') || '' }),
      'Confirm'
    );
    $('dialog').className = 'visitor-dialog';
  }));
}

document.addEventListener('click', e => {
  const tab = e.target.closest('[data-visitor-tab]');
  if (tab) {
    visitorTab = tab.dataset.visitorTab;
    draw();
    return;
  }
  const gotoTab = e.target.closest('[data-visitor-goto]');
  if (gotoTab) {
    visitorTab = gotoTab.dataset.visitorGoto;
    draw();
    return;
  }
  const statusBtn = e.target.closest('[data-visitor-status]');
  if (statusBtn) {
    visitorStatusFilter[visitorTab] = statusBtn.dataset.visitorStatus;
    draw();
    return;
  }
  if (e.target.closest('[data-visitor-clear-filters]')) {
    visitorDate = '';
    visitorStatusFilter[visitorTab] = 'all';
    if (typeof query !== 'undefined') query = '';
    draw();
    return;
  }
  if (e.target.id === 'visitor-clear-date') {
    visitorDate = '';
    draw();
  }
});

document.addEventListener('change', e => {
  if (e.target.id === 'visitor-date') {
    visitorDate = e.target.value;
    draw();
  }
});
