'use strict';

const $ = id => document.getElementById(id);
const esc = value => String(value ?? '').replace(/[&<>"']/g, char => ({
  '&': '&amp;',
  '<': '&lt;',
  '>': '&gt;',
  '"': '&quot;',
  "'": '&#39;',
}[char]));

const HOUSE_SVG = '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3.5 11.5 12 4.5l8.5 7"></path><path d="M6.5 9.8V20h11V9.8"></path><path d="M10 20v-5.5h4V20"></path></svg>';
const DOC_SVG = '<svg viewBox="0 0 24 24" width="19" height="19" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"></path><path d="M14 3v5h5"></path><path d="M9 13h6"></path><path d="M9 17h4"></path></svg>';
const STAGE_SVG = '<svg viewBox="0 0 24 24" width="19" height="19" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"></circle><path d="m8.8 12.2 2.2 2.2 4.4-4.6"></path></svg>';
const LINK_SVG = '<svg viewBox="0 0 24 24" width="19" height="19" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M10 13a5 5 0 0 0 7.07 0l2.12-2.12a5 5 0 0 0-7.07-7.07L10.9 5"></path><path d="M14 11a5 5 0 0 0-7.07 0L4.8 13.12a5 5 0 0 0 7.07 7.07L13.1 19"></path></svg>';

let state;
let quote;
let profile = {};
let pending = false;
let uploading = false;
let viewStamp = null;
let lastLookupNote = '';
let noticeTimer = null;
const NOTICE_TTL_MS = 4500;

const money = value => new Intl.NumberFormat('en-AU', { style: 'currency', currency: 'AUD' }).format(value / 100);

function applicant() {
  return (state?.people || []).find(p => p.id === state?.identity) || {
    name: state?.identity || 'Applicant',
    email: '',
  };
}

function clearNotice() {
  if (noticeTimer) {
    clearTimeout(noticeTimer);
    noticeTimer = null;
  }
  const box = $('notice');
  if (box) {
    box.replaceChildren();
    box.classList.remove('notice-error');
  }
}

function notice(value, kind = 'info') {
  clearNotice();
  const text = String(value ?? '').trim();
  if (!text) return;
  const box = $('notice');
  if (!box) return;
  const isError = kind === 'error';
  box.classList.toggle('notice-error', isError);
  const msg = document.createElement('span');
  msg.className = 'notice-text';
  msg.textContent = text;
  const close = document.createElement('button');
  close.type = 'button';
  close.className = 'notice-close';
  close.setAttribute('aria-label', 'Dismiss notification');
  close.textContent = '×';
  close.addEventListener('click', clearNotice);
  box.append(msg, close);
  if (!isError) {
    noticeTimer = setTimeout(clearNotice, NOTICE_TTL_MS);
  }
}

