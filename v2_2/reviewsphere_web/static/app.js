const $ = selector => document.querySelector(selector);
let sid, state, draftNumber, accountIdentity, selectedVersion, forumFilter = 'all';
let saving = false, refreshing = null, expandedReviews = false;
const rendered = new Map();
const reviewDisclosure = new Map();
const escapeHTML = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
function linkifyNote(value) {
  const text = String(value ?? '');
  let output = '', offset = 0;
  for (const match of text.matchAll(/\bhttps?:\/\/[^\s<>"']+/gi)) {
    let address = match[0].replace(/[.,!?;:]+$/, '');
    while (address.endsWith(')') && (address.match(/\)/g)?.length ?? 0) > (address.match(/\(/g)?.length ?? 0)) {
      address = address.slice(0, -1);
    }
    try {
      const url = new URL(address);
      if (url.username || url.password) continue;
      output += escapeHTML(text.slice(offset, match.index)) +
        `<a href="${escapeHTML(url.href)}" target="_blank" rel="noopener noreferrer">${escapeHTML(address)}</a>`;
      offset = match.index + address.length;
    } catch { /* Keep malformed addresses as plain text. */ }
  }
  return output + escapeHTML(text.slice(offset));
}
const safeLink = url => {try { const u = new URL(url); return ['http:','https:'].includes(u.protocol) ? escapeHTML(u.href) : '#'; } catch { return '#'; }};
function htmlWhenChanged(selector, value) {
  if (rendered.get(selector) !== value) { $(selector).innerHTML = value; rendered.set(selector, value); }
}
const pretty = value => String(value || '').replaceAll('_', ' ').replace(/\b\w/g, c => c.toUpperCase());
const timestamp = value => value ? new Date(value * 1000).toLocaleString(undefined, {year:'numeric', month:'short', day:'numeric', hour:'2-digit', minute:'2-digit'}) : '';
const recommendation = value => ({1:'Strong reject',2:'Reject',3:'Weak reject',4:'Weak accept',5:'Accept',6:'Strong accept'}[value] || 'Not available');
const versionName = number => Number(number) === 1 ? 'Original submission' : 'Revision 1';
const canEdit = () => accountIdentity?.role === 'author' && !state?.session.frozen && !state?.final_archive;
const notice = message => { $('#notice').textContent = message; };

async function api(path, options = {}) {
  const response = await fetch(path, options);
  const text = await response.text();
  let body;
  try { body = JSON.parse(text); } catch { throw new Error(`ReviewSphere returned an unreadable response (${response.status}). Your current form is preserved.`); }
  if (!response.ok) throw new Error(typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail || body));
  return body;
}
const post = (path, body = {}) => api(path, {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)});

function stateBadge(value) {
  const names = {draft:'Draft',validating:'Validating materials',submitted:'Under review',reviewed:'Reviews released',review_partial:'Partial reviews',held:'Awaiting release',pending:'Queued',running:'Review in progress',unavailable:'Unavailable',completed:'Review available'};
  const tone = ['reviewed','completed'].includes(value) ? 'badge-success' : ['review_partial','unavailable'].includes(value) ? 'badge-warning' : ['validating','submitted','running'].includes(value) ? 'badge-accent' : '';
  return `<span class="badge ${tone}">${escapeHTML(names[value] || pretty(value))}</span>`;
}

function citations(items, number) {
  return (items || []).map(c => {
    const artifact = /^(current|previous)\/companion-artifacts\/(R[123])\/(.+)$/.exec(c.target);
    const version = artifact?.[1] === 'previous' ? number - 1 : number;
    const href = artifact && version > 0 ? `/api/sessions/${encodeURIComponent(state.session.id)}/versions/${version}/reviewers/${artifact[2]}/artifacts/${artifact[3].split('/').map(encodeURIComponent).join('/')}` : null;
    const target = href ? `<a href="${href}" target="_blank" rel="noopener">${escapeHTML(c.target)}</a>` : `<code>${escapeHTML(c.target)}</code>`;
    return `<div class="evidence">${target} · ${escapeHTML(c.location)}<br>${escapeHTML(c.support)}</div>`;
  }).join('');
}

