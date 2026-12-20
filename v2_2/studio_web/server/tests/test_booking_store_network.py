"""Booking and simulated-store delivery callbacks use synthetic loopback services."""
import copy
import json

import pytest

from test_network_lock import services


def saved_state(service):
    with service.connection() as db:
        return json.loads(db.execute('SELECT state FROM workspaces WHERE identity=?', ('review',)).fetchone()[0])


def update_state(service, change):
    with service.app.test_request_context('/', headers={'Cookie': 'user_id=review'}):
        with service.LOCK, service.connection() as db:
            db.execute('BEGIN IMMEDIATE'); state = service.read_state(db)
            change(state)
            service.record(db, state, 'test.booking_store.edit', {})


def booking_request(service, client):
    def seed(state):
        state['session_types'] = [{'id': 'S1', 'name': 'Review session', 'description': '',
            'duration_minutes': 30, 'price': 0, 'currency': 'USD', 'location': 'Review studio',
            'buffer_before': 0, 'buffer_after': 0, 'minimum_notice_hours': 0,
            'availability': {day: [{'start': '09:00', 'end': '18:00'}] for day in ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun']}}]
    update_state(service, seed)
    path = '/api/client/studio/bookings/S1?studio=review'
    response = client.get(path)
    assert response.status_code == 200, response.get_json()
    slot = response.get_json()['days'][0]['slots'][0]['start']
    return path, {'start': slot, 'name': 'Ada', 'email': 'ada@example.test', 'phone': '', 'notes': ''}


def store_request(service, client):
    def seed(state):
        state['galleries'][0]['store_enabled'] = True
        state['assets'] = [{'id': 'A1', 'gallery_id': 'G1', 'filename': 'review.jpg',
                            'path': 'source/review.jpg', 'width': 1200, 'height': 800}]
    update_state(service, seed)
    # The native callback reads both routes; use a valid source asset path.
    for route in ['/api/client/galleries/G1', '/api/studio/workspace']:
        response = client.get(route)
        assert response.status_code == 200, response.get_json()
    base = '/api/client/galleries/G1/store'
    response = client.get(base)
    assert response.status_code == 200, response.get_json()
    response = client.post(base + '/actions', json={'type': 'cart.add', 'product_id': 'digital-single',
                           'variant_id': 'original', 'asset_id': 'A1', 'quantity': 1})
    assert response.status_code == 200, response.get_json()
    return base + '/actions', {'type': 'checkout', 'customer': {'name': 'Ada', 'email': 'ada@example.test'}, 'marketing_opt_in': False}


def test_booking_commits_slot_and_pending_receipt_before_unlocked_mail(services):
    service, client, callbacks, sent, mutate = services
    path, payload = booking_request(service, client)
    observed = []
    def during_delivery(service):
        def edit(state):
            booking = state['booking_requests'][0]
            assert booking['start'] == payload['start']
            assert booking['mail_receipts'][0]['status'] == 'sending'
            assert not any(slot['start'] == payload['start'] for day in service.studio_booking.available(state, 'S1')['days'] for slot in day['slots'])
            state['workspace']['name'] = 'Edited during booking delivery'
            state['events'][0]['notes'] = 'Concurrent event note'
            observed.append(booking['id'])
        update_state(service, edit)
    mutate.append(during_delivery)
    response = client.post(path, json=payload)
    assert response.status_code == 200, response.get_json()
    assert response.get_json()['notification_status'] == 'sent'
    assert response.get_json()['mail_committed'] is True
    state = saved_state(service)
    assert callbacks and observed and len(sent) == 1
    assert state['workspace']['name'] == 'Edited during booking delivery'
    assert state['events'][0]['notes'] == 'Concurrent event note'
    assert state['booking_requests'][0]['mail_receipts'][0]['status'] == 'sent'
    repeated = client.post(path, json=payload)
    assert repeated.status_code == 409 and len(sent) == 1


@pytest.mark.parametrize('failure,status,committed', [(400, 'failed', False), (500, 'unknown', None)])
def test_booking_survives_unconfirmed_email_without_freeing_or_retrying_slot(services, failure, status, committed):
    service, client, _, sent, _ = services
    path, payload = booking_request(service, client)
    service._test_mail_failures.append(failure)
    response = client.post(path, json=payload)
    assert response.status_code == 200, response.get_json()
    assert response.get_json()['notification_status'] == status
    assert response.get_json()['mail_committed'] is committed
    state = saved_state(service)
    assert len(state['booking_requests']) == len(state['events']) == 1
    assert state['booking_requests'][0]['mail_receipts'][0]['status'] == status
    assert client.post(path, json=payload).status_code == 409
    assert sent == [] and len(saved_state(service)['booking_requests'][0]['mail_receipts']) == 1


def test_checkout_commits_order_files_and_empty_cart_before_unlocked_mail(services):
    service, client, callbacks, sent, mutate = services
    path, payload = store_request(service, client)
    def during_delivery(service):
        def edit(state):
            value = state['gallery_store']; order = value['orders'][0]
            assert order['mail_receipts'][0]['status'] == 'sending'
            assert value['order_files'][order['id']][0]['id'] == 'A1'
            assert value['carts'][0]['items'] == []
            state['workspace']['name'] = 'Edited during checkout delivery'
            value['carts'][0]['items'].append(copy.deepcopy(order['items'][0]))
        update_state(service, edit)
    mutate.append(during_delivery)
    response = client.post(path, json=payload)
    assert response.status_code == 200, response.get_json()
    body = response.get_json()
    assert body['notification_status'] == 'sent' and body['notification_sent'] is True
    assert body['order']['mail_receipts'][0]['message_id']
    assert body['order']['items'][0]['preview_url'].startswith('/api/client/')
    state = saved_state(service)
    assert callbacks and len(sent) == 1
    assert state['workspace']['name'] == 'Edited during checkout delivery'
    assert len(state['gallery_store']['carts'][0]['items']) == 1
    assert state['gallery_store']['orders'][0]['notification_sent'] is True


@pytest.mark.parametrize('failure,status,committed', [(400, 'failed', False), (500, 'unknown', None)])
def test_checkout_survives_unconfirmed_mail_without_duplicate_order(services, failure, status, committed):
    service, client, _, sent, _ = services
    path, payload = store_request(service, client)
    service._test_mail_failures.append(failure)
    response = client.post(path, json=payload)
    assert response.status_code == 200, response.get_json()
    assert response.get_json()['notification_status'] == status
    assert response.get_json()['mail_committed'] is committed
    state = saved_state(service)
    assert len(state['gallery_store']['orders']) == 1
    assert state['gallery_store']['carts'][0]['items'] == []
    assert state['gallery_store']['orders'][0]['mail_receipts'][0]['status'] == status
    assert client.post(path, json=payload).status_code == 400
    assert sent == [] and len(saved_state(service)['gallery_store']['orders']) == 1


@pytest.mark.parametrize('action', [
    {'type': 'order.status', 'status': 'processing', 'tracking': ''},
    {'type': 'order.cancel', 'reason': 'Review cancellation'},
    {'type': 'order.refund', 'reason': 'Review refund'},
])
def test_owner_order_action_is_durable_unlocked_and_preserves_later_status(services, action):
    service, client, callbacks, sent, mutate = services
    path, payload = store_request(service, client)
    created = []
    def seed_order(state):
        # Exercise the owner route independently of checkout notification.
        visitor_id = state['gallery_store']['carts'][0]['visitor_id']
        result = service.gallery_store.client_action(state, 'G1', visitor_id, 'checkout',
            {'customer': payload['customer']}, state['assets'])
        created.append(result['order']['id'])
    update_state(service, seed_order)
    order_id = created[0]
    observed = []
    def during_delivery(service):
        def edit(state):
            order = state['gallery_store']['orders'][0]
            assert order['mail_receipts'][-1]['action'] == action['type']
            assert order['mail_receipts'][-1]['status'] == 'sending'
            observed.append(order['status'])
            # A later domain mutation/notification must survive completion of
            # this detached notification, including its newer visible status.
            order['status'] = 'later-review-state'
            order['mail_receipts'].append({'id': 'later-review-notification', 'action': 'review', 'status': 'unknown'})
            order.update(notification_status='unknown', notification_sent=None)
            state['workspace']['name'] = 'Edited during order status delivery'
        update_state(service, edit)
    mutate.append(during_delivery)
    response = client.post('/api/store/actions', json={**action, 'order_id': order_id})
    assert response.status_code == 200, response.get_json()
    assert response.get_json()['notification_status'] == 'sent'
    order = response.get_json()['store']['orders'][0]
    assert order['status'] == 'later-review-state' and order['notification_status'] == 'unknown'
    assert order['mail_receipts'][-2]['status'] == 'sent'
    assert order['mail_receipts'][-1]['status'] == 'unknown'
    assert observed and len(callbacks) == len(sent) == 1
    assert saved_state(service)['workspace']['name'] == 'Edited during order status delivery'
