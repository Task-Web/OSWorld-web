"""An original order and a later order must remain distinguishable at one desk."""
import copy
import pytest

from insurance_web.engine import Workbench
from insurance_web.tests.test_engine import scenario, act


def orders():
    s = scenario()
    s['documents'][1].update(title='Example Shop issued order', identifiers=['ORD-20'])
    s['documents'].append(dict(id='D3', claim_id='X1', initial=False,
        title='Example Shop successor order and payment record', file='later.pdf',
        identifiers=['ORD-21', 'ORD-20']))
    first = s['events'][0]
    first['investigation'] = dict(scope_any=['order', 'original', 'issued', 'confirmation'],
        identifiers=[{'text_any': ['ORD-20']}])
    second = copy.deepcopy(first)
    second.update(id='E2', documents=['D3'], subject='Later order')
    second['investigation'] = dict(scope_any=['order', 'payment', 'replacement', 'reorder'],
        identifiers=[{'text_any': ['ORD-20', 'ORD-21']}])
    s['events'].append(second)
    return s


def request(w, body):
    act(w, 'message', channel='email', to='vendor@example.test',
        subject='Order verification', body=body, refs=[], kind='Evidence request')
    act(w, 'check_updates')


@pytest.mark.parametrize('body', [
    'Please provide the issued original order ORD-20.',
    'Please send the original order confirmation for ORD-20.',
    'Please authenticate ORD-20 and provide your issued copy.',
])
def test_original_order_request_is_not_a_permanent_multiple_topic_clarification(body):
    w = Workbench(orders())
    request(w, body)
    assert 'D2' in w.state['visible']
    assert 'D3' not in w.state['visible']


def test_focused_followup_recovers_after_a_broad_request():
    w = Workbench(orders())
    request(w, 'For ORD-20 please provide the order records.')
    assert 'D2' not in w.state['visible'] and 'D3' not in w.state['visible']
    request(w, 'Please provide only the original order confirmation for ORD-20.')
    assert 'D2' in w.state['visible'] and 'D3' not in w.state['visible']


def test_repeating_original_request_does_not_harvest_unrequested_later_order():
    w = Workbench(orders())
    request(w, 'Please provide the issued original order ORD-20.')
    request(w, 'Please send the original order confirmation for ORD-20 again.')
    assert 'D2' in w.state['visible'] and 'D3' not in w.state['visible']
    assert 'already' in w.state['messages'][-1]['body'].lower()


def test_a_focused_successor_query_still_provides_just_its_record():
    w = Workbench(orders())
    request(w, 'Please provide the successor order and payment record for ORD-21.')
    assert 'D3' in w.state['visible'] and 'D2' not in w.state['visible']