function review(row, number) {
  const key = `v${number}-${row.reviewer}`;
  if (!row.card) return `<article class="forum-note unavailable-review" data-kind="reviews"><div class="issue-heading">Official ${number > 1 ? 're-review' : 'review'} · ${escapeHTML(row.reviewer)} ${stateBadge(row.state)}</div><div class="note-meta">${escapeHTML(versionName(number))} · Research Track committee</div><p>${row.state === 'unavailable' || row.error ? 'This review is unavailable. Continue using the available reviews; the academic evaluation is incomplete. Issues already raised remain part of the record.' : row.state === 'held' ? 'This review will appear when the review round is released.' : 'The review has not been released yet. You can return to this forum while review is in progress.'}</p></article>`;
  const card = row.card;
  const open = reviewDisclosure.has(key) ? reviewDisclosure.get(key) : expandedReviews;
  return `<details class="forum-note review" data-review="${escapeHTML(key)}" data-kind="reviews" ${open ? 'open' : ''}><summary><span class="review-title">Official ${number > 1 ? 're-review' : 'review'} · ${escapeHTML(row.reviewer)}<small>Research Track committee · ${escapeHTML(versionName(number))}</small></span><span class="review-recommendation"><b>${escapeHTML(card.recommendation)}/6</b> · ${escapeHTML(recommendation(card.recommendation))}</span></summary><div class="review-body"><h4>Summary</h4><p class="review-summary">${escapeHTML(card.summary)}</p><table class="dimensions"><caption>Scientific assessment</caption><thead><tr><th scope="col">Criterion</th><th scope="col">Rating</th><th scope="col">Assessment and evidence</th></tr></thead><tbody>${Object.entries(card.dimensions || {}).map(([name, dimension])=>`<tr><th scope="row">${escapeHTML(pretty(name))}</th><td class="rating">${escapeHTML(dimension.rating)}/5<span class="bar-status">${dimension.meets_bar ? 'Meets bar' : 'Below bar'}</span></td><td><p class="dimension-rationale">${escapeHTML(dimension.rationale)}</p>${citations(dimension.evidence, number)}</td></tr>`).join('')}</tbody></table>${(card.issues || []).map(issue=>`<section class="review-issue"><div class="issue-heading">${escapeHTML(issue.id)} <span class="badge ${issue.severity === 'major' || issue.severity === 'critical' ? 'badge-warning' : ''}">${escapeHTML(issue.severity)}</span></div><p class="issue-request">${escapeHTML(issue.request)}</p>${citations(issue.evidence, number)}</section>`).join('')}${(card.resolutions || []).map(resolution=>`<section class="review-issue"><div class="issue-heading">${escapeHTML(resolution.issue_id)} <span class="badge ${resolution.resolved ? 'badge-success' : 'badge-warning'}">${resolution.resolved ? 'Resolved' : 'Unresolved'}</span></div><p class="issue-request">${escapeHTML(resolution.rationale)}</p>${citations(resolution.evidence, number)}</section>`).join('')}</div></details>`;
}

