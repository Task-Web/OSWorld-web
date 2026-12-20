const find = (id) => document.getElementById(id);
const canvas = find('canvas');
const ctx = canvas.getContext('2d', {willReadFrequently: true});
const color = find('color');
const hex = find('color-hex');
const size = find('width');
let current;
let drawing;
let busy = false;
let pendingWrites = Promise.resolve();
let queuedStrokes = 0;
let writeError;
let previewTimer;
let previewRevision = 0;

function updateControls() {
  const locked = busy || !!drawing;
  const hasStrokes = current?.has_strokes || queuedStrokes > 0;
  find('submit').disabled = locked || !hasStrokes;
  find('undo').disabled = locked || !hasStrokes;
  for (const tab of find('projects').children) tab.disabled = locked;
}

function setColor(value) {
  color.value = value;
  hex.value = color.value;
}

function invalidatePreview() {
  clearTimeout(previewTimer);
  previewRevision++;
}

async function request(url, body) {
  const response = await fetch(url, body === undefined ? undefined : {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body),
  });
  if (!response.ok) {
    const problem = await response.json().catch(() => ({}));
    throw Error(problem.error || `Request failed (${response.status})`);
  }
  return response;
}

function endpoint(action) { return `/api/projects/${current.id}/${action}`; }

async function refreshCanvas(revision = previewRevision) {
  const bytes = await (await request(endpoint('draft.png'))).blob();
  const image = await createImageBitmap(bytes);
  if (revision === previewRevision) {
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(image, 0, 0);
  }
  image.close();
}

function schedulePreview() {
  clearTimeout(previewTimer);
  if (busy || drawing || queuedStrokes) return;
  const revision = previewRevision;
  previewTimer = setTimeout(() => {
    refreshCanvas(revision).catch((error) => {
      if (revision === previewRevision && !find('status').textContent) {
        find('status').textContent = error.message;
      }
    });
  }, 200);
}

function saveStroke(stroke) {
  const url = endpoint('stroke');
  queuedStrokes++;
  pendingWrites = pendingWrites.then(async () => {
    try {
      current = await (await request(url, stroke)).json();
    } catch (error) {
      writeError = `Stroke save failed: ${error.message}`;
      find('status').textContent = writeError;
    } finally {
      queuedStrokes--;
      updateControls();
      schedulePreview();
    }
  });
}

async function action(name, body, message = '') {
  if (busy || drawing) return;
  busy = true;
  invalidatePreview();
  updateControls();
  try {
    await pendingWrites;
    if (writeError) {
      const message = writeError;
      writeError = undefined;
      throw Error(message);
    }
    if (!current.has_strokes) return;
    current = await (await request(endpoint(name), body)).json();
    if (name !== 'submit') await refreshCanvas();
    find('status').textContent = message;
  } catch (error) {
    find('status').textContent = error.message;
    await refreshCanvas().catch(() => {});
  } finally {
    busy = false;
    updateControls();
    if (name === 'submit') schedulePreview();
  }
}

async function openProject(project) {
  if (busy || drawing) return;
  busy = true;
  invalidatePreview();
  updateControls();
  try {
    await pendingWrites;
    const message = writeError;
    const projects = await (await request('/api/projects')).json();
    current = projects.find(({id}) => id === project);
    canvas.width = current.width;
    canvas.height = current.height;
    for (const tab of find('projects').children) tab.setAttribute('aria-pressed', tab.dataset.id === project);
    find('references').replaceChildren(...current.references.map(({file, label}) => {
      const figure = document.createElement('figure');
      const image = new Image();
      image.alt = label;
      image.src = `/references/${encodeURIComponent(file)}`;
      image.draggable = false;
      const caption = document.createElement('figcaption');
      caption.textContent = label;
      figure.append(image, caption);
      return figure;
    }));
    await refreshCanvas();
    find('status').textContent = message || (current.submitted ? 'Canvas submitted' : '');
    writeError = undefined;
  } catch (error) {
    find('status').textContent = error.message;
  } finally {
    busy = false;
    updateControls();
  }
}

