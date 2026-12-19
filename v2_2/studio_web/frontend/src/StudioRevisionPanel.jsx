import React from 'react';
import {rows, day, Badge, goto} from './StudioUI';

export default function StudioRevisionPanel({data, project}) {
  const revision = project.current_revision;
  if (!revision) return null;
  const items = rows(data.work_items).filter(item => item.project_id === project.id && item.revision_id === revision.id);
  return <section className="sm-flat-section" aria-label="Client revision">
    <div className="sm-section-heading"><h2>Client revision</h2><Badge status={revision.status}/></div>
    <p className="sm-muted">Requested {day(revision.requested_at)}</p>
    {items.map(item => <div className="sm-related-row" key={item.id}><div><strong>{item.title}</strong><small>{String(item.status).replaceAll('_', ' ')}</small></div></div>)}
    <button className="sm-text-button" onClick={() => goto('inbox')}>View client conversation</button>
  </section>;
}