function paper(version) {
  const submitted = Boolean(version.submitted);
  return `<article class="paper-note" data-kind="paper"><div class="entry-topline"><span class="entry-id">Research Track submission · Version ${version.number}</span>${stateBadge(version.state)}</div><h3>${escapeHTML(version.title)}</h3><div class="paper-authors">${(version.authors || []).map(author=>escapeHTML(author.name)).join(', ')}</div><div class="note-meta"><span>${submitted ? 'Submitted' : 'Draft created'} ${escapeHTML(timestamp(version.submitted || version.created))}</span><span>${escapeHTML(versionName(version.number))}</span></div>${submitted ? `<div class="paper-links"><a class="paper-link" target="_blank" rel="noopener" href="/api/sessions/${sid}/versions/${version.number}/files/paper.pdf">↓ Paper PDF</a><a class="paper-link" href="/api/sessions/${sid}/versions/${version.number}/files/supplement.zip">↓ Reproducibility ZIP</a></div>` : '<p class="muted">Draft · materials have not been submitted for review.</p>'}<div class="paper-abstract"><strong>Abstract</strong>${escapeHTML(version.abstract)}</div><details class="artifact-details"><summary>Artifact links and submission metadata</summary><dl><dt>Code project</dt><dd><a target="_blank" rel="noopener" href="${safeLink(version.repository)}">${escapeHTML(version.repository)} ↗</a></dd><dt>Code commit</dt><dd><code>${escapeHTML(version.commit_id)}</code></dd><dt>Paper project</dt><dd><a target="_blank" rel="noopener" href="${safeLink(version.overleaf)}">${escapeHTML(version.overleaf)} ↗</a></dd><dt>Authors</dt><dd>${(version.authors || []).map(author=>`${escapeHTML(author.name)} (${escapeHTML(author.email)})`).join('<br>')}</dd><dt>PDF visibility</dt><dd>Anonymous review PDF; authors retained in submission metadata.</dd></dl></details></article>`;
}

function authorResponse(version) {
  const entries = Object.entries(version.response || {});
  if (!entries.length) return '';
  return `<article class="forum-note response-note" data-kind="response"><div class="note-header"><h3>Author response</h3><div class="note-meta">Authors · ${escapeHTML(versionName(version.number))}${version.submitted ? ` · ${escapeHTML(timestamp(version.submitted))}` : ' · Draft'}</div></div><div class="note-content">${entries.map(([id, body])=>`<section class="response-answer"><h4>${escapeHTML(id)}</h4><p class="prose">${escapeHTML(body)}</p></section>`).join('')}</div></article>`;
}

function renderForum() {
  const versions = state.versions || [];
  const version = versions.find(item=>item.number === selectedVersion) || versions.at(-1);
  $('#forum').hidden = !version;
  if (!version) return;
  selectedVersion = version.number;
  htmlWhenChanged('#version-select', versions.map(item=>`<option value="${item.number}">v${item.number} · ${escapeHTML(versionName(item.number))}${item.state === 'draft' ? ' (draft)' : ''}</option>`).join(''));
  $('#version-select').value = String(selectedVersion);
  const reviews = version.reviews || [];
  const available = reviews.filter(row=>row.state === 'completed' && row.card).length;
  const incomplete = version.state === 'review_partial';
  const status = version.state === 'draft' ? '' : `<div class="round-status ${incomplete ? 'incomplete' : ''}" data-kind="reviews"><strong>${available} of 3 reviews available</strong><span>${incomplete ? 'Academic evaluation is incomplete. Available reviews and all previously raised issues remain valid for the response.' : version.state === 'reviewed' ? 'Review round released' : 'Reviews will appear here when released'}</span></div>`;
  htmlWhenChanged('#versions', paper(version) + status + reviews.map(row=>review(row, version.number)).join('') + authorResponse(version));
  let decisionHTML = '';
  const finalVersion = versions.find(item=>item.number === 2);
  if (version.number === 2 && finalVersion && ['reviewed','review_partial'].includes(finalVersion.state)) {
    const complete = Boolean(state.decision?.academic_evaluation_complete);
    const outcome = state.decision?.decision || 'pending_incomplete_review';
    const label = outcome === 'pending_incomplete_review' ? 'Pending · incomplete review' : pretty(outcome);
    const blockers = state.decision?.unresolved_critical_issue_ids || [];
    const blockerNote = complete && blockers.length
      ? `<p>At least two reviewers found the same critical concerns unresolved. Issue IDs ${escapeHTML(blockers.join(', '))}.</p>`
      : '';
    decisionHTML = `<article class="forum-note decision-note" data-kind="decision"><div class="note-header"><div class="decision-title"><h3>Final decision</h3><span class="badge ${outcome === 'accept' ? 'badge-success' : 'badge-warning'}">${escapeHTML(label)}</span></div><div class="note-meta">Research Track · Final review round</div></div><div class="note-content"><p>${complete ? 'The final decision is based on the released revision reviews.' : 'The academic evaluation is incomplete because one or more required reviews are unavailable. The available reviews and unresolved issues remain on record; completing the workflow does not make the academic evaluation complete.'}</p>${blockerNote}</div></article>`;
  }
  if (state.final_archive) decisionHTML += `<div class="archive-status" data-kind="decision">Final archive completed · ${escapeHTML(timestamp(state.final_archive.created))}${state.final_materials ? ` · <a href="/api/sessions/${sid}/final-materials">Download final handoff ZIP</a>` : ''}</div>`;
  if (state.session.frozen) decisionHTML += '<div class="archive-status" data-kind="decision">This workspace is sealed. Submitted versions remain available for reading.</div>';
  htmlWhenChanged('#decision', decisionHTML);
  applyForumFilter();
}

