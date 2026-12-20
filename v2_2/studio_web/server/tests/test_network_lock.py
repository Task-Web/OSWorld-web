"""Real loopback callback regression; no deployed services or customer state."""
import copy
import importlib.util
import json
import os
import re
from html import unescape
from pathlib import Path
import sys
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from werkzeug.serving import make_server, WSGIRequestHandler

SERVER = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVER))


@pytest.fixture
def services(tmp_path, monkeypatch):
    monkeypatch.setenv('STUDIO_DATA', str(tmp_path / 'studio'))
    monkeypatch.setenv('STUDIO_PUBLIC_ORIGIN', 'http://127.0.0.1')
    spec = importlib.util.spec_from_file_location('studio_lock_test_app', SERVER / 'app.py')
    service = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(service)
    service.app.testing = True
    service.app.config.update(STUDIO_NATIVE_THREAD_SYNC=False, PUBLIC_CLIENT_ORIGIN='http://127.0.0.1')
    service.ADMIN_FILE.parent.mkdir(parents=True, exist_ok=True)
    service.ADMIN_FILE.write_text('synthetic-review-key')
    state = {'workspace': {'name': 'Review studio'}, 'projects': [], 'clients': [
        {'id': 'C1', 'name': 'Emily', 'email': 'emily@example.test', 'type': 'client'}],
        'documents': [{'id': 'Q1', 'kind': 'questionnaire', 'client_id': 'C1', 'project_id': None,
                       'title': 'Preferences', 'introduction': 'Tell us', 'questions': [
                           {'id': 'q1', 'label': 'Preference', 'type': 'short_text', 'required': False}],
                       'status': 'draft'}],
        'galleries': [{'id': 'G1', 'title': 'Preview', 'status': 'published', 'privacy': 'public', 'sets': []}],
        'assets': [], 'albums': [], 'invoices': [], 'events': [], 'messages': [],
        'studio_settings': {'contact_email': 'owner@example.test', 'address': '1 Review Road'},
        'gallery_settings': {'plan': 'basic'},
        'marketing': {'campaigns': [{'id': 'M1', 'name': 'Preview', 'status': 'draft',
            'email': {'title': 'Preview', 'message': 'Your photos', 'button_label': '', 'button_url': ''},
            'recipients': {'audience': 'all_sources', 'collection_ids': []}}],
            'contacts': [{'id': 'MC1', 'email': 'emily@example.test', 'status': 'subscribed', 'collection_ids': ['G1']}],
            'settings': {'business_address': '1 Review Road'}}}
    with service.connection() as db:
        db.execute('INSERT INTO workspaces VALUES (?,?)', ('review', json.dumps(state)))
        db.commit()
    web = make_server('127.0.0.1', 0, service.app, threaded=True,
                      request_handler=getattr(service, 'StudioRequestHandler', WSGIRequestHandler))
    studio_origin = f'http://127.0.0.1:{web.server_port}'
    service.app.config['PUBLIC_CLIENT_ORIGIN'] = studio_origin
    callbacks, sent, mutate = [], [], []
    service._test_mail_failures = []

    class Mail(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            self.reply({'mail': {'user': {'email': 'owner@example.test'}, 'emails': copy.deepcopy(sent)}})

        def do_POST(self):
            payload = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            if service._test_mail_failures:
                self.reply({'error': 'synthetic rejection'}, service._test_mail_failures.pop(0))
                return
            try:
                request = urllib.request.Request(studio_origin + '/api/client/galleries/G1',
                                                 headers={'Cookie': 'user_id=review'})
                with urllib.request.urlopen(request, timeout=1) as response:
                    observed = json.load(response)
                evidence = {'gallery': observed, 'invitations': []}
                for url in re.findall(r'http[^\s<>"\x27]+', payload.get('body', '')):
                    url = unescape(url)
                    if '/client/studio/documents/' in url:
                        api = url.replace('/client/studio/documents/', '/api/client/studio/documents/')
                        with urllib.request.urlopen(api, timeout=1) as response:
                            evidence['invitations'].append(json.load(response))
                workspace = urllib.request.Request(studio_origin + '/api/studio/workspace', headers={'Cookie': 'user_id=review'})
                with urllib.request.urlopen(workspace, timeout=1) as response:
                    evidence['share_jobs'] = json.load(response).get('gallery_share_jobs', [])
                callbacks.append(evidence)
                if mutate:
                    mutate.pop(0)(service)
            except Exception as error:
                self.reply({'error': type(error).__name__ + ': ' + str(error)}, 502)
                return
            if self.path == '/api/mail/deliver':
                message = payload['email']
                self.reply({'email_id': message['id'], 'thread_id': 'T1'})
                return
            message = {'id': 'native-' + str(len(sent)), 'threadId': 'T1', 'folder': 'sent',
                       'timestamp': '2026-10-29T00:00:00+00:00', **payload}
            recipients = message.get('to', [])
            if isinstance(recipients, str):recipients = [recipients]
            message['to'] = [{'name': item, 'email': item} if isinstance(item, str) else item for item in recipients]
            sent.append(message)
            result = {'mail': {'user': {'email': 'owner@example.test'}, 'emails': copy.deepcopy(sent)}}
            ack = getattr(service, '_test_native_ack', 'confirmed')
            if ack == 'empty': result['mail']['emails'] = []
            elif ack == 'missing_thread': result['mail']['emails'][-1]['threadId'] = ''
            elif ack == 'other_recipient': result['mail']['emails'][-1]['to'] = [{'name': 'Other', 'email': 'other@example.test'}]
            elif ack == 'modified_body': result['mail']['emails'][-1]['body'] = 'Different content'
            elif ack == 'attachments_changed': result['mail']['emails'][-1]['attachments'] = [{'id': 'unexpected'}]
            self.reply(result)

        def reply(self, payload, status=200):
            body = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    mail = ThreadingHTTPServer(('127.0.0.1', 0), Mail)
    monkeypatch.setenv('MAILHUB_ORIGIN', f'http://127.0.0.1:{mail.server_port}')
    threads = [threading.Thread(target=x.serve_forever, daemon=True) for x in (web, mail)]
    for thread in threads:
        thread.start()
    client = service.app.test_client()
    service._test_studio_origin = studio_origin
    client.set_cookie('user_id', 'review')
    yield service, client, callbacks, sent, mutate
    web.shutdown()
    mail.shutdown()
    web.server_close()
    mail.server_close()
    for thread in threads:
        thread.join(timeout=3)


@pytest.mark.parametrize('payload', [
    {'type': 'questionnaire.send', 'questionnaire_id': 'Q1', 'mode': 'email'},
    {'type': 'gallery.share', 'gallery_id': 'G1', 'to': ['emily@example.test'], 'subject': 'Preview', 'body': 'Review'},
    {'type': 'marketing.campaign.send', 'campaign_id': 'M1'},
])
def test_mail_callback_reads_studio_without_lock_or_writer_transaction(services, payload):
    service, client, callbacks, sent, _ = services
    response = client.post('/api/action', json=payload)
    assert response.status_code == 200, response.get_json()
    body = response.get_json()
    assert callbacks, body
    assert len(sent) == 1, body
    if payload['type'] == 'marketing.campaign.send':
        assert body['campaign']['status'] == 'sent' and body['send_summary']['sent'] == 1
    if payload['type'] == 'questionnaire.send':
        assert callbacks[0]['invitations'][0]['status'] == 'sending'
    if payload['type'] == 'gallery.share':
        assert body['sent_count'] == 1 and body['status'] == 'sent'
        assert callbacks[0]['share_jobs'][0]['status'] == 'sending'
        # The worker claim is durable before external delivery, not just in RAM.
        with service.connection() as db:
            state = json.loads(db.execute('SELECT state FROM workspaces WHERE identity=?', ('review',)).fetchone()[0])
        assert state['gallery_share_jobs'][0]['status'] == 'sent'


def test_unrelated_concurrent_edit_survives_business_mail_completion(services):
    service, client, callbacks, sent, mutate = services
    def edit(service):
        with service.app.test_request_context('/', headers={'Cookie': 'user_id=review'}):
            with service.LOCK, service.connection() as db:
                db.execute('BEGIN IMMEDIATE')
                state = service.read_state(db)
                state['workspace']['name'] = 'Edited during mail'
                service.record(db, state, 'test.concurrent.edit', {})
    mutate.append(edit)
    response = client.post('/api/action', json={'type': 'questionnaire.send', 'questionnaire_id': 'Q1', 'mode': 'email'})
    assert response.status_code == 200, response.get_json()
    with service.connection() as db:
        state = json.loads(db.execute('SELECT state FROM workspaces WHERE identity=?', ('review',)).fetchone()[0])
    assert state['workspace']['name'] == 'Edited during mail'
    assert state['documents'][0]['status'] == 'sent'
    assert len(sent) == 1


def test_conflicting_edit_preserves_cancellation_and_reports_real_delivery(services):
    service, client, _, sent, mutate = services
    def cancel(service):
        with service.app.test_request_context('/', headers={'Cookie': 'user_id=review'}):
            with service.LOCK, service.connection() as db:
                db.execute('BEGIN IMMEDIATE')
                state = service.read_state(db)
                state['documents'][0]['status'] = 'cancelled'
                service.record(db, state, 'test.concurrent.cancel', {})
    mutate.append(cancel)
    response = client.post('/api/action', json={'type': 'questionnaire.send', 'questionnaire_id': 'Q1', 'mode': 'email'})
    assert response.status_code == 409, response.get_json()
    assert response.get_json()['mail_committed'] is True
    with service.connection() as db:
        state = json.loads(db.execute('SELECT state FROM workspaces WHERE identity=?', ('review',)).fetchone()[0])
    assert state['documents'][0]['status'] == 'cancelled'
    assert len(sent) == 1


def test_public_favorite_submission_callback_is_unlocked(services):
    service, client, callbacks, sent, _ = services
    response = client.post('/api/client/galleries/G1/session', json={'email': 'emily@example.test'})
    assert response.status_code == 200, response.get_json()
    response = client.post('/api/client/galleries/G1/actions', json={'type': 'favorite.list.create', 'name': 'Selected'})
    assert response.status_code == 200, response.get_json()
    identifier = response.get_json()['favorite_list']['id']
    response = client.post('/api/client/galleries/G1/actions', json={'type': 'favorite.submit', 'list_id': identifier})
    assert response.status_code == 200, response.get_json()
    assert response.get_json()['notification_sent'] is True
    assert len(callbacks) == len(sent) == 1


def test_public_form_completion_and_idempotent_retry(services):
    service, client, callbacks, _, _ = services
    with service.app.test_request_context('/', headers={'Cookie': 'user_id=review'}):
        with service.LOCK, service.connection() as db:
            state = service.read_state(db)
            form = service.studio_contact_forms.handle(state, 'contact_form.create', {'name': 'Enquiry'})['form']
            service.studio_contact_forms.handle(state, 'contact_form.publish', {'form_id': form['id']})
            service.record(db, state, 'test.form', {})
    payload = {'answers': {'first_name': 'Ada', 'last_name': 'Lovelace', 'email': 'ada@example.test', 'message': 'Hello'}, 'request_id': 'review-request-001'}
    path = '/api/client/studio/contact-forms/' + form['public_id']
    response = client.post(path, json=payload)
    assert response.status_code == 200, response.get_json()
    repeated = client.post(path, json=payload)
    assert repeated.status_code == 200 and repeated.get_json() == response.get_json()
    assert len(callbacks) == 1


def test_explicit_rejection_is_retryable_without_claiming_delivery(services):
    service, client, _, sent, _ = services
    service._test_mail_failures.append(400)
    payload = {'type': 'questionnaire.send', 'questionnaire_id': 'Q1', 'mode': 'email'}
    rejected = client.post('/api/action', json=payload)
    assert rejected.status_code == 502 and rejected.get_json()['mail_committed'] is False
    assert sent == []
    repeated = client.post('/api/action', json=payload)
    assert repeated.status_code == 200, repeated.get_json()
    assert len(sent) == 1
    with service.connection() as db:
        state = json.loads(db.execute('SELECT state FROM workspaces WHERE identity=?', ('review',)).fetchone()[0])
    assert state['documents'][0]['status'] == 'sent'
    assert 'delivery_status' not in state['documents'][0]


def test_uncertain_delivery_is_not_reported_absent_or_blindly_retried(services):
    service, client, _, sent, _ = services
    service._test_mail_failures.append(500)
    payload = {'type': 'questionnaire.send', 'questionnaire_id': 'Q1', 'mode': 'email'}
    uncertain = client.post('/api/action', json=payload)
    assert uncertain.status_code == 502 and uncertain.get_json()['mail_committed'] is None
    repeated = client.post('/api/action', json=payload)
    assert repeated.status_code == 409, repeated.get_json()
    assert sent == []


def test_access_log_omits_tokens_in_both_path_and_query(services, caplog):
    service, _, _, _, _ = services
    marker = 'synthetic-private-invitation'
    with caplog.at_level('INFO', logger='werkzeug'):
        try:
            urllib.request.urlopen(service._test_studio_origin + '/client/' + marker + '?token=' + marker, timeout=2)
        except urllib.error.HTTPError:
            pass
    assert marker not in caplog.text



def test_same_campaign_is_claimed_before_network_delivery(services):
    service, client, _, sent, mutate = services
    second = []
    def concurrent_send(service):
        request = urllib.request.Request(service._test_studio_origin + '/api/action',
            data=json.dumps({'type': 'marketing.campaign.send', 'campaign_id': 'M1'}).encode(),
            headers={'Content-Type': 'application/json', 'Cookie': 'user_id=review'}, method='POST')
        try:
            with urllib.request.urlopen(request, timeout=2) as response:
                second.append(response.status)
        except urllib.error.HTTPError as error:
            second.append(error.code)
    mutate.append(concurrent_send)
    response = client.post('/api/action', json={'type': 'marketing.campaign.send', 'campaign_id': 'M1'})
    assert response.status_code == 200, response.get_json()
    assert second == [409]
    assert len(sent) == 1
    assert response.get_json()['send_summary']['sent'] == 1


@pytest.mark.parametrize('entrypoint', [
    SERVER / 'app.py',
    SERVER.parents[1] / 'folioworks_web/server/folio_app.py',
])
def test_application_error_log_uses_route_pattern_not_private_path(tmp_path, monkeypatch, caplog, entrypoint):
    monkeypatch.setenv('STUDIO_DATA', str(tmp_path / 'studio'))
    monkeypatch.setenv('FOLIO_DATA', str(tmp_path / 'folio'))
    monkeypatch.syspath_prepend(str(entrypoint.parent))
    spec = importlib.util.spec_from_file_location('private_log_' + entrypoint.stem, entrypoint)
    service = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(service)
    service.app.config.update(TESTING=False, PROPAGATE_EXCEPTIONS=False)
    def fail(token):
        raise RuntimeError('Synthetic application failure remains visible')
    service.app.add_url_rule('/_review_failure/<token>', view_func=fail)
    handler = getattr(service, 'StudioRequestHandler', getattr(service, 'FolioRequestHandler', WSGIRequestHandler))
    web = make_server('127.0.0.1', 0, service.app, threaded=True, request_handler=handler)
    thread = threading.Thread(target=web.serve_forever, daemon=True)
    thread.start()
    marker = 'synthetic-private-error-route'
    try:
        with caplog.at_level('ERROR'):
            with pytest.raises(urllib.error.HTTPError) as raised:
                urllib.request.urlopen(f'http://127.0.0.1:{web.server_port}/_review_failure/{marker}?token={marker}', timeout=3)
        assert raised.value.code == 500
        assert marker not in caplog.text
        assert 'Synthetic application failure remains visible' in caplog.text
        assert '/_review_failure/<token>' in caplog.text
    finally:
        web.shutdown(); web.server_close(); thread.join(timeout=3)


def test_real_mailhub_application_normalizes_and_commits_studio_send(services, tmp_path, monkeypatch):
    import socket
    import subprocess
    import time
    service, client, _, _, _ = services
    backend = SERVER.parents[1] / 'mailhub_web/backend'
    with socket.socket() as reserve:
        reserve.bind(('127.0.0.1', 0)); port = reserve.getsockname()[1]
    origin = f'http://127.0.0.1:{port}'
    env = dict(os.environ, PYTHONPATH=str(backend), FILES_DIR=str(tmp_path / 'mail-files'), ENV_FILE='/dev/null',
               NO_PROXY='127.0.0.1,localhost', PYTHONDONTWRITEBYTECODE='1')
    log = tmp_path / 'real-mailhub.log'
    with log.open('w') as output:
        process = subprocess.Popen([sys.executable, '-B', '-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1',
                                    '--port', str(port), '--no-access-log', '--log-level', 'warning'],
                                   cwd=tmp_path, env=env, stdout=output, stderr=subprocess.STDOUT)
        try:
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    pytest.fail('Real MailHub startup failed: ' + log.read_text()[-1000:])
                try:
                    urllib.request.urlopen(origin + '/health', timeout=1).close()
                    break
                except OSError:
                    time.sleep(0.1)
            else:
                pytest.fail('Real MailHub startup timed out')
            seed = {'data': {'user': {'userId': 'owner', 'username': 'Review Owner', 'avatar': '', 'email': 'owner@example.test'},
                             'emails': [], 'labels': [], 'drafts': []}}
            request = urllib.request.Request(origin + '/api/state', data=json.dumps(seed).encode(),
                       headers={'Content-Type': 'application/json', 'Cookie': 'user_id=review'}, method='PUT')
            with urllib.request.urlopen(request, timeout=3) as response:
                assert response.status == 200
            monkeypatch.setenv('MAILHUB_ORIGIN', origin)
            response = client.post('/api/action', json={'type': 'questionnaire.send', 'questionnaire_id': 'Q1', 'mode': 'email'})
            assert response.status_code == 200, response.get_json()
            request = urllib.request.Request(origin + '/api/mail/state', headers={'Cookie': 'user_id=review'})
            with urllib.request.urlopen(request, timeout=3) as reply:
                mailbox = json.load(reply)['mail']
            sent = [message for message in mailbox['emails'] if message['folder'] == 'sent']
            assert len(sent) == 1 and sent[0]['to'] == [{'name': 'emily@example.test', 'email': 'emily@example.test'}]
            assert sent[0]['id'] and sent[0]['threadId'] and '/client/studio/documents/Q1?token=' in sent[0]['body']
            with service.connection() as db:
                state = json.loads(db.execute('SELECT state FROM workspaces WHERE identity=?', ('review',)).fetchone()[0])
            assert state['documents'][0]['status'] == 'sent'
            assert 'delivery_status' not in state['documents'][0]
            # Exercise a legitimate attachment through MailHub's real upload and
            # send validators too; no Studio attachment-registry GUI claim.
            import httpx
            payload = b'Synthetic attachment for native contract validation.'
            with httpx.Client(trust_env=False, cookies={'user_id': 'review'}) as http:
                upload = http.post(origin + '/api/files', files={'files': ('review.txt', payload, 'text/plain')})
                assert upload.status_code == 200
                metadata = upload.json()['files'][0]
                with service.app.test_request_context('/', headers={'Cookie': 'user_id=review'}):
                    acknowledgement = service.native_mail({'to': 'emily@example.test', 'subject': 'Review attachment',
                        'body': 'A synthetic attachment', 'attachments': [metadata]})
                assert acknowledgement['sent_message']['attachments'][0]['id'] == metadata['id']
                source = acknowledgement['sent_message']
                with service.app.test_request_context('/', headers={'Cookie': 'user_id=review'}):
                    reply = service.native_mail({
                        'threadId': source['threadId'], 'reply_to_native_id': source['id'],
                        'to': 'emily@example.test', 'body': 'Reply from Studio', 'attachments': [metadata],
                    })
                assert reply['sent_message']['id'] == reply['email_id'] != source['id']
                assert reply['sent_message']['threadId'] == source['threadId']
                assert 'Reply from Studio' in reply['sent_message']['body']
                assert reply['sent_message']['attachments'][0]['id'] == metadata['id']
                binding = service.studio_native_reply.prepare(acknowledgement, 'review', {
                    'threadId': source['threadId'], 'reply_to_native_id': source['id'],
                    'to': 'emily@example.test',
                })
                for invalid_id in (None, source['id'], 'not-in-mailbox'):
                    with pytest.raises(service.studio_native_reply.ReplyBindingError):
                        service.studio_native_reply.committed(binding, {**reply, 'email_id': invalid_id})
                downloaded = http.get(origin + metadata['url'])
                assert downloaded.status_code == 200 and downloaded.content == payload
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill(); process.wait(timeout=5)


@pytest.mark.parametrize('ack', ['empty', 'missing_thread', 'other_recipient', 'modified_body', 'attachments_changed'])
def test_unmatched_native_ack_never_marks_business_delivery_sent(services, ack):
    service, client, _, sent, _ = services
    service._test_native_ack = ack
    payload = {'type': 'questionnaire.send', 'questionnaire_id': 'Q1', 'mode': 'email'}
    response = client.post('/api/action', json=payload)
    assert response.status_code == 502, response.get_json()
    assert response.get_json()['mail_committed'] is None
    repeated = client.post('/api/action', json=payload)
    assert repeated.status_code == 409
    assert len(sent) == 1
    with service.connection() as db:
        state = json.loads(db.execute('SELECT state FROM workspaces WHERE identity=?', ('review',)).fetchone()[0])
    assert state['documents'][0]['status'] == 'draft'
    assert state['documents'][0]['delivery_status'] == 'unknown'


def test_related_document_edit_is_not_silently_marked_sent(services):
    service, client, _, sent, mutate = services
    def edit(service):
        with service.app.test_request_context('/', headers={'Cookie': 'user_id=review'}):
            with service.LOCK, service.connection() as db:
                state = service.read_state(db)
                state['documents'][0]['title'] = 'Changed during transmission'
                service.record(db, state, 'test.related.edit', {})
    mutate.append(edit)
    response = client.post('/api/action', json={'type': 'questionnaire.send', 'questionnaire_id': 'Q1', 'mode': 'email'})
    assert response.status_code == 409, response.get_json()
    assert response.get_json()['mail_committed'] is True
    assert len(sent) == 1
    with service.connection() as db:
        state = json.loads(db.execute('SELECT state FROM workspaces WHERE identity=?', ('review',)).fetchone()[0])
    assert state['documents'][0]['title'] == 'Changed during transmission'
    assert state['documents'][0]['status'] == 'draft'
    assert state['documents'][0]['delivery_status'] == 'delivered_conflict'


def test_campaign_explicit_rejection_can_be_retried(services):
    service, client, _, sent, _ = services
    service._test_mail_failures.append(400)
    payload = {'type': 'marketing.campaign.send', 'campaign_id': 'M1'}
    rejected = client.post('/api/action', json=payload)
    assert rejected.status_code == 200, rejected.get_json()
    assert rejected.get_json()['send_summary']['failed'] == 1
    assert rejected.get_json()['send_summary']['unknown'] == 0
    repeated = client.post('/api/action', json=payload)
    assert repeated.status_code == 200, repeated.get_json()
    assert repeated.get_json()['send_summary']['sent'] == 1
    assert len(sent) == 1
    replay = client.post('/api/action', json=payload)
    assert replay.status_code == 200 and replay.get_json()['send_summary']['sent'] == 1
    assert len(sent) == 1
