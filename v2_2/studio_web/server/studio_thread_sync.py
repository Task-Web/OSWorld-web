"""Project authenticated workspace mail into Studio Inbox.

Legacy known-thread expansion preserves existing business links. The workspace
entrypoint also admits public inbox/sent mail owned by the authenticated user.
Native source_email_id makes projections idempotent; new threads get no inferred
client or project assignment.
Studio's own notification emails stay in MailHub without becoming client activity.
"""
from __future__ import annotations
import copy
from email.utils import parseaddr

from studio_owner_notifications import KEY as OWNER_NOTIFICATION_OUTBOX


def _owner_notification_ids(state: dict) -> set[str]:
    # The outbox records the native mail ID before sending, including deliveries
    # whose acknowledgement is still pending. Do not infer this from a subject
    # or sender: customer replies must continue to sync normally.
    return {
        row["idempotency_key"]
        for row in state.get(OWNER_NOTIFICATION_OUTBOX, [])
        if row.get("idempotency_key")
    }


def addresses(values):
    if not isinstance(values, list): values = [values] if values else []
    result = []
    for value in values:
        if isinstance(value, dict): result.append(str(value.get('email', '')).casefold())
        elif isinstance(value, str): result.append(parseaddr(value)[1].casefold())
    return result


def sync_known_threads(state, native):
    messages = state.get('messages', [])
    if not isinstance(native, dict) or not isinstance(native.get('emails'), list): return 0
    notification_ids = _owner_notification_ids(state)
    mailbox = [
        m
        for m in native["emails"]
        if isinstance(m, dict)
        and m.get("id")
        and m.get("threadId")
        and m["id"] not in notification_ids
    ]
    by_id = {m['id']: m for m in mailbox}
    # Backfill only an exact native ID binding, never sender/subject guessing.
    for message in messages:
        reference = message.get('source_email_id') or message.get('native_mail_message_id')
        actual = by_id.get(reference)
        if actual:
            # The existing portrait revision consumer uses legacy native_* aliases.
            # Verify the exact committed mail before giving it a normal reply binding.
            message.setdefault('source_email_id', actual['id'])
            if not (message.get('thread_id') or message.get('threadId')):
                message['thread_id'] = actual['threadId']
    threads = {}
    for message in messages:
        thread = message.get('thread_id') or message.get('threadId')
        if thread: threads.setdefault(thread, []).append(message)
    present = {m.get('source_email_id') for m in messages}
    owner = addresses(native.get('user', {}).get('email'))
    count = 0
    for mail in mailbox:
        thread = mail['threadId']
        if thread not in threads or mail['id'] in present or mail.get('folder') not in {'inbox', 'sent'}: continue
        outgoing = mail.get('folder') == 'sent'
        if outgoing and addresses(mail.get('from')) != owner: continue
        previous = threads[thread]
        projects = {m.get('project_id') for m in previous if m.get('project_id')}
        clients = {m.get('client_id') for m in previous if m.get('client_id')}
        sender = mail.get('from') or {}
        sender = sender if isinstance(sender, dict) else {'email': addresses(sender)[0]}
        row = {'id': 'CRM-' + mail['id'], 'source': 'mailhub', 'source_email_id': mail['id'], 'thread_id': thread,
               'subject': mail.get('subject', ''), 'body': mail.get('body', ''), 'body_format': mail.get('bodyFormat', 'text'),
               'from': copy.deepcopy(mail.get('from')), 'to': copy.deepcopy(mail.get('to', [])),
               'sender': sender.get('name') or sender.get('email'), 'sender_email': sender.get('email'),
               'reply_to_email': sender.get('email'), 'created_at': mail.get('timestamp'),
               'kind': 'outgoing' if outgoing else 'incoming', 'read': outgoing or bool(mail.get('read')),
               'project_id': next(iter(projects)) if len(projects) == 1 else None,
               'client_id': next(iter(clients)) if len(clients) == 1 else None,
               'attachments': copy.deepcopy(mail.get('attachments', []))}
        messages.append(row); present.add(mail['id']); count += 1
    return count