function point(event) {
  const bounds = canvas.getBoundingClientRect();
  return [
    Math.max(0, Math.min(canvas.width - 1, Math.floor((event.clientX - bounds.left) * canvas.width / bounds.width))),
    Math.max(0, Math.min(canvas.height - 1, Math.floor((event.clientY - bounds.top) * canvas.height / bounds.height))),
  ];
}

canvas.addEventListener('pointerdown', (event) => {
  if (!current || busy || drawing || event.button !== 0) return;
  const start = point(event);
  if (find('sample').getAttribute('aria-pressed') === 'true') {
    const rgb = ctx.getImageData(...start, 1, 1).data;
    setColor('#' + [...rgb].slice(0, 3).map((channel) => channel.toString(16).padStart(2, '0')).join(''));
    find('sample').setAttribute('aria-pressed', 'false');
    return;
  }
  invalidatePreview();
  drawing = {pointerId: event.pointerId, color: color.value, width: Number(size.value), points: [start]};
  updateControls();
  canvas.setPointerCapture(event.pointerId);
  ctx.fillStyle = drawing.color;
  ctx.beginPath();
  ctx.arc(start[0], start[1], drawing.width / 2, 0, Math.PI * 2);
  ctx.fill();
});

function extend(event) {
  const next = point(event);
  const last = drawing.points.at(-1);
  if (drawing.points.length === 2048 || (last[0] === next[0] && last[1] === next[1])) return;
  drawing.points.push(next);
  ctx.strokeStyle = drawing.color;
  ctx.lineWidth = drawing.width;
  ctx.lineCap = 'round';
  ctx.beginPath();
  ctx.moveTo(...last);
  ctx.lineTo(...next);
  ctx.stroke();
}

canvas.addEventListener('pointermove', (event) => {
  if (drawing?.pointerId === event.pointerId) extend(event);
});
canvas.addEventListener('pointerup', (event) => {
  if (drawing?.pointerId !== event.pointerId) return;
  extend(event);
  const {color, width, points} = drawing;
  drawing = undefined;
  saveStroke({color, width, points});
  updateControls();
});
canvas.addEventListener('pointercancel', (event) => {
  if (drawing?.pointerId !== event.pointerId) return;
  drawing = undefined;
  updateControls();
  schedulePreview();
});
find('sample').addEventListener('click', (event) => {
  const button = event.currentTarget;
  button.setAttribute('aria-pressed', button.getAttribute('aria-pressed') !== 'true');
});
find('undo').addEventListener('click', () => void action('undo', {}));
find('submit').addEventListener('click', () => void action('submit', {}, 'Canvas submitted'));
color.addEventListener('input', () => setColor(color.value));
hex.addEventListener('input', () => {
  if (/^#[0-9a-f]{6}$/i.test(hex.value)) color.value = hex.value;
});
hex.addEventListener('change', () => setColor(color.value));
size.addEventListener('input', () => { find('size').textContent = `${size.value} px`; });

for (const [label, value] of Object.entries({Black: '#222629', White: '#ffffff', Teal: '#1f5760', Blue: '#1f3556', Sage: '#71816a', Ochre: '#c98c46', Gold: '#f0c46a'})) {
  const button = document.createElement('button');
  button.type = 'button';
  button.title = label;
  button.setAttribute('aria-label', label);
  const swatch = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  const rect = document.createElementNS(swatch.namespaceURI, 'rect');
  rect.setAttribute('width', '100%');
  rect.setAttribute('height', '100%');
  rect.setAttribute('fill', value);
  swatch.append(rect);
  button.append(swatch);
  button.addEventListener('click', () => setColor(value));
  find('palette').append(button);
}

(async () => {
  try {
    const projects = await (await request('/api/projects')).json();
    for (const {id, title} of projects) {
      const button = document.createElement('button');
      button.type = 'button';
      button.dataset.id = id;
      button.textContent = title;
      button.addEventListener('click', () => void openProject(id));
      find('projects').append(button);
    }
    await openProject(projects[0].id);
  } catch (error) {
    find('status').textContent = error.message;
  }
})();
