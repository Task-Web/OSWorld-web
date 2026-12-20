// Resolve an existing contact consistently for a legacy or newly created invoice.
// Display fallbacks must not leave a visible contact link pointing to a list.
export function invoiceContact(invoice, clients = [], projects = []) {
  const active = clients.filter(contact => !contact.deleted && !contact.deleted_at);
  const project = projects.find(item => item.id === invoice?.project_id);
  for (const id of [invoice?.client_id, project?.client_id, project?.primary_contact_id]) {
    const contact = active.find(item => item.id === id);
    if (contact) return contact;
  }
  const email = String(invoice?.client_email || project?.client_email || '').trim().toLowerCase();
  const byEmail = email && active.find(item => String(item.email || '').trim().toLowerCase() === email);
  return byEmail || {
    name: invoice?.client_name || project?.client_name,
    email: invoice?.client_email || project?.client_email,
  };
}

export function invoiceContactHref(invoice, clients = [], projects = []) {
  const contact = invoiceContact(invoice, clients, projects);
  return contact.id ? '#/manager/contacts/profile/' + encodeURIComponent(contact.id) : null;
}
