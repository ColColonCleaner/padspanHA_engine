# PadSpan HA, the rebuild

> [!WARNING]
> **Nobody can install this yet.** The tree holds the start of a rebuild, and it does not run in Home Assistant. The working product is [gbroeckling/padspanHA](https://github.com/gbroeckling/padspanHA).

PadSpan HA shows a home on its floor plan in Home Assistant, and it says which room each Bluetooth device is in. This repository rebuilds it as three parts:

- **The engine:** a Python process of its own. It takes the Bluetooth readings, computes each position, and keeps the data in one SQLite database.
- **The bridge:** a thin Home Assistant integration. It starts the engine, feeds it, and acts on Home Assistant for it.
- **The client:** the screens, in TypeScript and Svelte 5. Each screen takes a stream of changes and updates in place.

## Where to start

- [CONVERSION_PLAN.md](./CONVERSION_PLAN.md) gives the parts of the rebuild, their order, and the state of the work.
- [docs/01_ARCHITECTURE.md](./docs/01_ARCHITECTURE.md) is the first of twelve design documents, and it lists the others. They describe the target.

## What is here

| Folder | Content |
|---|---|
| `custom_components/padspan_ha/engine/` | The engine: its launcher, its process, the frames and the messages between the parts |
| `custom_components/padspan_ha/engine/storage/` | The script for the engine's database, and the one for the file of a capture. Beside them is the code that opens, writes, reads and migrates the database |
| `client/src/` | The message types of the client, which a tool writes |
| `tools/contract/` | The tool that writes the message schema and the client's types |
| `tools/schema/` | The check of the forms that the database script promises |
| `tools/docs/` | The check of the numbers and the links in the design documents |
| `tools/dependencies/` | The question to PyPI whether a pinned package has a known weakness |
| `docs/` | The design documents |
| `tests/engine/` | The tests of the engine |

## Run the tests

The tests need Python 3.12 or newer, and they do not need Home Assistant.

```bash
python -m pip install -r requirements_test.txt
python -m pytest
python -m ruff check
python -m mypy
python -m black --check .
python -m isort --check-only .
python tools/contract/generate.py --check
python tools/schema/check_forms.py
python tools/docs/check_docs.py
python tools/dependencies/check_weaknesses.py   # asks pypi.org
```

## License

Copyright (C) 2026 Garry Broeckling. PadSpan HA has two licenses: the [GNU General Public License v3.0](./LICENSE) for everyone, and a commercial license for a business that needs other terms. [LICENSING.md](./LICENSING.md) says more.

PadSpan is a trademark of Devcon Computer Services Limited. The GPL covers the code and not the name.
