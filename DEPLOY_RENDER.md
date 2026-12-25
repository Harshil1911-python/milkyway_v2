# Render deploy — prevent crash + keep memories

## Permission denied: `/var/data`

If logs show `PermissionError: ... '/var/data'`, either:

1. **No disk is mounted** at `/var/data`, or  
2. `MILKYWAY_DB` points to a path the app cannot write.

### Correct setup

1. Render Dashboard → your service → **Disks** → add a disk, mount path e.g. `/var/data`
2. Env vars:
   ```
   SECRET_KEY=<long-random-string-never-change>
   MILKYWAY_DB=/var/data/milkyway.db
   ```
3. Redeploy

The app now **falls back** to a writable path if `/var/data` fails, so the service still starts.  
Memories only survive deploys when the DB is on a **writable persistent disk**.

### Without a disk

Data goes to `/tmp/...` or the project folder and **will reset** on restart. That is a hosting limit, not a GitHub repo issue.
