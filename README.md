# Anchor

Anchor is a multi-tenant AI customer-support platform: companies upload their help docs, and Anchor's AI agent answers their customers' tickets. It looks up the right documents, takes safe actions such as an order lookup or a refund with guardrails, and hands the ticket to a human with full context when it should.

You build it, one lesson at a time, in **[CodeClear's AI Engineering course](https://codeclear.dev)**. This repository is the course's reference code.

## Follow along lesson by lesson

Every lesson is one commit with a tag:

```sh
git tag --list 'lesson-*'                  # every lesson, in order
git checkout lesson-007-anchor-s-ai-service-boundary-calling-the-python   # the project exactly as that lesson leaves it
```

To see what one lesson added, compare its tag with the one before it:

```sh
git diff lesson-006-llm-foundations-transformer-architecture-and-tok lesson-007-anchor-s-ai-service-boundary-calling-the-python
```

Or open the same comparison on GitHub: `https://github.com/codecleardev/anchor/compare/<earlier-tag>...<later-tag>`.

## What is where

| Folder | What it holds |
|---|---|
| `app/`, `config/`, `db/`, `test/` | The Rails product: tenants, tickets, conversations, admin, the chat API |
| `anchor_ai/` | The Python AI service Rails calls: retrieval, the agent and its tools, guardrails (tests in `anchor_ai/tests/`) |
| `eval/` | Golden datasets, judges and the evaluation gate CI runs |
| `ops/` | Deploy, load tests, backups, runbooks |
| `labs/<lesson>/` | Small exercise scripts a single lesson uses to explore an idea |

## Run it in a Codespace

No setup on your machine: open any lesson in a cloud sandbox in your browser. You need a free GitHub account.

- **Open it.** On a lesson's Build part, choose "Open in a cloud sandbox" (or use `https://codespaces.new/codecleardev/anchor/tree/<lesson-tag>`). Keep the default machine (2 cores).
- **It sets itself up.** The container (`.devcontainer/`) has Ruby 3.4, Python 3.13, SQLite and Git. On first start it runs `.devcontainer/post-create.sh`, which does what "Run it on your machine" below does by hand: `bundle install`, a Python virtual environment in `.venv` with `anchor_ai/requirements.txt` installed, and `bin/rails db:prepare`. This takes a few minutes; wait for the line that starts `==> Ready`.
- **Use a new terminal.** Every new terminal activates `.venv` for you: the prompt starts with `(.venv)`. If it does not, run `source .venv/bin/activate`. Run the lesson's commands from the repository root, exactly as the lesson writes them.
- **You start inside Anchor.** The project already exists here, so skip a step that creates it (`rails new anchor`, `cd anchor`) or that asks you to install Ruby, Rails or Python.
- **When a lesson changes the dependencies**, install them again: `pip install -r anchor_ai/requirements.txt` after it changes that file, `bundle install` after it changes the `Gemfile`. `bash .devcontainer/post-create.sh` does both.
- **It is free within your allowance.** GitHub Free includes 120 core hours and 15 GB of storage a month (Pro: 180 and 20 GB). A 2-core codespace uses 2 core hours per hour it runs, so about 60 hours a month. With no payment method on your account, Codespaces simply stops when the allowance runs out; you are not billed. See your usage under GitHub Settings, Billing. CodeClear never charges for this.
- **Stop it when you are done**, so it stops using hours: in the codespace, open the Command Palette (Ctrl+Shift+P, or Cmd+Shift+P on a Mac) and run "Codespaces: Stop Current Codespace", or go to [github.com/codespaces](https://github.com/codespaces), open the "..." menu next to it and choose "Stop codespace". An idle codespace also stops on its own after 30 minutes by default. A stopped codespace still uses a little storage: delete it from the same menu once you have finished the lesson (copy out anything you want to keep first).

## Run it on your machine

You need Ruby 3.4, Python 3.13, SQLite and Git ([Set up your machine](https://codeclear.dev/courses/ai-engineering/setup) shows how to install them). Then, from the repository root:

```sh
git checkout <lesson-tag>                        # the lesson you are on

# Rails
bundle install
bin/rails db:prepare
RAILS_ENV=test bin/rails db:prepare

# Python (from the lesson that adds anchor_ai/ onwards)
python3 -m venv .venv
source .venv/bin/activate                        # again in every new terminal
pip install -r anchor_ai/requirements.txt
```

Check that it works:

```sh
bin/rails test                                   # the Rails suite
python3 -m pytest -q anchor_ai/tests             # the AI service suite
```

Run the Python commands with `.venv` active (the prompt starts with `(.venv)`); without it you get `No module named ...`. After you check out another lesson tag, run `bundle install` and `pip install -r anchor_ai/requirements.txt` again: later lessons add gems and packages.

Everything runs offline by default: model and embedding calls go through a deterministic fake, so you need no API key to follow the course. To call a real model, set `ANCHOR_LLM_MODE=live` and your provider key, as the lessons show.

## License

MIT. See [LICENSE](LICENSE).
