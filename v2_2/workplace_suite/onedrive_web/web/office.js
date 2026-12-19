(async () => {
  const id = location.pathname.split('/').pop();
  const dl = document.getElementById('doc-download');
  if (dl && id) {
    dl.href = '/api/drive/' + encodeURIComponent(id) + '/download?download=1';
    dl.hidden = false;
  }
  try {
    const response = await fetch('/api/office/config/' + encodeURIComponent(id));
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'Unable to open document');
    document.title = data.config.document.title + ' — Document editor';
    const titleEl = document.getElementById('doc-title');
    if (titleEl) titleEl.textContent = data.config.document.title;
    const script = document.createElement('script');
    script.src = data.apiUrl;
    await new Promise((resolve, reject) => {
      script.onload = resolve;
      script.onerror = () => reject(new Error('Document editor service is currently unreachable. You can return to Workplace or download the latest saved copy above.'));
      document.head.append(script);
    });
    new DocsAPI.DocEditor('editor', data.config);
  } catch (error) {
    const stage = document.getElementById('office-stage');
    if (stage) stage.hidden = true;
    document.getElementById('editor').hidden = true;
    const box = document.getElementById('error');
    const txt = document.getElementById('error-text');
    box.hidden = false;
    if (txt) txt.textContent = error.message;
    else box.textContent = error.message;
  }
})();
