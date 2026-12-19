"""Merge one detached mail action into current Studio entities, without I/O."""
from copy import deepcopy


class ConcurrentDeliveryEdit(ValueError):
    pass


# Only Studio entity collections have identity-based merging. Other arrays are
# indivisible values: conflicting edits must be reviewed rather than guessed.
ROW_KEYS = {
    'projects': 'id', 'clients': 'id', 'galleries': 'id', 'assets': 'id',
    'documents': 'id', 'contracts': 'id', 'questionnaires': 'id', 'quotes': 'id',
    'invoices': 'id', 'payments': 'id', 'messages': 'id', 'events': 'id',
    'gallery_favorite_lists': 'id', 'gallery_share_jobs': 'id', 'gallery_share_history': 'id',
    'contact_form_submissions': 'id', 'campaigns': 'id', 'contacts': 'id',
    'delivery_ledger': 'delivery_key', 'test_deliveries': 'id',
}
MISSING = object()


def merge_changes(before, changed, current, path=()):
    """Preserve unrelated current fields; reject concurrent same-field changes."""
    if changed == before or changed == current:
        return current if current is MISSING else deepcopy(current)
    if current == before:
        return changed if changed is MISSING else deepcopy(changed)
    if isinstance(changed, dict) and isinstance(current, dict) and (isinstance(before, dict) or before is MISSING):
        before = {} if before is MISSING else before
        result = deepcopy(current)
        for key in before.keys() | changed.keys():
            value = merge_changes(before.get(key, MISSING), changed.get(key, MISSING),
                                  current.get(key, MISSING), (*path, key))
            if value is MISSING:
                result.pop(key, None)
            else:
                result[key] = value
        return result
    key = ROW_KEYS.get(path[-1]) if path else None
    if key and all(isinstance(rows, list) for rows in (before, changed, current)):
        def indexed(rows):
            if not all(isinstance(row, dict) and isinstance(row.get(key), str) for row in rows):
                raise ConcurrentDeliveryEdit('Concurrent change at ' + '.'.join(path))
            result = {row[key]: row for row in rows}
            if len(result) != len(rows):
                raise ConcurrentDeliveryEdit('Ambiguous entities at ' + '.'.join(path))
            return result
        old, new, latest = map(indexed, (before, changed, current))
        result = deepcopy(latest)
        for identifier in old.keys() | new.keys():
            value = merge_changes(old.get(identifier, MISSING), new.get(identifier, MISSING),
                                  latest.get(identifier, MISSING), (*path, identifier))
            if value is MISSING:
                result.pop(identifier, None)
            else:
                result[identifier] = value
        order = [row[key] for row in current] + [row[key] for row in changed if row[key] not in latest]
        return [result[identifier] for identifier in order if identifier in result]
    raise ConcurrentDeliveryEdit('Concurrent change at ' + '.'.join(path))
