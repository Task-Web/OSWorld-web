/** Resolve a configured public suite link in the current workspace. */
export function workspaceAppUrl({ origin, configured, identity }) {
  if (!configured) throw new Error('This application link has not been configured.');
  const url = new URL(configured, origin);
  if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password) {
    throw new Error('This application link is invalid.');
  }
  url.searchParams.set('cookie', identity);
  return url.href;
}
