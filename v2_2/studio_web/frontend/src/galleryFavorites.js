// Owner reporting is derived from registered client lists; it never edits owner stars.
export function favoriteSources(data, asset) {
 const lists=Array.isArray(data.gallery_favorite_lists)?data.gallery_favorite_lists:[];
 return lists.filter(row=>row.gallery_id===asset.gallery_id&&!row.deleted_at&&Array.isArray(row.asset_ids)&&row.asset_ids.includes(asset.id));
}
export function isClientFavorite(data,asset){return Boolean(asset.favorite)||favoriteSources(data,asset).length>0;}
export function favoriteLabel(data,row){const visitor=(data.gallery_visitors||[]).find(v=>v.id===row.visitor_id&&v.gallery_id===row.gallery_id);return visitor?.email||row.email||'Client';}