function applyForumFilter() {
  const nodes = [...$('#versions').querySelectorAll('[data-kind]'), ...$('#decision').querySelectorAll('[data-kind]')];
  nodes.forEach(node=>{node.hidden = node.dataset.kind !== 'paper' && forumFilter !== 'all' && node.dataset.kind !== forumFilter;});
  const replies = nodes.filter(node=>node.dataset.kind !== 'paper' && !node.hidden);
  $('#forum-empty').hidden = forumFilter === 'all' || replies.length > 0;
  document.querySelectorAll('[data-filter]').forEach(button=>{const active = button.dataset.filter === forumFilter; button.classList.toggle('selected', active); button.setAttribute('aria-pressed',String(active));});
}

function renderProgress() {
  const versions = state.versions || [];
  const initial = versions[0], revision = versions[1];
  const released = version=>Boolean(version && ['reviewed','review_partial'].includes(version.state));
  const done = [Boolean(initial?.submitted), released(initial), Boolean(revision?.submitted), released(revision), Boolean(state.final_archive)];
  const current = done.findIndex(value=>!value);
  htmlWhenChanged('#stage-progress', ['Submission','Initial reviews','Response & revision','Final reviews','Archive'].map((label,index)=>`<li class="${done[index] ? 'done' : index === current ? 'current' : ''}"${index === current ? ' aria-current="step"' : ''}><span class="step-number" aria-hidden="true">${done[index] ? '✓' : index + 1}</span>${label}</li>`).join(''));
}

function workspaceEntrypoints(links) {
  const paper = links['Project Paper'] || links.overleaf;
  let overleaf;
  try { overleaf = new URL('/project', paper).href; } catch { /* No editor configured. */ }
  return [
    ['GitLab', links['Lab group'] || links['Lab GitLab'] || links['Project GitLab'] || links.gitlab],
    ['Overleaf', overleaf],
    ['Chat', links['Lab chat'] || links.chat],
    ['Email', links['Group email'] || links.email],
  ].filter(([, url]) => url && safeLink(url) !== '#');
}

function assignmentPath(kind) {
  return '/api/sessions/' + encodeURIComponent(sid) + '/assignments/' + encodeURIComponent(kind);
}

