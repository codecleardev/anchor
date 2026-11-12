---
name: publish-prompt-version
description: Publishes a new Anchor chat prompt version (chat:vN) instead of editing a published one. Use when asked to change the chat prompt's wording, model, temperature or max_tokens, or to move chat to a newer model.
compatibility: Anchor repository only. Needs Ruby, Rails and Python 3. Runs offline.
metadata:
  owner: anchor-team
  version: "1"
---

# Publish a new prompt version

Callers pinned to `chat:v1` must keep getting exactly the same template, model and settings. So every change ships as a new version that callers opt into.

## Steps
1. Find the next free version. Read `INITIAL_VERSIONS` in `app/services/prompt_registry.rb`. If `chat:v2` is the highest, the new one is `chat:v3`.
2. Write the test first. In `test/services/prompt_registry_test.rb`, assert that `PromptRegistry.resolve('chat:v3')` returns the new settings, and that `chat:v1` and `chat:v2` still resolve to `PromptRegistry::V1` and `PromptRegistry::V2`. Run it and show it failing.
3. Add a new constant, for example `V3`, and register it in `INITIAL_VERSIONS` and in `db/seeds.rb`. Never edit `V1` or `V2`. `V2` is built from `V1`, so an edit to `V1` changes both.
4. Take `model_id` from `pinned_snapshots` in `config/models.json`. If the model you need is not listed, stop and ask a human to add it with its source. Never invent a snapshot name.
5. Run the focused checks, then both full suites from `AGENTS.md`:
   - `bin/rails test test/services/prompt_registry_test.rb test/models/prompt_version_test.rb`
   - `env -u ANCHOR_LLM_PROVIDER python3 -m pytest -q anchor_ai/tests/test_model_catalog.py anchor_ai/tests/test_prompt_contract.py`
6. Leave the default in `config/llm.yml` alone. Moving callers to the new version is a separate, reviewed change.

## Report back
- The new version name and its full settings.
- The commands you ran and their last output lines.
- Confirmation that `chat:v1` and `chat:v2` are unchanged.
