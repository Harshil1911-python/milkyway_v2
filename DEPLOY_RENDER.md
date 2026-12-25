# Deploy Milkyway on Render (no Internal Server Error)

## Start command
```
uvicorn asgi:app --host 0.0.0.0 --port $PORT
```

## Build command
```
pip install -r requirements.txt
```

## Required env
```
SECRET_KEY=milkyway-stable-secret-key-change-in-production-please
MILKYWAY_ADMIN_EMAIL=admin@milkyway.local
MILKYWAY_ADMIN_PASSWORD=admin123
```

**Do NOT set MILKYWAY_DB=/var/data/... unless you attached a Persistent Disk at /var/data.**

The app auto-selects a writable SQLite path.

## Login
- Email: admin@milkyway.local
- Password: admin123

## Optional permanent storage
1. Add Persistent Disk mounted at `/var/data`
2. Then set: `MILKYWAY_DB=/var/data/milkyway.db`