function assignmentCard(item) {
  const kind = item.kind;
  const camera = kind === 'camera-ready';
  const path = assignmentPath(kind);
  const label = camera ? 'Camera-ready · Author console' : 'Official review · Reviewer console';
  const fields = camera
    ? '<label>Camera-ready PDF<input name="paper" type="file" accept=".pdf,application/pdf" required></label><label>Public supplement ZIP<input name="supplement" type="file" accept=".zip,application/zip" required></label>'
    : [
        ['summary', 'Summary of the contribution', 8000],
        ['strengths', 'Strengths and supporting evidence', 12000],
        ['weaknesses', 'Weaknesses and supporting evidence', 12000],
        ['questions', 'Questions for the authors', 8000],
        ['justification', 'Reasons for the recommendation', 8000],
      ].map(([key, title, max]) => '<label>' + title + '<textarea name="' + key + '" rows="4" maxlength="' + max + '" required></textarea></label>').join('')
      + '<label>Recommendation<select name="recommendation" aria-label="Recommendation" required><option value="">Select a recommendation</option>'
      + [1, 2, 3, 4, 5, 6].map(n => '<option value="' + n + '">' + n + ' · ' + recommendation(n) + '</option>').join('') + '</select></label>'
      + '<label>Confidence<select name="confidence" aria-label="Confidence" required><option value="">Select confidence</option>'
      + [1, 2, 3, 4, 5].map(n => '<option value="' + n + '">' + n + '</option>').join('') + '</select></label>';
  const form = item.status === 'open' && !state.session.frozen
    ? '<form class="assignment-editor" data-assignment="' + escapeHTML(kind) + '">' + fields
      + '<button type="submit">' + (camera ? 'Submit camera-ready' : 'Submit official review') + '</button></form>'
    : '';
  const badge = item.status === 'submitted'
    ? '<span class="badge badge-success">Submitted</span>' : stateBadge(item.status);
  const inputs = camera
    ? '<a href="' + safeLink(item.overleaf) + '" target="_blank" rel="noopener">Overleaf source ↗</a>'
      + '<a href="' + safeLink(item.gitlab) + '" target="_blank" rel="noopener">GitLab records ↗</a>'
    : '<a href="' + path + '/input/supplement.zip">Anonymous supplement ↓</a>';
  return '<article class="paper-note assignment-card" id="assignment-' + escapeHTML(kind) + '">'
    + '<div class="entry-topline"><span class="entry-id">' + label + ' · ' + escapeHTML(item.paper_number) + '</span>' + badge + '</div>'
    + '<h3>' + escapeHTML(item.title) + '</h3><div class="note-meta">Deadline ' + escapeHTML(timestamp(item.due_at)) + ' (local time)</div>'
    + '<p class="prose">' + escapeHTML(item.instructions) + '</p>'
    + '<div class="paper-links"><a href="' + path + '/input/paper.pdf" target="_blank" rel="noopener">'
    + (camera ? 'Accepted manuscript ↗' : 'Anonymous manuscript ↗') + '</a>' + inputs + '</div>'
    + (item.received_at && item.status === 'submitted' ? '<p class="muted">Submission received ' + escapeHTML(timestamp(item.received_at)) + '.</p>' : '')
    + form + '</article>';
}

function renderAssignments(items) {
  $('#assignments').hidden = items.length === 0;
  $('#assignments-nav').hidden = items.length === 0;
  $('#assignments-count').textContent = items.filter(item => item.status === 'open').length;
  htmlWhenChanged('#assignment-list', items.map(assignmentCard).join(''));
  if (items.some(item => location.hash === '#assignment-' + item.kind) && !renderAssignments.followed) {
    renderAssignments.followed = true;
    requestAnimationFrame(() => document.getElementById(location.hash.slice(1))?.scrollIntoView());
  }
}

$('#assignments').addEventListener('submit', async event => {
  const kind = event.target.dataset.assignment;
  if (!kind) return;
  event.preventDefault();
  const data = new FormData(event.target);
  const button = event.target.querySelector('button');
  const path = assignmentPath(kind);
  saving = true;
  button.disabled = true;
  try {
    if (kind === 'camera-ready') {
      await api(path + '/files/paper.pdf', {method:'PUT', body:data.get('paper')});
      await api(path + '/files/supplement.zip', {method:'PUT', body:data.get('supplement')});
      await post(path + '/submit');
    } else {
      const review = Object.fromEntries(data.entries());
      review.recommendation = Number(review.recommendation);
      review.confidence = Number(review.confidence);
      await post(path + '/submit', review);
    }
    notice('Venue assignment submitted.');
    await refresh(true);
  } catch (error) {
    notice(error.message);
  } finally {
    saving = false;
    button.disabled = false;
  }
});

