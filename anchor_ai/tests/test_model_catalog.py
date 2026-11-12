import json
import re
from datetime import date, timedelta
from pathlib import Path

from anchor_ai import observability

ROOT = Path(__file__).resolve().parents[2]
CATALOG = json.loads((ROOT / 'config' / 'models.json').read_text())
PRICE_KEYS = ('input', 'cached_input', 'cache_write_input', 'output')


def test_catalog_is_dated_and_sourced():
    as_of = date.fromisoformat(CATALOG['as_of'])
    assert as_of <= date.today()
    assert 'change' in CATALOG['note']
    assert CATALOG['sources'] and all(url.startswith('https://') for url in CATALOG['sources'].values())
    for name, entry in CATALOG['models'].items():
        assert entry['provider'] and entry['role'], name
        assert 'input' in entry and 'output' in entry, name


def test_telemetry_prices_come_from_the_catalog():
    assert observability.PRICE_VERSION == CATALOG['price_version']
    priced = {name: {key: entry[key] for key in PRICE_KEYS}
              for name, entry in CATALOG['models'].items() if all(key in entry for key in PRICE_KEYS)}
    assert observability.PRICES == priced
    assert {'gpt-4o-mini', 'anchor-reasoning-replay'} <= set(observability.PRICES)


def test_every_pinned_prompt_model_has_a_lifecycle_entry():
    registry = (ROOT / 'app' / 'services' / 'prompt_registry.rb').read_text()
    pinned = set(re.findall(r"model_id: '([^']+)'", registry))
    assert pinned and pinned <= set(CATALOG['pinned_snapshots'])
    horizon = date.fromisoformat(CATALOG['as_of']) + timedelta(days=90)
    due = sorted(f"{model} (shuts down {entry['shuts_down']}; replacement {entry['replacement']})"
                 for model, entry in CATALOG['pinned_snapshots'].items()
                 if model in pinned and date.fromisoformat(entry['shuts_down']) <= horizon)
    print(f"MODEL-CATALOG as of {CATALOG['as_of']}: review before shutdown: {', '.join(due) or 'none'}")


def test_live_default_is_a_listed_model_that_is_not_shutting_down():
    live = CATALOG['defaults']['live']
    entry = CATALOG['models'][live['model']]
    assert entry['provider'] == live['provider']
    horizon = date.fromisoformat(CATALOG['as_of']) + timedelta(days=90)
    assert 'shuts_down' not in entry or date.fromisoformat(entry['shuts_down']) > horizon