def sync_workspace_threads(state, native, *, workspace_identity, native_workspace_identity):
    "Project public mail from this exact workspace, without guessing CRM ownership."
    import re

    if (not isinstance(workspace_identity, str)
            or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', workspace_identity)
            or native_workspace_identity != workspace_identity):
        raise ValueError('Native mailbox workspace does not match Studio workspace')
    if (not isinstance(native, dict) or not isinstance(native.get('emails'), list)
            or not isinstance(native.get('user'), dict)):
        raise ValueError('Native mailbox public email list is unavailable')
    owner = addresses(native['user'].get('email'))
    if len(owner) != 1 or '@' not in owner[0]:
        raise ValueError('Native mailbox owner address is unavailable')
    skipped = {}
    eligible = []
    id_counts = {}
    for mail in native['emails']:
        if isinstance(mail, dict) and isinstance(mail.get('id'), str):
            id_counts[mail['id']] = id_counts.get(mail['id'], 0) + 1
    existing_ids = {m.get('id'): m for m in state.get('messages', [])}
    notification_ids = _owner_notification_ids(state)

    def reject(reason):
        skipped[reason] = skipped.get(reason, 0) + 1

    for mail in native['emails']:
        if (not isinstance(mail, dict)
                or not all(isinstance(mail.get(k), str) and 0 < len(mail[k]) <= 512
                           and not any(ord(c) < 32 for c in mail[k])
                           for k in ('id', 'threadId'))):
            reject('invalid_native_identity')
            continue
        if id_counts[mail['id']] != 1:
            reject('ambiguous_native_identity')
            continue
        if mail['id'] in notification_ids:
            reject('studio_owner_notification')
            continue
        existing = existing_ids.get('CRM-' + mail['id'])
        if existing and (existing.get('source_email_id') or existing.get('native_mail_message_id')) != mail['id']:
            reject('conflicting_projection_identity')
            continue
        sender = addresses(mail.get('from'))
        if len(sender) != 1 or '@' not in sender[0]:
            reject('invalid_sender')
            continue
        folder = mail.get('folder')
        if folder == 'inbox':
            if owner[0] not in addresses(mail.get('to')):
                reject('inbox_recipient_not_owner')
                continue
        elif folder == 'sent':
            if sender != owner:
                reject('sent_sender_not_owner')
                continue
        else:
            reject('not_inbox_or_sent')
            continue
        eligible.append(mail)

    scoped = {'user': native['user'], 'emails': eligible}
    added = sync_known_threads(state, scoped)
    messages = state.setdefault('messages', [])
    present = {m.get('source_email_id') or m.get('native_mail_message_id') for m in messages}
    new_threads = set()
    for mail in eligible:
        if mail['id'] in present:
            continue
        sender = mail['from']
        sender = sender if isinstance(sender, dict) else {'email': addresses(sender)[0]}
        outgoing = mail['folder'] == 'sent'
        messages.append({
            'id': 'CRM-' + mail['id'], 'source': 'mailhub',
            'source_email_id': mail['id'], 'thread_id': mail['threadId'],
            'subject': mail.get('subject', ''), 'body': mail.get('body', ''),
            'body_format': mail.get('bodyFormat', 'text'),
            'from': copy.deepcopy(mail.get('from')), 'to': copy.deepcopy(mail.get('to', [])),
            'sender': sender.get('name') or sender.get('email'),
            'sender_email': sender.get('email'), 'reply_to_email': sender.get('email'),
            'created_at': mail.get('timestamp'), 'kind': 'outgoing' if outgoing else 'incoming',
            'read': outgoing or bool(mail.get('read')), 'project_id': None, 'client_id': None,
            'attachments': copy.deepcopy(mail.get('attachments', [])),
        })
        present.add(mail['id'])
        new_threads.add(mail['threadId'])
        added += 1
    return {'added': added, 'scope_verified': True,
            'new_threads_without_business_assignment': len(new_threads),
            'skipped_by_reason': skipped}