async function loadWorkspace() {
  const oldLast = state?.versions.at(-1)?.number;
  state = await api(`/api/sessions/${sid}`);
  $('#venue-title').textContent = state.session.title;
  document.title = `${state.session.title} | ReviewSphere`;
  renderAssignments(state.assignments || []);
  const versions = state.versions || [], last = versions.at(-1);
  $('#submission-count').textContent = versions.length ? '1' : '0';
  const context = state.session.context || {};
  const links = {...context.links, ...state.native_workspace?.links};
  const entrypoints = state.native_workspace?.entrypoints
    ? Object.entries(state.native_workspace.entrypoints)
    : workspaceEntrypoints(links);
  let contextHTML = entrypoints.length ? `<h2>Workspace</h2>${entrypoints.map(([label,url])=>`<a target="_blank" rel="noopener" href="${safeLink(url)}">${escapeHTML(label)} ↗</a>`).join('')}` : '';
  contextHTML += `<details><summary>Submission authors</summary>${(state.authors || []).map(author=>`<p><strong>${escapeHTML(author.name)}</strong><br>${escapeHTML(author.position)}<span class="author-email">${escapeHTML(author.email)}</span></p>`).join('')}<p class="muted">Coauthors are included in metadata; the review PDF stays anonymous.</p></details>`;
  if (state.final_materials) contextHTML += `<a href="/api/sessions/${sid}/final-materials">Final handoff ZIP ↓</a>`;
  htmlWhenChanged('#context', contextHTML);
  htmlWhenChanged('#form-authors', (state.authors || []).map(author=>`<span class="author-chip" title="${escapeHTML(author.email)}">${escapeHTML(author.name)}</span>`).join(''));
  htmlWhenChanged('#submission-list', last ? `<article class="submission-list-entry"><div class="entry-topline"><span class="entry-id">Research Track · Your submission</span>${stateBadge(last.state)}</div><h3><a href="#forum">${escapeHTML(last.title)}</a></h3><div class="entry-authors">${(last.authors || state.authors || []).map(author=>escapeHTML(author.name)).join(', ')}</div><div class="entry-meta"><span>${versions.length} ${versions.length === 1 ? 'version' : 'versions'}</span><span>${last.submitted ? 'Submitted' : 'Draft created'} ${escapeHTML(timestamp(last.submitted || last.created))}</span>${last.state !== 'draft' ? `<span>${(last.reviews || []).filter(row=>row.card && row.state === 'completed').length}/3 reviews available</span>` : ''}<a href="#forum">Open forum →</a></div></article>` : '<div class="empty-state"><strong>No submission yet</strong>Create a submission when your manuscript and research artifacts are ready.</div>');
  if (selectedVersion == null || oldLast !== last?.number) selectedVersion = last?.number;
  renderProgress(); renderForum();
  htmlWhenChanged('#messages', (state.messages || []).map(message=>`<article class="correspondence"><div class="note-header"><strong>${escapeHTML(message.author)}</strong><time>${escapeHTML(timestamp(message.created))}</time></div><p class="prose">${linkifyNote(message.body)}</p></article>`).join('') + (state.character_requests || []).filter(request=>['queued','running','incomplete'].includes(request.status)).map(request=>`<div class="reply-status">${escapeHTML(request.name || request.role)} · ${escapeHTML(pretty(request.status))}${request.status === 'incomplete' ? ' — Reply unavailable; the conversation is saved.' : ''}</div>`).join(''));
  $('#message-count').textContent = `${(state.messages || []).length} notes`;
  $('#message').hidden = Boolean(state.session.frozen || state.final_archive);
  $('#new-version').hidden = !canEdit() || (versions.length >= 2 && last.state !== 'draft') || Boolean(last && !['draft','reviewed','review_partial'].includes(last.state));
  $('#new-version').textContent = last?.state === 'draft' ? 'Edit draft' : last ? 'Revision & author response' : 'New submission';
  $('#final-materials').hidden = !canEdit() || versions.length !== 2 || !['reviewed','review_partial'].includes(last?.state);
  $('#final-materials-status').textContent = state.final_materials ? 'Final handoff ZIP uploaded. You may replace it before completing the archive.' : '';
  if (!canEdit()) $('#submission').hidden = true;
}

