(() => {
  if (!location.hostname.endsWith('.rental.test')) return;
  const NativeDate = window.Date;
  let current, acceptedAt, running;
  const now = () => current + (running ? performance.now() - acceptedAt : 0);
  function accept(state) {
    const value = NativeDate.parse(state.clock);
    if (!Number.isFinite(value)) throw new Error('Invalid task clock');
    current = value; acceptedAt = performance.now(); running = Boolean(state.running);
    document.documentElement.dataset.rentalClock = state.clock;
  }
  try {
    const request = new XMLHttpRequest();
    request.open('GET', '/api/clock', false); request.send();
    if (request.status !== 200) throw new Error('Task clock unavailable');
    accept(JSON.parse(request.responseText));
  } catch (error) {
    document.documentElement.dataset.rentalClock = 'unavailable';
    console.error('Task clock initialization failed'); return;
  }
  window.Date = new Proxy(NativeDate, {
    apply() { return new NativeDate(now()).toString(); },
    construct(target, args, newTarget) { return Reflect.construct(target, args.length ? args : [now()], newTarget); },
    get(target, property, receiver) { return property === 'now' ? now : Reflect.get(target, property, receiver); }
  });
  setInterval(async () => {
    try { const response = await fetch('/api/clock', {cache:'no-store'}); if (!response.ok) throw new Error(); accept(await response.json()); }
    catch (error) { document.documentElement.dataset.rentalClock = 'unavailable'; }
  }, 1000);
})();
