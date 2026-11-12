"""Which model Anchor calls, and which request fields that model accepts.

Both answers come from config/models.json, Anchor's one model file. Nothing
else in the code names a default model. The field rules there were checked
against the providers' API docs on the file's as_of date, not by a live call.
"""
import json
import os
from pathlib import Path

CATALOG_PATH = Path(__file__).resolve().parents[1] / 'config' / 'models.json'
SAMPLING_FIELDS = ('temperature', 'top_p', 'logprobs', 'top_logprobs')


def model_error(code):
    try:
        from .provider import ProviderError
    except ImportError:
        from provider import ProviderError
    return ProviderError(code, status=503)


def catalog():
    return json.loads(CATALOG_PATH.read_text())


def is_live(provider):
    """True when this provider (or one it wraps) makes real network calls."""
    for _ in range(4):
        if provider is None:
            return False
        if getattr(provider, 'live', False) is True:
            return True
        provider = getattr(provider, 'provider', None)
    return False


def default_model(live):
    """OPENAI_MODEL wins when set; otherwise the catalog default.

    A live call gets the live default. A replay only names the model its
    recordings came from, so replayed requests stay exactly as recorded.
    """
    chosen = os.environ.get('OPENAI_MODEL', '').strip()
    if chosen:
        return chosen
    return catalog()['defaults']['live' if live else 'replay']['model']


def request_family(model, data, live):
    for name, family in data['request_families'].items():
        if any(model == prefix or model.startswith((prefix + '-', prefix + '.'))
               for prefix in family['prefixes']):
            return family
    # Never guess the request shape of a real call.
    if live:
        raise model_error('unknown_model_family')
    return data['request_families']['replay_fixture']


def default_effort(model, family, data):
    live = data['defaults']['live']
    return live['reasoning_effort'] if model == live['model'] else family['fallback_reasoning_effort']


def chat_payload(model, messages, max_tokens, extra=None, *, live=False):
    """A Chat Completions body with the field names this model accepts."""
    data = catalog()
    family = request_family(model, data, live)
    extra = dict(extra or {})
    if family['token_limit_field'] == 'max_tokens':
        # Older chat models and recorded replays: the shape Anchor always sent.
        payload = {'model': model, 'messages': messages, 'max_tokens': max_tokens}
        if 'max_completion_tokens' in extra:
            payload.pop('max_tokens')
        payload.update(extra)
        return payload
    effort = extra.pop('reasoning_effort', None) or default_effort(model, family, data)
    role = family['instruction_role']
    payload = {'model': model,
               'messages': [dict(m, role=role) if m.get('role') == 'system' else m
                            for m in messages],
               'max_completion_tokens': extra.pop('max_completion_tokens', max_tokens),
               'reasoning_effort': effort}
    payload.update(extra)
    if effort != family['sampling_fields_need_effort'] and any(f in payload for f in SAMPLING_FIELDS):
        raise model_error('sampling_needs_reasoning_effort_none')
    return payload


def responses_fields(model, *, live=False):
    """Extra Responses API fields: a reasoning model gets an explicit effort."""
    data = catalog()
    family = request_family(model, data, live)
    if family['token_limit_field'] == 'max_tokens':
        return {}
    return {'reasoning': {'effort': default_effort(model, family, data)}}