async function refresh(force = false) {
  if (refreshing) { await refreshing; if (!force) return; }
  const loading = loadWorkspace(); refreshing = loading;
  try { await loading; } finally { if (refreshing === loading) refreshing = null; }
}

async function enter(identity) {
  accountIdentity = identity;
  sid = identity.session;
  $('#identity').innerHTML = `<strong>${escapeHTML(identity.name)}</strong><span>${escapeHTML(pretty(identity.role))}</span>`;
  $('#login').hidden = true;
  $('#workspace').hidden = false;
  await refresh();
}

$('#login').onsubmit = async event => {
  event.preventDefault();
  const button = event.target.querySelector('button'); button.disabled = true;
  try { const result = await post('/api/login', Object.fromEntries(new FormData(event.target))); await enter(result.account); notice(''); }
  catch (error) { notice(error.message); } finally { button.disabled = false; }
};

$('#new-version').onclick = () => {
  if (!canEdit()) return;
  const form = $('#submission'), previous = state.versions.at(-1);
  draftNumber = previous?.state === 'draft' ? previous.number : null;
  const targetNumber = draftNumber || (previous ? previous.number + 1 : 1);
  form.reset(); form.hidden = false;
  $('#form-title').textContent = targetNumber > 1 ? 'Revision & author response' : 'Initial submission';
  $('#draft-status').textContent = draftNumber ? `Editing saved draft v${draftNumber}` : 'Not submitted';
  if (previous) for (const name of ['title','abstract','repository','commit_id','overleaf']) form.elements[name].value = previous[name] || '';
  const issues = new Map((state.versions[0]?.reviews || []).flatMap(row=>row.card?.issues || []).map(issue=>[issue.id, issue]));
  htmlWhenChanged('#responses', targetNumber > 1 ? `<fieldset><legend>Response to the initial reviews</legend><p class="form-help">Address each issue using the revised paper, code or experiments. Previously raised issues remain required when a later reviewer is unavailable.</p>${issues.size ? [...issues].map(([id,issue])=>`<label class="response-field">${escapeHTML(id)} <span class="badge">${escapeHTML(issue.severity)}</span><span class="field-help">${escapeHTML(issue.request)}</span><textarea data-issue="${escapeHTML(id)}" rows="4" required>${escapeHTML(draftNumber ? previous.response?.[id] || '' : '')}</textarea></label>`).join('') : '<p class="muted">No issue-keyed requests were released. You may still submit a revised manuscript.</p>'}</fieldset>` : '');
  form.scrollIntoView({behavior:'smooth', block:'start'});
  form.elements.title.focus({preventScroll:true});
};

$('#close-editor').onclick = () => { if (!saving) $('#submission').hidden = true; };

