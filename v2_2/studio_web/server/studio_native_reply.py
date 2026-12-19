"""Verify the reply recipient and read MailHub's committed reply by ID."""


class ReplyBindingError(ValueError):
    def __init__(self, message, status_code=409):
        super().__init__(message)
        self.status_code = status_code


def addresses(value):
    if value is None:
        return []
    if isinstance(value, (str, dict)):
        value = [value]
    if not isinstance(value, list):
        raise ReplyBindingError('Native mail addresses are invalid')
    result = []
    for item in value:
        raw = item.get('email') if isinstance(item, dict) else item
        if not isinstance(raw, str) or not raw.strip() or '@' not in raw:
            raise ReplyBindingError('Native mail addresses are invalid')
        result.append(raw.strip().casefold())
    return result


def snapshot_mail(snapshot, identity):
    if not isinstance(snapshot, dict) or snapshot.get('user_id') != identity:
        raise ReplyBindingError('Native reply workspace cannot be verified')
    mail = snapshot.get('mail')
    if not isinstance(mail, dict) or not isinstance(mail.get('emails'), list):
        raise ReplyBindingError('Native reply mailbox cannot be verified')
    return mail


def prepare(snapshot, identity, message):
    mail = snapshot_mail(snapshot, identity)
    owner = addresses(mail.get('user', {}).get('email'))
    intended = addresses(message.get('to'))
    if len(owner) != 1 or len(intended) != 1 or owner == intended:
        raise ReplyBindingError('Reply recipient cannot be verified')
    reference_id = message.get('reply_to_native_id')
    if not isinstance(reference_id, str) or not reference_id:
        raise ReplyBindingError('Native reply reference is missing. Open the original message in MailHub.')
    rows = mail['emails']
    if any(not isinstance(row, dict) or not isinstance(row.get('id'), str) or not row['id'] for row in rows):
        raise ReplyBindingError('Native reply mailbox identifiers are uncertain')
    references = [row for row in rows if row['id'] == reference_id]
    if len(references) != 1 or references[0].get('threadId') != message.get('threadId'):
        raise ReplyBindingError('Native reply reference is ambiguous or belongs to another thread')
    source = references[0]
    source_sender = addresses(source.get('from'))
    reply_all = False
    if source_sender == owner and source.get('folder') == 'sent':
        # Permit it only when its complete actual recipient set is the intended one.
        recipients = [value for value in addresses(source.get('to')) + addresses(source.get('cc')) if value != owner[0]]
        if recipients != intended:
            raise ReplyBindingError('Sent-message reply recipients are uncertain. Open the original client message.')
        reply_all = True
    elif source_sender != intended:
        raise ReplyBindingError('Native reply reference does not match the intended recipient')
    return {'identity': identity, 'reference_id': reference_id, 'reply_all': reply_all,
            'thread_id': message['threadId'], 'to': intended, 'owner': owner,
            'before_ids': {row['id'] for row in rows}}


def committed(context, response):
    uncertain = 'Mail delivery is uncertain. Inspect the original MailHub thread before resending.'
    if not isinstance(response, dict) or response.get('user_id') != context['identity']:
        raise ReplyBindingError(uncertain, 502)
    email_id = response.get('email_id')
    if not isinstance(email_id, str) or not email_id or email_id in context['before_ids']:
        raise ReplyBindingError(uncertain, 502)
    mail = snapshot_mail(response, context['identity'])
    matches = [row for row in mail['emails'] if isinstance(row, dict) and row.get('id') == email_id]
    if len(matches) != 1:
        raise ReplyBindingError(uncertain, 502)
    row = matches[0]
    if (row.get('folder') != 'sent' or row.get('threadId') != context['thread_id']
            or addresses(row.get('from')) != context['owner'] or addresses(row.get('to')) != context['to']
            or addresses(row.get('cc')) or addresses(row.get('bcc'))):
        raise ReplyBindingError(uncertain, 502)
    return row