function extractQuoteId(raw) {
  const trimmed = String(raw || '').trim();
  if (!trimmed) return '';
  const queryMatch = trimmed.match(/[?&]quote=([^&#\s]+)/i);
  if (queryMatch) {
    try {
      return decodeURIComponent(queryMatch[1]).trim();
    } catch {
      return queryMatch[1].trim();
    }
  }
  const appMatch = trimmed.match(/\/applications\/([^/?#\s]+)/i);
  if (appMatch) {
    try {
      return decodeURIComponent(appMatch[1]).trim();
    } catch {
      return appMatch[1].trim();
    }
  }
  return trimmed;
}

function routeQuoteId() {
  const fromQuery = new URL(location.href).searchParams.get('quote');
  if (fromQuery) return fromQuery.trim();
  if (location.pathname.startsWith('/applications/')) {
    const slug = location.pathname.slice('/applications/'.length).replace(/\/+$/, '');
    if (slug) {
      try {
        return decodeURIComponent(slug).trim();
      } catch {
        return slug.trim();
      }
    }
  }
  return '';
}

function clearProfileChrome() {
  document.body.classList.remove('settings');
  $('profile-sidebar')?.remove();
}

function syncHeader() {
  const nav = $('header-nav');
  const footerLinks = $('footer-links');
  const path = location.pathname;
  if (quote) {
    const portalLink = '/portal?quote=' + encodeURIComponent(quote.id);
    const settingsLink = '/settings?quote=' + encodeURIComponent(quote.id);
    const onSettings = path === '/settings';
    const onDocs = !onSettings && location.hash === '#documents';
    const onApp = !onSettings && !onDocs;
    if (nav) {
      nav.innerHTML =
        '<a href="' + portalLink + '#documents"' + (onDocs ? ' class="active"' : '') + '>Documents</a>' +
        '<a href="' + settingsLink + '"' + (onSettings ? ' class="active"' : '') + '>Profile</a>' +
        '<a href="' + portalLink + '"' + (onApp ? ' class="active"' : '') + '>My application</a>';
    }
    if (footerLinks) {
      footerLinks.innerHTML =
        '<a href="' + portalLink + '">My application</a>' +
        '<a href="' + settingsLink + '">Profile</a>';
    }
  } else {
    if (nav) {
      nav.innerHTML = '<a href="/" class="active">My application</a>';
    }
    if (footerLinks) {
      footerLinks.innerHTML = '<a href="/">My application</a>';
    }
  }
}

function navigate(url) {
  const target = new URL(url, location.origin);
  if (target.origin !== location.origin) return;
  history.pushState({}, '', target.pathname + target.search + target.hash);
  lastLookupNote = '';
  clearNotice();
  load(true).then(() => {
    if (target.hash === '#documents' && $('documents')) {
      $('documents').open = true;
      $('documents').scrollIntoView({ behavior: 'smooth', block: 'start' });
    } else if (target.hash && $(target.hash.slice(1))) {
      $(target.hash.slice(1)).scrollIntoView({ behavior: 'smooth', block: 'start' });
    } else {
      window.scrollTo({ top: 0 });
    }
  }).catch(error => notice(error.message, 'error'));
}

async function load(force = false) {
  const response = await fetch('/api/state');
  if (!response.ok) throw Error('Your application is temporarily unavailable. Please try again.');
  state = await response.json();
  const requestedId = routeQuoteId();
  const quotes = state.quotes || [];
  quote = requestedId
    ? quotes.find(row => row.id === requestedId) || null
    : (quotes.length === 1 ? quotes[0] : null);
  profile = (state.profiles || []).find(row => row.quote_id === quote?.id) || { version: 0, documents: [] };
  const stamp = JSON.stringify({
    path: location.pathname,
    search: location.search,
    hash: location.hash,
    quote,
    profile,
    progress: state.application_progress,
    files: state.files,
    contacts: state.portal_contacts,
    quoteCount: quotes.length,
  });
  if (force || stamp !== viewStamp) {
    viewStamp = stamp;
    render(requestedId);
  }
}

async function action(kind, data) {
  if (pending) throw Error('Please wait for your previous request.');
  clearNotice();
  pending = true;
  document.querySelectorAll('button').forEach(button => { button.disabled = true; });
  const signature = kind + JSON.stringify(data);
  const old = JSON.parse(sessionStorage.getItem('portal-request') || 'null');
  const key = old?.signature === signature
    ? old.key
    : Array.from(crypto.getRandomValues(new Uint8Array(16)), x => x.toString(16).padStart(2, '0')).join('');
  sessionStorage.setItem('portal-request', JSON.stringify({ signature, key }));
  try {
    const response = await fetch('/api/action/' + kind, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'idempotency-key': key,
      },
      body: JSON.stringify(data),
    });
    const result = await response.json();
    if (!response.ok) throw Error(result.detail || 'Your request could not be completed.');
    sessionStorage.removeItem('portal-request');
    return result;
  } finally {
    pending = false;
    document.querySelectorAll('button').forEach(button => { button.disabled = false; });
  }
}

async function submit(kind, data, success, targetQuoteId = quote?.id) {
  if (!targetQuoteId) {
    notice('Open an application before submitting changes.', 'error');
    return;
  }
  try {
    await action(kind, { quote_id: targetQuoteId, ...data });
    await load(true);
    notice(success, 'success');
  } catch (error) {
    notice(error.message, 'error');
  }
}

function renderLanding(requestedId) {
  clearProfileChrome();
  document.title = 'Resident Portal';
  const me = applicant();
  const accountBadge = me.email
    ? '<p class="account-chip">Signed in as ' + esc(me.name) + '</p>'
    : '';

  const feedbackText = lastLookupNote || (requestedId
    ? 'No active application matches reference "' + requestedId + '". Check the reference code or open the link issued by your letting team.'
    : '');

  $('main').innerHTML =
    '<section class="hero">' +
      '<span class="house">' + HOUSE_SVG + '</span>' +
      '<div>' +
        '<p class="eyebrow">Your application</p>' +
        '<h1>No application selected</h1>' +
        '<p class="muted">Open a specific application link or enter your reference code to access your tenancy application.</p>' +
        accountBadge +
      '</div>' +
    '</section>' +
    '<section class="card access-card">' +
      '<p class="eyebrow">Application access</p>' +
      '<h2>Open your application</h2>' +
      '<p class="muted">Enter the reference code from your letting team or paste your direct portal link below.</p>' +
      '<form id="lookup-form" class="inline">' +
        '<label class="field">' +
          '<span>Application reference or portal link</span>' +
          '<input id="application-ref" type="text" value="' + esc(requestedId || '') + '" placeholder="Enter reference code or paste application link" autocomplete="off" required>' +
        '</label>' +
        '<button type="submit" class="primary">Open application</button>' +
      '</form>' +
      '<div id="lookup-feedback" class="lookup-feedback" role="status" aria-live="polite">' + esc(feedbackText) + '</div>' +
    '</section>' +
    '<section class="portal-grid" aria-label="Portal overview">' +
      '<article class="card feature-card">' +
        '<div>' +
          '<span class="feature-icon">' + LINK_SVG + '</span>' +
          '<h3>Direct application access</h3>' +
          '<p>Each tenancy application has its own reference code and direct portal link issued by the letting team managing the property.</p>' +
        '</div>' +
      '</article>' +
      '<article class="card feature-card">' +
        '<div>' +
          '<span class="feature-icon">' + DOC_SVG + '</span>' +
          '<h3>Private to your letting team</h3>' +
          '<p>Information and files submitted inside an application are linked only to that property enquiry and shared with its letting team.</p>' +
        '</div>' +
      '</article>' +
      '<article class="card feature-card">' +
        '<div>' +
          '<span class="feature-icon">' + STAGE_SVG + '</span>' +
          '<h3>Application status</h3>' +
          '<p>Return to your application link at any time to check current status updates and review details provided by your letting team.</p>' +
        '</div>' +
      '</article>' +
    '</section>';

  $('lookup-form').onsubmit = async event => {
    event.preventDefault();
    clearNotice();
    const raw = $('application-ref').value;
    const candidate = extractQuoteId(raw);
    if (!candidate) {
      $('lookup-feedback').textContent = 'Enter an application reference code or paste your portal link.';
      return;
    }
    try {
      const response = await fetch('/api/state');
      if (response.ok) {
        state = await response.json();
      }
      const match = (state?.quotes || []).find(row => row.id.toLowerCase() === candidate.toLowerCase());
      if (match) {
        lastLookupNote = '';
        navigate('/portal?quote=' + encodeURIComponent(match.id));
        return;
      }
      lastLookupNote = 'No active application matches reference "' + candidate + '". Check the code or link from your letting team, or check back once your application link has been issued.';
      $('lookup-feedback').textContent = lastLookupNote;
    } catch {
      $('lookup-feedback').textContent = 'Your application is temporarily unavailable. Please try again.';
    }
  };
}

function renderProfile() {
  document.body.classList.add('settings');
  document.title = 'Profile · Resident Portal';
  const me = applicant();
  const parts = String(me.name || '').trim().split(/\s+/);
  const first = parts[0] || '';
  const last = parts.slice(1).join(' ');
  const link = '/portal?quote=' + encodeURIComponent(quote.id);
  if (!$('profile-sidebar')) {
    const aside = document.createElement('aside');
    aside.id = 'profile-sidebar';
    aside.innerHTML =
      '<a class="brand" href="' + link + '">' + HOUSE_SVG + '<span>Resident Portal</span></a>' +
      '<p class="eyebrow">Applicant Portal</p>' +
      '<nav aria-label="Sidebar navigation">' +
        '<p class="eyebrow">Application</p>' +
        '<a href="' + link + '">Application</a>' +
        '<a href="' + link + '#documents">Documents</a>' +
        '<p class="eyebrow">Account</p>' +
        '<a class="selected" href="/settings?quote=' + encodeURIComponent(quote.id) + '">Profile</a>' +
      '</nav>' +
      '<p class="profile-name">' + esc((first[0] || 'A') + ' · ' + me.name) + '<br><small>Applicant</small></p>';
    document.body.append(aside);
  }
  $('main').innerHTML =
    '<p class="breadcrumb"><a href="' + link + '">Home</a> › Profile</p>' +
    '<h1>Profile</h1>' +
    '<p class="muted">Contact details for this rental enquiry.</p>' +
    '<section class="card profile-card">' +
      '<h2>Profile</h2>' +
      '<p class="muted">Your identity and contact details used for this application.</p>' +
      '<form id="phone-form">' +
        '<label class="field"><span>Email</span><input type="email" value="' + esc(me.email || '') + '" disabled></label>' +
        '<div class="name-fields">' +
          '<label class="field"><span>First name</span><input value="' + esc(first) + '" disabled></label>' +
          '<label class="field"><span>Last name</span><input value="' + esc(last) + '" disabled></label>' +
        '</div>' +
        '<label class="field"><span>Phone</span><input id="phone" type="tel" value="' + esc(profile.phone || '') + '" maxlength="30" required></label>' +
        '<button class="primary">Save profile</button>' +
      '</form>' +
    '</section>';
  $('phone-form').onsubmit = event => {
    event.preventDefault();
    const targetQuoteId = quote?.id;
    const targetVersion = profile.version;
    submit('portal_update', { version: targetVersion, phone: $('phone').value }, 'Your contact details have been saved.', targetQuoteId);
  };
}

function render(requestedId = '') {
  const expanded = Array.from(document.querySelectorAll('details[open][id]'), element => element.id);
  syncHeader();
  if (!quote) {
    renderLanding(requestedId);
    expanded.forEach(id => { if ($(id)) $(id).open = true; });
    return;
  }
  if (location.pathname === '/settings') {
    renderProfile();
    return;
  }
  clearProfileChrome();
  document.title = 'Your application · Resident Portal';
  const me = applicant();
  const allProgress = state.application_progress || {};
  const progress = Object.prototype.hasOwnProperty.call(allProgress,quote.id)
    ? (allProgress[quote.id] || {})
    : (typeof allProgress.review_completed === 'boolean' ? allProgress : {});
  const stage = progress.agreement_confirmed ? 4 : progress.review_completed ? 3 : 1;
  const documents = (profile.documents || []).map(id => state.files.find(file => file.id === id)).filter(Boolean);
  const issuer = state.portal_contacts.find(person => person.id === quote.issuer)?.name || 'Letting team';

  $('main').innerHTML =
    '<section class="hero">' +
      '<span class="house">' + HOUSE_SVG + '</span>' +
      '<div>' +
        '<p class="eyebrow">Your application</p>' +
        '<h1>Your rental enquiry</h1>' +
        '<p class="muted">' + esc(quote.unit_label) + '</p>' +
        '<p>Your letting team is ' + esc(issuer) + '. Keep your details and documents together here.</p>' +
      '</div>' +
    '</section>' +
    '<section class="card">' +
      '<p class="eyebrow">✧ Application progress</p>' +
      '<ol class="pipeline" aria-label="Applicant pipeline stage">' +
        ['Enquiry', 'Documents', 'Review', 'Agreement', 'Move in'].map((label, index) => {
          const cls = index === stage ? 'active' : (index < stage ? 'completed' : '');
          const sub = index < stage
            ? 'Completed'
            : (index === stage ? (progress.move_in_completed ? 'Completed' : 'In progress') : 'Not confirmed');
          return '<li class="' + cls + '"><strong>' + (index + 1) + '</strong>' + label + '<small>' + sub + '</small></li>';
        }).join('') +
      '</ol>' +
    '</section>' +
    '<section class="stats">' +
      '<div class="card stat"><p class="eyebrow">Review</p><span class="pill">' + (progress.review_completed ? 'Completed' : 'Not completed') + '</span></div>' +
      '<div class="card stat"><p class="eyebrow">Documents</p><b>' + documents.length + '</b></div>' +
      '<div class="card stat"><p class="eyebrow">Move-in date</p><b class="date-value">' + esc(profile.desired_move_in || 'Not added yet') + '</b></div>' +
    '</section>' +
    '<section class="card warning">' +
      '<p class="eyebrow">ⓘ What you need to do</p>' +
      '<ul>' +
        (!profile.phone ? '<li>Add a phone number your letting team can reach you on.</li>' : '') +
        (!profile.desired_move_in ? '<li>Add your desired move-in date.</li>' : '') +
        (progress.needs_change ? '<li>The agreement date needs reconfirmation.</li>' : '') +
        '<li>Check the offered conditions and confirm any missing details with the letting team.</li>' +
      '</ul>' +
    '</section>' +
    '<section class="card">' +
      '<h2>Property</h2>' +
      '<h2>' + esc(quote.unit_label) + '</h2>' +
      '<div class="offer">' +
        '<p class="eyebrow">Offered conditions</p>' +
        '<dl>' +
          '<dt>Weekly rent</dt><dd>' + money(quote.rent_week * 100) + '</dd>' +
          '<dt>Lease term</dt><dd>' + esc(quote.term_weeks) + ' weeks</dd>' +
          '<dt>Bond</dt><dd>' + money(quote.deposit_cents) + '</dd>' +
          '<dt>Rent in advance</dt><dd>' + money(quote.advance_cents) + '</dd>' +
        '</dl>' +
        '<p class="muted">Offer valid until ' + esc(new Date(quote.valid_until).toLocaleString('en-AU', { timeZone: 'Australia/Sydney' })) + '. Reference: ' + esc(quote.id) + '.</p>' +
      '</div>' +
      '<form id="move-form" class="inline narrow">' +
        '<label class="field"><span>Desired move-in date</span><input type="date" id="move-in" value="' + esc(profile.desired_move_in || '') + '" required></label>' +
        '<button class="primary">Save</button>' +
      '</form>' +
    '</section>' +
    '<details class="card" id="documents">' +
      '<summary>Documents · ' + documents.length + '</summary>' +
      '<div class="inside">' +
        (documents.length
          ? documents.map(file => {
            const det = profile.document_details?.[file.id] || {};
            const tLabel = {
              ID: 'Photo ID',
              PAYSLIP: 'Payslip',
              BANK_STATEMENT: 'Bank Statement',
              REFERENCE: 'Reference',
            }[det.type] || 'Supporting doc';
            return '<div class="document"><div><a href="/api/files/' + encodeURIComponent(file.id) + '"><strong>' + esc(file.name) + '</strong></a> <small class="muted">· ' + esc(tLabel) + '</small></div><span class="pill">' + (det.status === 'reviewed' ? '✓ Reviewed' : 'Submitted · pending review') + '</span></div>';
          }).join('')
          : '<p class="muted">No documents uploaded yet.</p>') +
        '<form id="document-form">' +
          '<label class="field"><span>Document type</span>' +
            '<select id="document-type" aria-label="Document type">' +
              '<option value="ID">Photo ID</option>' +
              '<option value="PAYSLIP">Payslip</option>' +
              '<option value="BANK_STATEMENT">Bank Statement</option>' +
              '<option value="REFERENCE">Reference</option>' +
              '<option value="OTHER" selected>Other</option>' +
            '</select>' +
          '</label>' +
          '<label class="field"><span>Document title (optional)</span><input id="document-title" placeholder="e.g. NSW Photo Card or Recent Payslip" maxlength="200"></label>' +
          '<label class="field"><span>Upload a document</span><input type="file" id="document-file" required></label>' +
          '<button class="primary">Upload</button>' +
          '<p class="muted">Uploaded documents are shared with ' + esc(issuer) + ' for this application. Uploading does not mean the document has been approved.</p>' +
        '</form>' +
      '</div>' +
    '</details>' +
    '<details class="card" id="personal-details">' +
      '<summary>Your details</summary>' +
      '<div class="inside">' +
        '<p>Name · ' + esc(me.name) + '</p>' +
        '<p>Email · ' + esc(me.email) + '</p>' +
        '<p>Phone · ' + esc(profile.phone || 'Not added yet') + '</p>' +
        '<a class="secondary" href="/settings?quote=' + encodeURIComponent(quote.id) + '">Manage profile</a>' +
      '</div>' +
    '</details>';

  expanded.forEach(id => { if ($(id)) $(id).open = true; });
  if (location.hash === '#documents' && $('documents')) {
    $('documents').open = true;
  }

  $('move-form').onsubmit = event => {
    event.preventDefault();
    const targetQuoteId = quote?.id;
    const targetVersion = profile.version;
    submit('portal_update', { version: targetVersion, desired_move_in: $('move-in').value }, 'Your desired move-in date has been saved.', targetQuoteId);
  };

  $('document-form').onsubmit = async event => {
    event.preventDefault();
    const targetQuoteId = quote?.id;
    if (!targetQuoteId) {
      notice('Open an application before uploading documents.', 'error');
      return;
    }
    clearNotice();
    uploading = true;
    try {
      const file = $('document-file').files[0];
      if (!file) return;
      const documentType = $('document-type').value;
      const documentTitle = $('document-title').value;
      if (file.size > 10000000) throw Error('Choose a document smaller than 10 MB.');
      const content = await new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result).split(',')[1]);
        reader.onerror = reject;
        reader.readAsDataURL(file);
      });
      const fingerprint = targetQuoteId + ':' + file.name + ':' + file.size + ':' + file.lastModified;
      let saved = JSON.parse(sessionStorage.getItem('portal-upload') || 'null');
      if (saved?.fingerprint !== fingerprint) {
        saved = {
          fingerprint,
          key: Array.from(crypto.getRandomValues(new Uint8Array(16)), x => x.toString(16).padStart(2, '0')).join(''),
        };
        sessionStorage.setItem('portal-upload', JSON.stringify(saved));
      }
      const response = await fetch('/api/files', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'idempotency-key': saved.key,
        },
        body: JSON.stringify({
          name: file.name,
          mime: file.type || 'application/octet-stream',
          data: content,
        }),
      });
      const result = await response.json();
      if (!response.ok) throw Error(result.detail || 'Upload failed');
      sessionStorage.removeItem('portal-upload');
      await submit('portal_document', {
        file_id: result.id,
        document_type: documentType,
        title: documentTitle,
      }, 'Your document has been submitted for review.', targetQuoteId);
    } catch (error) {
      notice(error.message, 'error');
    } finally {
      uploading = false;
    }
  };
}

document.addEventListener('click', event => {
  if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
  const anchor = event.target.closest('a[href]');
  if (!anchor) return;
  const href = anchor.getAttribute('href');
  if (!href || href.startsWith('#') || href.startsWith('/api/')) return;
  const target = new URL(href, location.origin);
  if (target.origin !== location.origin) return;
  event.preventDefault();
  navigate(target.pathname + target.search + target.hash);
});

window.addEventListener('popstate', () => {
  load(true).catch(error => notice(error.message, 'error'));
});

load().catch(error => {
  $('main').innerHTML = '<p class="loading">' + esc(error.message) + '</p>';
});

setInterval(() => {
  const active = document.activeElement;
  if (pending || uploading || document.hidden || active?.matches('input,textarea,select') || $('document-file')?.files.length) return;
  load().catch(() => {});
}, 5000);
