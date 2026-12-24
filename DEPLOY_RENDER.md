# Render deploy (memory persistence + speed)

## Why builds were slow
`chromadb` + `sentence-transformers` pulled **torch** and took 5+ minutes.
They are **optional** now (`requirements-vector.txt`). Core app uses `requirements.txt` only.

## Why memories disappear
Not because of "same repo". Render's default disk is **ephemeral**:
every deploy/restart can wipe SQLite unless you use a **Persistent Disk**.

### Required env
```
SECRET_KEY=<long-random-string-never-change>
MILKYWAY_DB=/var/data/milkyway.db
```

Mount a Persistent Disk at `/var/data`.

Optional vector (after disk is set):
```
MILKYWAY_CHROMA_DIR=/var/data/chroma
MILKYWAY_MODEL_DIR=/var/data/models
```
Then: `pip install -r requirements-vector.txt` in a one-off shell or add to build.

## Add / delete memory
These paths are **SQLite only** (no LLM, no embedding load) so they should be fast.
