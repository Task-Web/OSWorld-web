import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import studio_contact_forms as forms
import studio_owner_notifications as owner

AT = '2026-10-27T12:00:00+00:00'


def mailhub_delivery(sent, *, email_id=None):
    """Accept the request body shape that MailHub's POST /api/mail/deliver validates."""
    def deliver(message):
        assert set(message) == {'id', 'from', 'subject', 'body'}
        assert isinstance(message['from'].get('email'), str)
        sent.append(message)
        return {'email_id': email_id or message['id'], 'thread_id': 'T-1', 'timestamp': AT}
    return deliver


def published_form():
    state = {}
    form = forms.handle(state, 'contact_form.create', {'name': 'Enquiry'})['form']
    forms.handle(state, 'contact_form.publish', {'form_id': form['id']})
    return state, form['public_id']


ANSWERS = {'first_name': 'Ada', 'last_name': 'Lovelace', 'email': 'ada@example.test', 'message': 'Hello'}


class ContactFormDeliveryTest(unittest.TestCase):
    def test_submission_is_delivered_and_bound_to_the_mailhub_thread(self):
        state, public_id = published_form()
        sent = []
        forms.submit(state, public_id, {'answers': ANSWERS, 'request_id': 'request-0001'},
                     recipient='owner@example.test', send_mail=mailhub_delivery(sent))
        self.assertEqual(sent[0]['from'], {'name': 'Contact form visitor', 'email': 'ada@example.test'})
        message = state['messages'][0]
        self.assertEqual((message['thread_id'], message['source_email_id']), ('T-1', sent[0]['id']))
        self.assertEqual(state['contact_form_submissions'][0]['native_mail_id'], sent[0]['id'])

    def test_unconfirmed_delivery_leaves_state_unchanged(self):
        state, public_id = published_form()
        before = repr(state)
        with self.assertRaises(forms.ContactFormError) as raised:
            forms.submit(state, public_id, {'answers': ANSWERS}, recipient='owner@example.test',
                         send_mail=mailhub_delivery([], email_id='other'))
        self.assertEqual(raised.exception.status_code, 502)
        self.assertEqual(repr(state), before)


    def test_blank_native_thread_never_commits_a_form_submission(self):
        state, public_id = published_form()
        before = repr(state)
        with self.assertRaises(forms.ContactFormError):
            forms.submit(state, public_id, {'answers': ANSWERS, 'request_id': 'request-empty-thread'},
                         recipient='owner@example.test',
                         send_mail=lambda message: {'email_id': message['id'], 'thread_id': ''})
        self.assertEqual(repr(state), before)


class OwnerNotificationDeliveryTest(unittest.TestCase):
    def claimed(self):
        state = {}
        event = {'id': 'SN-1', 'category': 'payments', 'title': 'Invoice paid', 'body': 'INV-1',
                 'target': {'page': 'payments', 'sub': 'invoices', 'id': 'INV-1'}}
        owner.enqueue_new(state, [], [event], origin='https://studio.example.test', identity='ws', at=AT)
        return state, owner.claim(state, owner_email='owner@example.test', identity='ws', at=AT)

    def test_notification_links_the_activity_in_escaped_html(self):
        state = {}
        event = {'id': 'SN-2', 'category': 'payments', 'title': 'Paid <b>', 'body': 'A & B',
                 'target': {'page': 'payments', 'sub': 'invoices', 'id': 'INV-1'}}
        owner.enqueue_new(state, [], [event], origin='https://studio.example.test', identity='ws', at=AT)
        message = owner.claim(state, owner_email='owner@example.test', identity='ws', at=AT)['message']
        self.assertEqual(message['bodyFormat'], 'html')
        self.assertEqual(message['body'], '<p>Paid &lt;b&gt;</p><p>A &amp; B</p><p><a href="https://studio.example.test/'
                         '?cookie=ws#/manager/payments/invoices/INV-1">View in Studio Manager</a></p>')

    def test_receipt_for_the_claimed_id_marks_the_notification_sent(self):
        state, claim = self.claimed()
        receipt = {'email_id': claim['idempotency_key'], 'thread_id': 'T-2', 'timestamp': AT}
        row = owner.complete(state, claim['event_id'], claim['claim_token'], receipt, at=AT)
        self.assertEqual((row['status'], row['native_mail_id']), ('sent', claim['idempotency_key']))

    def test_receipt_for_another_message_is_uncertain(self):
        state, claim = self.claimed()
        receipt = {'email_id': 'other', 'thread_id': 'T-2', 'timestamp': AT}
        row = owner.complete(state, claim['event_id'], claim['claim_token'], receipt, at=AT)
        self.assertEqual(row['status'], 'uncertain')


if __name__ == '__main__':
    unittest.main()
