import { workspaceAppUrl } from './workspaceRouting.js';

export function appRoute({ pathname, hash }) {
  let match = pathname.match(/^\/client\/(?:gallery|galleries)\/([^/?#]+)(?:\/store)?\/?$/);
  if (match) return { type: 'gallery', id: decodeURIComponent(match[1]) };
  match = pathname.match(/^\/client\/studio\/(documents|invoices)\/([^/?#]+)\/?$/);
  if (match) return { type: match[1], id: decodeURIComponent(match[2]) };
  match = pathname.match(/^\/book\/([^/?#]+)\/?$/);
  if (match) return { type: 'booking', id: decodeURIComponent(match[1]) };
  if (pathname.startsWith('/client/')) return { type: 'client' };
  match = hash.match(/^#\/(?:albums|folio)\/([^/?#]+)\/?$/);
  return match ? { type: 'album', id: decodeURIComponent(match[1]) } : { type: 'studio' };
}

export function folioAlbumUrl(href, workspace, id) {
  if (!workspace?.workspace_identity) throw new Error('The workspace identity could not be verified.');
  const url = new URL(workspaceAppUrl({ origin: new URL(href).origin,
    configured: workspace.folio_url,
    identity: workspace.workspace_identity }));
  url.hash = id ? '/albums/' + encodeURIComponent(id) : '';
  return url.href;
}


export function ownerWorkspaceTitle(hash='') {
  return typeof hash==='string'&&/^#\/?manager(?:\/|$)/.test(hash)
    ?'Studio Manager · Studio':'Client Gallery · Studio';
}