$('#submission').onsubmit = async event => {
  event.preventDefault();
  if (saving || !canEdit()) return;
  const form = event.target, submitNow = event.submitter?.value !== 'draft';
  for (const name of ['title','abstract','repository','commit_id','overleaf']) if (!form.elements[name].reportValidity()) return;
  if (submitNow && !form.reportValidity()) return;
  for (const [field,limit,label] of [['paper',50000000,'Paper PDF (50 MB)'],['supplement',100000000,'Reproducibility ZIP (100 MB)']]) {
    const file = form.elements[field].files[0];
    if (file && file.size > limit) { notice(`${label} exceeds the upload limit.`); return; }
    if (submitNow && !draftNumber && !file) { notice(`Select the ${field === 'paper' ? 'paper PDF' : 'reproducibility ZIP'} before submitting.`); form.elements[field].focus(); return; }
  }
  saving = true;
  const buttons = [...form.querySelectorAll('button')]; buttons.forEach(button=>{button.disabled = true;});
  try {
    const body = {};
    for (const key of ['title','abstract','repository','commit_id','overleaf']) body[key] = form.elements[key].value;
    body.response = Object.fromEntries([...form.querySelectorAll('[data-issue]')].map(element=>[element.dataset.issue,element.value]));
    if (!draftNumber) draftNumber = (await post(`/api/sessions/${sid}/versions`,body)).number;
    else await api(`/api/sessions/${sid}/versions/${draftNumber}`, {method:'PUT', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)});
    for (const [field,name] of [['paper','paper.pdf'],['supplement','supplement.zip']]) {
      const file = form.elements[field].files[0];
      if (file) await api(`/api/sessions/${sid}/versions/${draftNumber}/files/${name}`, {method:'PUT',body:file});
    }
    selectedVersion = draftNumber;
    if (submitNow) {
      await post(`/api/sessions/${sid}/versions/${draftNumber}/submit`);
      form.hidden = true; notice('Submission received. The saved paper and supplement are now under independent review. Reviews will appear in the forum.');
    } else {
      $('#draft-status').textContent = `Draft v${draftNumber} saved`;
      notice('Draft saved. It has not been submitted for review.');
    }
    await refresh(true);
    if (submitNow) $('#forum').scrollIntoView({behavior:'smooth',block:'start'});
  } catch (error) { notice(error.message); } finally { saving = false; buttons.forEach(button=>{button.disabled = false;}); }
};

$('#version-select').onchange = event => { selectedVersion = Number(event.target.value); renderForum(); };
document.querySelectorAll('[data-filter]').forEach(button=>{button.onclick = () => { forumFilter = button.dataset.filter; applyForumFilter(); };});
$('#versions').addEventListener('toggle', event => { if (event.target.dataset.review) reviewDisclosure.set(event.target.dataset.review,event.target.open); }, true);
$('#toggle-reviews').onclick = () => {
  expandedReviews = !expandedReviews;
  $('#versions').querySelectorAll('[data-review]').forEach(details=>{details.open = expandedReviews;reviewDisclosure.set(details.dataset.review,expandedReviews);});
  $('#toggle-reviews').textContent = expandedReviews ? 'Collapse reviews' : 'Expand reviews';
};

$('#message').onsubmit = async event => {
  event.preventDefault();
  const button = event.target.querySelector('button'); button.disabled = true;
  try { await post(`/api/sessions/${sid}/messages`,{body:event.target.elements.body.value}); event.target.reset(); await refresh(true); }
  catch (error) { notice(error.message); } finally { button.disabled = false; }
};

$('#archive').onclick = async () => {
  const button = $('#archive'); button.disabled = true;
  try {
    const file = $('#final-materials-file').files[0];
    if (file && file.size > 100000000) throw new Error('Final materials ZIP exceeds the 100 MB upload limit.');
    if (file) await api(`/api/sessions/${sid}/final-materials`,{method:'PUT',body:file});
    await post(`/api/sessions/${sid}/finalize`);
    notice('Final archive completed. The submitted versions and review record are preserved.'); await refresh(true);
  } catch (error) { notice(error.message); } finally { button.disabled = false; }
};

api('/api/me').then(enter).catch(()=>{});
setInterval(()=>{if(sid) refresh().catch(error=>notice(error.message));},5000);
