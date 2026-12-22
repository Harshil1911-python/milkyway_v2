# Milkyway

**Shared long-term memory for Claude, Grok, Cursor, and any MCP-compatible AI.**

Deploy once on **Render** → get a public MCP URL → connect Claude (or other AIs) with **OAuth**.
All AIs share the same SQLite memory store. Dashboard UI included.

### Dashboard auth
- Email **sign up** and **log in** (Google / GitHub buttons are shown but disabled for now).
- Default admin (if no users yet): `admin@milkyway.com` / `milkyway` (override with `MILKYWAY_ADMIN_EMAIL` / `MILKYWAY_ADMIN_PASSWORD`).
- Memories page: **Add Memory** / **All Memories** header actions. Each memory has a **name**, **content**, and editable **memory ID** (name ≠ ID). Edit and delete from the list.

### Python SDK (PyPI-ready)
```bash
cd sdk && pip install -e .
# or: python -m build && twine upload dist/*
```
```python
from milkyway_sdk import MilkywayClient
client = MilkywayClient("https://YOUR-APP.onrender.com")
client.add_memory(name="Prefer dark mode", content="…", memory_id="pref_dark")
print(client.list_memories())
```
See `sdk/README.md`.

```
Claude / Cursor / other AI
        │  Streamable HTTP MCP + OAuth
        ▼
https://YOUR-APP.onrender.com/mcp
https://YOUR-APP.onrender.com/oauth/*
https://YOUR-APP.onrender.com/          ← dashboard
        │
        ▼
     SQLite (same DB)
```

Same architecture as [estacle-starter](https://github.com/Harshil1911-python/estacle-starter).

---

## Deploy on Render (recommended)

1. Push this repo to GitHub.
2. [Render](https://render.com) → **New → Web Service** → connect the repo.
3. Settings:
   - **Runtime:** Python
   - **Build:** `pip install -r requirements.txt`
   - **Start:** `uvicorn asgi:app --host 0.0.0.0 --port $PORT`
4. Environment variables:
   | Key | Value |
   |-----|--------|
   | `SECRET_KEY` | long random string (or let Render generate) |
   | `PUBLIC_BASE_URL` | `https://<your-service>.onrender.com` |
   | `SESSION_COOKIE_SECURE` | `1` |
   | `MILKYWAY_ADMIN_EMAIL` | e.g. `you@example.com` |
   | `MILKYWAY_ADMIN_PASSWORD` | strong password |
   | `MCP_RELAX_HOST_CHECK` | `1` |
5. Deploy. Open the site URL and confirm the dashboard loads.

**MCP URL (give this to Claude):**

```text
https://<your-service>.onrender.com/mcp
```

Or use the included `render.yaml` Blueprint for one-click setup (still set `PUBLIC_BASE_URL` after the first deploy).

---

## Connect Claude

### Claude.ai (custom connector / remote MCP)

1. Settings → **Connectors** (or Custom MCP).
2. Add **Remote MCP server**.
3. URL: `https://YOUR-APP.onrender.com/mcp`
4. Complete OAuth when the browser opens → log in with your Milkyway admin email/password.
5. Tools appear: `save_memory`, `search_memories`, `list_memories`, …

### Claude Desktop

```json
{
  "mcpServers": {
    "milkyway": {
      "url": "https://YOUR-APP.onrender.com/mcp"
    }
  }
}
```

Complete OAuth when prompted.

---

## Local development

Local runs disable browser caching for HTML/CSS/JS so code changes appear on a normal refresh
(no redeploy needed). Use `--reload` so Python/template edits restart the server.

```bash
pip install -r requirements.txt
export PUBLIC_BASE_URL=http://127.0.0.1:5000
export SECRET_KEY=dev-secret
uvicorn asgi:app --host 0.0.0.0 --port 5000 --reload
# or: python app.py
```

- Dashboard: http://127.0.0.1:5000
- MCP: http://127.0.0.1:5000/mcp (returns 401 without token — expected)
- OAuth metadata: http://127.0.0.1:5000/.well-known/oauth-authorization-server

Default login for OAuth consent:

- Email: `admin@milkyway.com`
- Password: `milkyway`
  (override with `MILKYWAY_ADMIN_EMAIL` / `MILKYWAY_ADMIN_PASSWORD`)

---

## MCP tools

| Tool | Purpose |
|------|---------|
| `save_memory(title, content, source_ai, project)` | Store a fact / decision / preference |
| `search_memories(query, limit)` | Keyword search |
| `list_memories(limit, project?)` | Recent memories |
| `get_memory(id)` | One memory |
| `delete_memory(id)` | Remove |
| `list_projects()` / `create_project(name, description)` | Projects |
| `get_stats()` | Counts by AI / project |

---

## License

MIT
