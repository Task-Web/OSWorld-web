"use strict";
// Both ticket sites use the same checkout protocol and distinct storefront themes.
window.applyTicketBrand = function (name) {
  const ticketmaster = String(name).toLowerCase() === 'ticketmaster';
  const brand = ticketmaster ? 'Ticketmaster' : 'Eventix';
  document.body.dataset.brand = ticketmaster ? 'ticketmaster' : 'eventix';
  const logo = document.getElementById('brand');
  if (logo) { logo.textContent = brand; logo.setAttribute('aria-label', brand + ' home'); }
  document.title = (document.body.dataset.pageTitle || 'Tickets') + ' | ' + brand;
};
