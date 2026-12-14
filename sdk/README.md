# milkyway-sdk

Python client for the **Milkyway** shared memory layer.

## Install

```bash
pip install milkyway-sdk
```

Or from this repo:

```bash
cd sdk
pip install -e .
```

## Quick start

```python
from milkyway_sdk import MilkywayClient

client = MilkywayClient(base_url="https://YOUR-APP.onrender.com")

# Add a memory (name and memory_id must be different)
mem = client.add_memory(
    name="Prefer dark mode",
    content="User prefers dark UI and concise answers.",
    memory_id="pref_dark_mode",
    source_ai="API",
)
print(mem.id, mem.title)

# List memories
for m in client.list_memories(limit=20):
    print(m.memory_id, m.title, m.content[:60] if m.content else "")

# Health check
print(client.health())
```

## Publish to PyPI

```bash
cd sdk
python -m build
python -m twine upload dist/*
```

## API surface

| Method | Description |
|--------|-------------|
| `list_memories(limit=50)` | List recent memories |
| `add_memory(name, content="", memory_id=None, ...)` | Create a memory |
| `get_memory(memory_id)` | Best-effort fetch by id |
| `health()` | Reachability check |

Requires a running Milkyway instance (see the main project README).
