# Deploy

Start: `uvicorn asgi:app --host 0.0.0.0 --port $PORT`
Build: `pip install -r requirements.txt`

Login:
- Email: admin@milkyway.com
- Password: milkyway

Env:
```
MILKYWAY_ADMIN_EMAIL=admin@milkyway.com
MILKYWAY_ADMIN_PASSWORD=milkyway
MILKYWAY_RESET_ADMIN_PASSWORD=1
SECRET_KEY=milkyway-stable-secret-key-change-in-production-please
```

Do not set MILKYWAY_DB=/var/data/... unless a Persistent Disk is mounted there.
