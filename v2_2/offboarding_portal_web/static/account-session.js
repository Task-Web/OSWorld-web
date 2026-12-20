'use strict';
(() => {
  const site = window.TASK2102_SITE;
  if (!['vaultbank', 'teamchat', 'exit'].includes(site)) return;
  const mount = () => {
    if (document.getElementById('service-signout')) return;
    const target = site === 'exit' ? document.querySelector('.u-header .profile') : site === 'vaultbank' ? document.querySelector('#root nav') : document.querySelector('#root .top-nav-right');
    if (!target) return;
    const button = document.createElement('button');
    button.id = 'service-signout';
    button.type = 'button';
    button.textContent = 'Sign out';
    button.style.cssText = 'font:inherit;font-size:13px;white-space:nowrap;margin-left:auto;padding:8px 14px;border:1px solid currentColor;border-radius:4px;background:transparent;color:inherit;cursor:pointer;';
    if (site === 'vaultbank') button.style.cssText += 'position:absolute;bottom:64px;left:24px;margin:0;width:200px;color:#174a71;';
    button.addEventListener('click', async () => {
      button.disabled = true;
      try {
        const response = await fetch('/api/action/logout', {method:'POST', headers:{'Content-Type':'application/json'}, body:'{}'});
        if (!response.ok) throw new Error('Sign out could not be completed. Please retry.');
        location.assign('/');
      } catch (error) {
        button.disabled = false;
        let message = document.getElementById('signout-error');
        if (!message) { message = document.createElement('span'); message.id = 'signout-error'; message.setAttribute('role','alert'); target.append(message); }
        message.textContent = error.message;
      }
    });
    target.append(button);
  };
  new MutationObserver(mount).observe(document.body, {childList:true, subtree:true});
  mount();
})();
