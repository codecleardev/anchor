"""Offline checks of the exact request Anchor would send, per model family.

No test sends anything: an injected transport captures the request. The field
names are the ones the providers documented on config/models.json's as_of
date; these tests prove Anchor builds them, not that a provider accepts them.
"""
import json

import httpx
import pytest

from anchor_ai.llm_client import LlmClient
from anchor_ai.model_catalog import (catalog, chat_payload, default_model,
                                     is_live, responses_fields)
from anchor_ai.provider import (LiveProvider, ProviderError, ReplayProvider,
                                configured_provider)

REPLY = {'model': 'recorded', 'choices': [{'message': {'content': 'Yes, within 30 days.'},
                                          'finish_reason': 'stop'}],
         'usage': {'prompt_tokens': 9, 'completion_tokens': 5, 'total_tokens': 14}}
ASK = [{'role': 'system', 'content': 'Be helpful'},
       {'role': 'user', 'content': 'Can I return my boots?'}]


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    monkeypatch.delenv('OPENAI_MODEL', raising=False)
    monkeypatch.setenv('ANCHOR_LLM_MODE', 'offline')
    monkeypatch.setenv('OPENAI_API_KEY', 'dummy-test-key')


def captured(provider_class):
    sent = []
    def send(request):
        sent.append(request)
        return httpx.Response(200, json=REPLY)
    if provider_class is LiveProvider:
        provider = LiveProvider(httpx.MockTransport(send))
    else:
        provider = ReplayProvider()
        recorded = provider.send
        provider.send = lambda request: (sent.append(request), recorded(request))[1]
    LlmClient(provider).complete('Can I return my boots?', system='Be helpful', max_tokens=12)
    assert len(sent) == 1 and str(sent[0].url) == 'https://api.openai.com/v1/chat/completions'
    return json.loads(sent[0].content)


def test_one_file_names_both_defaults():
    data = catalog()
    assert data['as_of'] and all(url.startswith('https://') for url in data['sources'].values())
    assert default_model(live=False) == data['defaults']['replay']['model'] == 'gpt-4o-mini'
    assert default_model(live=True) == data['defaults']['live']['model'] == 'gpt-6-luna'


def test_live_switch_selects_a_live_provider(monkeypatch):
    assert not is_live(configured_provider())
    monkeypatch.setenv('ANCHOR_LLM_MODE', 'live')
    assert is_live(configured_provider())


def test_replay_request_is_unchanged():
    assert captured(ReplayProvider) == {
        'model': 'gpt-4o-mini', 'messages': ASK, 'max_tokens': 12}


def test_live_default_uses_the_reasoning_chat_shape():
    assert captured(LiveProvider) == {
        'model': 'gpt-6-luna',
        'messages': [{'role': 'developer', 'content': 'Be helpful'},
                     {'role': 'user', 'content': 'Can I return my boots?'}],
        'max_completion_tokens': 12, 'reasoning_effort': 'none'}


def test_older_chat_model_keeps_max_tokens(monkeypatch):
    monkeypatch.setenv('OPENAI_MODEL', 'gpt-4.1-2025-04-14')
    assert captured(LiveProvider) == {
        'model': 'gpt-4.1-2025-04-14', 'messages': ASK, 'max_tokens': 12}


def test_other_reasoning_models_get_an_effort_they_all_accept():
    body = chat_payload('gpt-6.1-sol', ASK, 40, live=True)
    assert body['reasoning_effort'] == 'low' and body['max_completion_tokens'] == 40
    assert 'max_tokens' not in body


def test_sampling_fields_only_with_effort_none():
    assert chat_payload('gpt-6-luna', ASK, 40, {'temperature': 0}, live=True)['temperature'] == 0
    with pytest.raises(ProviderError) as refused:
        chat_payload('gpt-6.1-sol', ASK, 40, {'temperature': 0}, live=True)
    assert refused.value.code == 'sampling_needs_reasoning_effort_none'


def test_live_never_guesses_an_unknown_model():
    assert chat_payload('my-local-model', ASK, 40)['max_tokens'] == 40
    with pytest.raises(ProviderError) as refused:
        chat_payload('my-local-model', ASK, 40, live=True)
    assert refused.value.code == 'unknown_model_family' and refused.value.status == 503


def test_responses_api_effort_field():
    assert responses_fields('gpt-6-luna', live=True) == {'reasoning': {'effort': 'none'}}
    assert responses_fields('gpt-4o-mini') == {}
