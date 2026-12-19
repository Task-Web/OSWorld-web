'use strict';
const $ = id => document.getElementById(id);
const documentId = location.pathname.split('/')[3];
let deck, index = 0;
function node(tag, text, className) { const n = document.createElement(tag); n.textContent = text; if (className) n.className = className; return n; }
function fitSlide() {
  const viewport = document.querySelector('.canvas');
  const presentation = $('viewer').classList.contains('presenting');
  const image = $('slide-image');
  const zoom = $('zoom').value;
  const fit = Math.min(viewport.clientWidth - 28, (viewport.clientHeight - 24) * 16 / 9);
  const width = presentation || zoom === 'fit' || !image?.naturalWidth
    ? fit : image.naturalWidth * Number(zoom);
  $('slide').style.width = `${Math.max(0, Math.round(width))}px`;
}
function showSlide() {
  const slide = deck.slides[index];
  const image = document.createElement('img');
  image.id = 'slide-image';
  image.alt = slide.semantic_text || slide.title;
  image.addEventListener('load', fitSlide);
  image.addEventListener('error', () => { $('image-error').hidden = false; });
  image.src = slide.image_url;
  $('image-error').hidden = true;
  $('slide').replaceChildren(image);
  $('note').textContent = slide.note || '';
  $('position').textContent = `${index + 1} / ${deck.slides.length}`;
  document.querySelectorAll('.thumbnail').forEach((n, i) => {
    n.classList.toggle('selected', i === index);
    if (i === index) n.setAttribute('aria-current', 'page');
    else n.removeAttribute('aria-current');
  });
  $('previous').disabled = index === 0; $('next').disabled = index + 1 === deck.slides.length;
  fitSlide();
}
function presentationMode(active) {
  $('viewer').classList.toggle('presenting', active);
  $('present').textContent = active ? 'Exit presentation' : 'Present';
  $('present').setAttribute('aria-pressed', String(active));
  $('zoom').disabled = active;
  document.querySelector('.canvas').scrollTo(0, 0);
  fitSlide();
}
async function togglePresentation() {
  if ($('viewer').classList.contains('presenting')) {
    if (document.fullscreenElement) await document.exitFullscreen();
    presentationMode(false);
    return;
  }
  presentationMode(true);
  if (document.fullscreenEnabled) {
    try { await $('viewer').requestFullscreen(); } catch { /* Stay in presentation view. */ }
  }
}
async function load() {
  const response = await fetch(`/api/presentations/${encodeURIComponent(documentId)}`);
  if (response.status === 401) { $('login').hidden = false; return; }
  if (!response.ok) throw new Error('This account cannot open the presentation.');
  deck = await response.json(); $('login').hidden = true; $('viewer').hidden = false;
  document.title = `${deck.title} - Slides`; $('title').textContent = deck.title;
  $('avatar').textContent = deck.viewer.name[0]; $('avatar').title = deck.viewer.name;
  $('thumbnails').replaceChildren(...deck.slides.map((slide, i) => { const b = node('button', '', 'thumbnail'); const image = document.createElement('img'); image.src = slide.image_url; image.alt = slide.title; image.className = 'thumb-image'; b.append(node('span', String(i + 1)), image); b.onclick = () => { index = i; showSlide(); }; return b; }));
  $('share-title').textContent = `Share “${deck.title}”`;
  $('members').replaceChildren(...deck.members.map(member => { const row = node('div', '', 'member'); const info = node('div', member.name, 'member-data'); info.append(node('small', member.email)); row.append(node('div', member.name[0], 'member-avatar'), info, node('span', member.role === 'advisor' ? 'Owner' : 'Viewer', 'muted')); return row; }));
  showSlide();
}
$('login-form').onsubmit = async event => { event.preventDefault(); const r = await fetch('/api/login', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({username: $('username').value, password: $('password').value})}); if (!r.ok) { $('login-error').textContent = 'Check your laboratory username and password.'; return; } try { await load(); } catch (e) { $('login-error').textContent = e.message; } };
$('previous').onclick = () => { if (index > 0) { index--; showSlide(); } };
$('next').onclick = () => { if (index + 1 < deck.slides.length) { index++; showSlide(); } };
$('share').onclick = () => $('sharing').showModal();
$('present').onclick = togglePresentation;
$('zoom').onchange = fitSlide;
new ResizeObserver(fitSlide).observe(document.querySelector('.canvas'));
document.addEventListener('fullscreenchange', () => presentationMode(document.fullscreenElement === $('viewer')));
$('copy-link').onclick = async () => { try { await navigator.clipboard.writeText(location.href); $('copy-status').textContent = 'Link copied'; } catch { $('copy-status').textContent = location.href; } };
document.addEventListener('keydown', event => {
  if (!deck || $('sharing').open || /INPUT|TEXTAREA|SELECT/.test(event.target.tagName)) return;
  if (event.key === 'Escape' && $('viewer').classList.contains('presenting')) {
    togglePresentation();
  } else if (event.key === 'ArrowRight' || event.key === 'ArrowLeft') {
    event.preventDefault();
    $(event.key === 'ArrowRight' ? 'next' : 'previous').click();
  }
});
load().catch(e => { $('page-error').hidden = false; $('page-error').textContent = e.message; });
