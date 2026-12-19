'use strict';

document.getElementById('service-signout')?.addEventListener('click', async () => {
  try {
    const response = await fetch('/api/action/logout', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: '{}',
    });
    if (!response.ok) throw new Error('Could not sign out. Please try again.');
    location.assign('/');
  } catch (error) {
    const message = document.getElementById('service-error');
    message.textContent = error.message;
    message.hidden = false;
  }
});

document.getElementById('service-search')?.addEventListener('input', (event) => {
  const query = event.target.value.trim().toLocaleLowerCase();
  document.querySelectorAll('.cloud-table tbody tr').forEach((row) => {
    row.hidden = !row.textContent.toLocaleLowerCase().includes(query);
  });
});
