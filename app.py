from flask import Flask, render_template, request, redirect, url_for, g, flash, session, jsonify
import sqlite3
from datetime import datetime, timezone
import os
try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass
import secrets
from functools import wraps
from werkzeug.security import generate_password_hash, check_password_hash


def time_ago(value):
    """Return a human-friendly relative time string (e.g. '3 days ago')."""
    if not value:
        return '—'
    try:
        if isinstance(value, str):
            # SQLite timestamps are usually 'YYYY-MM-DD HH:MM:SS'
            try:
                dt = datetime.strptime(value[:19], '%Y-%m-%d %H:%M:%S')
            except ValueError:
                dt = datetime.fromisoformat(value.replace('Z', '+00:00'))
        else:
            dt = value
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        now = datetime.now(timezone.utc)
        diff = now - dt
        seconds = int(diff.total_seconds())
        if seconds < 0:
            return 'just now'
        if seconds < 60:
            return 'just now'
        if seconds < 3600:
            m = seconds // 60
            return f'{m} minute{"s" if m != 1 else ""} ago'
        if seconds < 86400:
            h = seconds // 3600
            return f'{h} hour{"s" if h != 1 else ""} ago'
        if seconds < 604800:
            d = seconds // 86400
            return f'{d} day{"s" if d != 1 else ""} ago'
        if seconds < 2592000:
            w = seconds // 604800
            return f'{w} week{"s" if w != 1 else ""} ago'
        if seconds < 31536000:
            mo = seconds // 2592000
            return f'{mo} month{"s" if mo != 1 else ""} ago'
        y = seconds // 31536000
        return f'{y} year{"s" if y != 1 else ""} ago'
    except Exception:
        return str(value) if value else '—'


def format_ddmmyyyy(value):
    """Format timestamps as dd/mm/yyyy (optional time if present)."""
    if not value:
        return '—'
    s = str(value).strip()
    # already dd/mm/yyyy
    if len(s) >= 10 and s[2] == '/' and s[5] == '/':
        return s[:16] if len(s) >= 16 else s[:10]
    # ISO-like: 2026-12-22 12:00:00 or 2026-12-22T12:00:00
    try:
        date_part = s[:10]
        if len(date_part) == 10 and date_part[4] == '-' and date_part[7] == '-':
            y, m, d = date_part.split('-')
            out = f'{d}/{m}/{y}'
            if len(s) >= 16 and s[10] in (' ', 'T'):
                out += ' ' + s[11:16]
            return out
    except Exception:
        pass
    return s

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'milkyway-secret-key-change-in-production')
app.config['DATABASE'] = __import__('core.db', fromlist=['get_db_path']).get_db_path()
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
# Keep login across restarts (cookie is client-side; SECRET_KEY must stay the same)
from datetime import timedelta
app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(days=90)
app.config['SESSION_REFRESH_EACH_REQUEST'] = True
# Local changes must show immediately (templates + static without hard-refresh)
_IS_PROD = bool(
    os.environ.get('RENDER')
    or os.environ.get('RENDER_EXTERNAL_URL')
    or os.environ.get('MILKYWAY_PROD') == '1'
)
app.config['TEMPLATES_AUTO_RELOAD'] = True
app.config['SEND_FILE_MAX_AGE_DEFAULT'] = 0 if not _IS_PROD else 3600
app.jinja_env.auto_reload = True
app.debug = (not _IS_PROD) or (os.environ.get('FLASK_DEBUG') == '1')
# Only enable Secure cookies on HTTPS (never force on local http://)
if os.environ.get('SESSION_COOKIE_SECURE') == '1' and (
    os.environ.get('RENDER') or os.environ.get('RENDER_EXTERNAL_URL') or
    (os.environ.get('PUBLIC_BASE_URL') or '').startswith('https')
):
    app.config['SESSION_COOKIE_SECURE'] = True
app.jinja_env.filters['time_ago'] = time_ago
app.jinja_env.filters['format_ddmmyyyy'] = format_ddmmyyyy


@app.errorhandler(500)
def handle_500(e):
    import traceback
    print('[milkyway] 500 ERROR:', e)
    traceback.print_exc()
    try:
        from flask import request as _req
        if _req.path.startswith('/api/'):
            return jsonify({'ok': False, 'error': 'internal_error', 'detail': str(e)[:200]}), 500
    except Exception:
        pass
    return (
        '<!doctype html><html><body style="font-family:sans-serif;padding:40px">'
        '<h1>Something went wrong</h1>'
        '<p>Please try again or sign in from the home page.</p>'
        '<p><a href="/login">Go to Sign in</a></p>'
        '<pre style="color:#666;font-size:12px;white-space:pre-wrap">%s</pre>'
        '</body></html>'
    ) % (str(e)[:500],), 500


@app.errorhandler(Exception)
def handle_exception(e):
    # Let HTTP exceptions through
    from werkzeug.exceptions import HTTPException
    if isinstance(e, HTTPException):
        return e
    import traceback
    print('[milkyway] UNHANDLED:', e)
    traceback.print_exc()
    return handle_500(e)


# Ensure schema (including users) exists for dashboard + auth
try:
    from core.db import init_app_tables
    init_app_tables()
except Exception as _e:
    print('[milkyway] schema init warning:', _e)

def get_db():
    db = getattr(g, '_database', None)
    if db is None:
        db = g._database = sqlite3.connect(app.config['DATABASE'])
        db.row_factory = sqlite3.Row
        _ensure_user_columns_conn(db)
    return db


def _ensure_user_columns_conn(db):
    """Make sure user_id / namespace_id columns exist (for existing DBs)."""
    try:
        mem_cols = {r[1] for r in db.execute('PRAGMA table_info(memories)').fetchall()}
        changed = False
        if 'user_id' not in mem_cols:
            db.execute('ALTER TABLE memories ADD COLUMN user_id INTEGER')
            changed = True
        if 'namespace' not in mem_cols:
            db.execute('ALTER TABLE memories ADD COLUMN namespace TEXT')
            changed = True
        if 'memory_id' not in mem_cols:
            db.execute('ALTER TABLE memories ADD COLUMN memory_id TEXT')
            changed = True
        if 'hub_pushed' not in mem_cols:
            db.execute('ALTER TABLE memories ADD COLUMN hub_pushed INTEGER DEFAULT 0')
            changed = True
        if 'indexed' not in mem_cols:
            db.execute('ALTER TABLE memories ADD COLUMN indexed INTEGER DEFAULT 0')
            changed = True
        ns_cols = {r[1] for r in db.execute('PRAGMA table_info(namespaces)').fetchall()}
        if 'user_id' not in ns_cols:
            db.execute('ALTER TABLE namespaces ADD COLUMN user_id INTEGER')
            changed = True
        if 'namespace_id' not in ns_cols:
            db.execute('ALTER TABLE namespaces ADD COLUMN namespace_id TEXT')
            changed = True
        if 'kind' not in ns_cols:
            db.execute("ALTER TABLE namespaces ADD COLUMN kind TEXT DEFAULT 'general'")
            changed = True
        if 'description' not in ns_cols:
            db.execute('ALTER TABLE namespaces ADD COLUMN description TEXT')
            changed = True
        # users table columns
        try:
            user_cols = {r[1] for r in db.execute('PRAGMA table_info(users)').fetchall()}
            if user_cols:
                if 'full_name' not in user_cols:
                    db.execute('ALTER TABLE users ADD COLUMN full_name TEXT')
                    changed = True
                if 'role' not in user_cols:
                    db.execute("ALTER TABLE users ADD COLUMN role TEXT DEFAULT 'user'")
                    changed = True
                if 'is_active' not in user_cols:
                    db.execute('ALTER TABLE users ADD COLUMN is_active INTEGER DEFAULT 1')
                    changed = True
        except Exception:
            pass
        # activities dual columns
        try:
            act_cols = {r[1] for r in db.execute('PRAGMA table_info(activities)').fetchall()}
            if act_cols and 'type' not in act_cols:
                db.execute('ALTER TABLE activities ADD COLUMN type TEXT')
                changed = True
            if act_cols and 'action' not in act_cols:
                db.execute('ALTER TABLE activities ADD COLUMN action TEXT')
                changed = True
        except Exception:
            pass
        if changed:
            db.commit()
    except Exception as e:
        print('[milkyway] ensure columns warning:', e)


def ensure_user_columns(db=None):
    db = db or get_db()
    _ensure_user_columns_conn(db)

@app.teardown_appcontext
def close_connection(exception):
    db = getattr(g, '_database', None)
    if db is not None:
        db.close()


def _running_prod() -> bool:
    return bool(
        os.environ.get('RENDER')
        or os.environ.get('RENDER_EXTERNAL_URL')
        or os.environ.get('MILKYWAY_PROD') == '1'
    )


@app.after_request
def add_cache_headers(response):
    """Local/dev: never cache (no ETag/304). Prod: short-cache CSS/JS, long-cache images."""
    path = request.path or ''
    ct = (response.content_type or '')
    is_prod = _running_prod()

    def _no_store(resp):
        resp.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0, private'
        resp.headers['Pragma'] = 'no-cache'
        resp.headers['Expires'] = '0'
        # Prevent conditional 304 responses that hide local edits
        try:
            resp.set_etag(None)  # type: ignore
        except Exception:
            pass
        resp.headers.pop('ETag', None)
        resp.headers.pop('Last-Modified', None)
        return resp

    if not is_prod:
        return _no_store(response)

    if path.startswith('/static/'):
        if path.endswith(('.png', '.jpg', '.jpeg', '.gif', '.webp', '.svg', '.ico', '.woff2', '.woff')):
            response.headers['Cache-Control'] = 'public, max-age=604800, immutable'
        else:
            response.headers['Cache-Control'] = 'public, max-age=60, must-revalidate'
        return response
    if 'text/html' in ct or path.startswith('/namespaces') or path.startswith('/memories'):
        return _no_store(response)
    return response


@app.context_processor
def inject_asset_version():
    """Cache-bust static CSS/JS; expose is_prod so local disables SPA soft-nav."""
    import time
    from pathlib import Path as _P

    is_prod = _running_prod()

    def asset_v(filename):
        try:
            fp = _P(app.root_path) / 'static' / filename
            mt = int(fp.stat().st_mtime) if fp.is_file() else 0
            # Local: include wall-clock seconds so every refresh gets new CSS/JS
            if not is_prod:
                return '%s-%s' % (mt, int(time.time()))
            return '%s-%s' % (mt, int(getattr(app, '_started_at', time.time())))
        except Exception:
            pass
        return str(int(time.time()))

    return {
        'asset_v': asset_v,
        'is_prod': is_prod,
        'spa_enabled': is_prod,  # full page loads locally = always fresh templates
        'app_build': getattr(app, '_started_at', int(time.time())),
    }


# stamp process start for asset cache-bust
import time as _time_mod
app._started_at = int(_time_mod.time())

def log_activity(action, details):
    """Write an activity row. Never raises (prevents 500 on signup/login/add)."""
    try:
        db = get_db()
        cols = {r[1] for r in db.execute('PRAGMA table_info(activities)').fetchall()}
        if 'type' in cols:
            db.execute('INSERT INTO activities (type, details) VALUES (?, ?)', (str(action)[:200], str(details)[:2000]))
        elif 'action' in cols:
            db.execute('INSERT INTO activities (action, details) VALUES (?, ?)', (str(action)[:200], str(details)[:2000]))
        else:
            return
        db.commit()
    except Exception as e:
        print('[milkyway] log_activity skip:', e)



def get_current_user():
    """Return current logged-in user dict or None.
    If session has a user_id that no longer exists in the DB (stale after restart/new DB),
    clear the session so the UI does not show a half-logged-in state with missing Sign out / empty memories.
    """
    uid = session.get('user_id')
    if not uid:
        return None
    try:
        db = get_db()
        try:
            row = db.execute(
                'SELECT id, email, full_name, role, is_active FROM users WHERE id = ? AND (is_active = 1 OR is_active IS NULL)',
                (uid,),
            ).fetchone()
        except Exception:
            row = db.execute(
                'SELECT id, email, full_name, role FROM users WHERE id = ?',
                (uid,),
            ).fetchone()
        if row:
            return dict(row)
        # Stale session cookie pointing at a deleted/recreated user
        session.clear()
        return None
    except Exception:
        return None


def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        user = get_current_user()
        if not user:
            if request.path.startswith('/api/'):
                return jsonify({'ok': False, 'error': 'authentication required'}), 401
            flash('Please sign in to continue.', 'error')
            return redirect(url_for('login', next=request.path))
        return f(*args, **kwargs)
    return decorated


@app.context_processor
def inject_user():
    return {'current_user': get_current_user()}


@app.before_request
def require_login_for_app():
    """Protect dashboard pages; leave auth, static, OAuth, MCP, privacy public.
    Also invalidate stale sessions (user_id in cookie but no matching DB user).
    """
    public_prefixes = (
        '/login', '/signup', '/logout', '/static', '/admin',
        '/oauth', '/.well-known', '/mcp', '/privacy', '/api/',
    )
    path = request.path or '/'
    if any(path.startswith(p) for p in public_prefixes):
        return None
    # Validate session against DB (clears stale cookies that caused missing Sign out + empty memories)
    if session.get('user_id'):
        if get_current_user():
            return None
        # get_current_user already cleared the session
        if not path.startswith('/api'):
            flash('Your session expired. Please sign in again.', 'error')
            return redirect(url_for('login', next=path))
        return None
    if request.endpoint and request.endpoint not in ('login', 'signup', 'static'):
        if not path.startswith('/api'):
            return redirect(url_for('login', next=path))
    return None

def init_db():
    # Ensure users + oauth tables exist (core.db is source of truth for auth schema)
    from core.db import init_app_tables
    init_app_tables()
    with app.app_context():
        db = get_db()
        db.executescript('''
            CREATE TABLE IF NOT EXISTS memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                memory_id TEXT UNIQUE,
                title TEXT NOT NULL,
                content TEXT,
                source_ai TEXT,
                project TEXT,
                namespace TEXT,
                user_id INTEGER,
                hub_pushed INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS projects (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                description TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS activities (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                action TEXT NOT NULL,
                details TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS connected_ais (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                status TEXT DEFAULT 'offline',
                last_sync TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS documents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                content TEXT,
                file_type TEXT DEFAULT 'text',
                project TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS knowledge (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                content TEXT,
                tags TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS mcp_connections (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                endpoint TEXT,
                status TEXT DEFAULT 'disconnected',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT UNIQUE NOT NULL,
                full_name TEXT,
                password TEXT NOT NULL,
                role TEXT DEFAULT 'admin',
                is_active INTEGER DEFAULT 1,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS namespaces (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                namespace_id TEXT UNIQUE,
                name TEXT NOT NULL,
                kind TEXT DEFAULT 'general',
                description TEXT,
                user_id INTEGER,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS profile (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                name TEXT DEFAULT 'Explorer',
                role TEXT DEFAULT 'Administrator',
                photo TEXT DEFAULT '',
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS automations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                trigger_type TEXT,
                action TEXT,
                status TEXT DEFAULT 'active',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        ''')

        if db.execute('SELECT COUNT(*) FROM memories').fetchone()[0] == 0:
            db.executemany('INSERT INTO memories (title, content, source_ai, project) VALUES (?,?,?,?)', [
                ('Project Architecture Decision', 'Decided to use SQLite + MCP for local context sharing between different AIs', 'Claude', 'Milkyway Core'),
                ('User Preference', 'Prefers dark mode and concise responses. Always explain technical decisions.', 'Grok', 'Personal'),
                ('API Design Notes', 'MCP tools should support: save_context, recall_context, list_projects, search_memories', 'GPT-4', 'Milkyway Core'),
                ('Meeting Summary', 'Discussed adding vector search for semantic recall of past contexts', 'Claude', 'Milkyway Core'),
            ])
            db.executemany('INSERT INTO projects (name, description) VALUES (?,?)', [
                ('Milkyway Core', 'Main context sharing system via MCP protocol'),
                ('Personal Assistant', 'Long-term memory for daily tasks and preferences'),
                ('Research Notes', 'Academic paper summaries and research insights'),
            ])
            db.executemany('INSERT INTO activities (action, details) VALUES (?,?)', [
                ('System', 'Added new memory from Claude'),
                ('System', 'Synced context to Grok'),
                ('System', 'Created project: Milkyway Core'),
                ('System', 'Updated memory: API Design Notes'),
                ('System', 'Connected new AI: GPT-4'),
            ])
            db.executemany('INSERT INTO connected_ais (name, status, last_sync) VALUES (?,?,?)', [
                ('Claude', 'online', datetime.now().strftime('%Y-%m-%d %H:%M:%S')),
                ('Grok', 'online', datetime.now().strftime('%Y-%m-%d %H:%M:%S')),
                ('GPT-4', 'offline', None),
                ('Gemini', 'offline', None),
            ])
            db.executemany('INSERT INTO documents (title, content, file_type, project) VALUES (?,?,?,?)', [
                ('MCP Protocol Spec', 'Model Context Protocol allows standardized context sharing...', 'markdown', 'Milkyway Core'),
                ('Architecture Diagram Notes', 'Local MCP server sits between AIs and SQLite store...', 'text', 'Milkyway Core'),
            ])
            db.executemany('INSERT INTO knowledge (title, content, tags) VALUES (?,?,?)', [
                ('What is MCP?', 'Model Context Protocol is a standard for connecting AI models to external tools and data sources.', 'mcp,protocol,ai'),
                ('Vector Embeddings', 'Embeddings convert text into numerical vectors so similar meanings can be found by distance.', 'vectors,embeddings,search'),
            ])
            db.executemany('INSERT INTO mcp_connections (name, endpoint, status) VALUES (?,?,?)', [
                ('Local MCP Server', 'stdio://localhost', 'connected'),
                ('Claude Desktop Bridge', 'sse://localhost:8080', 'disconnected'),
            ])
            db.execute("INSERT OR IGNORE INTO profile (id, name, role) VALUES (1, 'Explorer', 'Administrator')")
            db.executemany('INSERT INTO automations (name, trigger_type, action, status) VALUES (?,?,?,?)', [
                ('Auto-save Claude chats', 'new_conversation', 'save_to_memories', 'active'),
                ('Sync to Grok weekly', 'schedule', 'push_context', 'paused'),
            ])
            db.commit()


def get_profile():
    """Always return a profile dict. Creates table/row if missing."""
    try:
        db = get_db()
        try:
            db.execute(
                """CREATE TABLE IF NOT EXISTS profile (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    name TEXT DEFAULT 'Explorer',
                    role TEXT DEFAULT 'Administrator',
                    photo TEXT DEFAULT '',
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )"""
            )
            db.commit()
        except Exception:
            pass
        row = db.execute('SELECT * FROM profile WHERE id = 1').fetchone()
        if not row:
            try:
                db.execute(
                    "INSERT INTO profile (id, name, role, photo) VALUES (1, 'Explorer', 'Administrator', '')"
                )
                db.commit()
                row = db.execute('SELECT * FROM profile WHERE id = 1').fetchone()
            except Exception:
                return {'name': 'Explorer', 'role': 'Administrator', 'photo': ''}
        if row:
            try:
                return dict(row)
            except Exception:
                return {'name': row['name'] if 'name' in row.keys() else 'Explorer',
                        'role': row['role'] if 'role' in row.keys() else 'Administrator',
                        'photo': row['photo'] if 'photo' in row.keys() else ''}
        return {'name': 'Explorer', 'role': 'Administrator', 'photo': ''}
    except Exception as e:
        print('[milkyway] get_profile fallback:', e)
        return {'name': 'Explorer', 'role': 'Administrator', 'photo': ''}




# ---------- LOGIN SLIDES ADMIN ----------
import time as _time
from pathlib import Path as _Path
from werkzeug.utils import secure_filename

SLIDES_DIR = _Path(app.root_path) / 'static' / 'slides'
SLIDES_DIR.mkdir(parents=True, exist_ok=True)
ADMIN_SLIDES_PASSWORD = os.environ.get('MILKYWAY_SLIDES_ADMIN_PASSWORD', 'admin123')
ALLOWED_SLIDE_EXT = {'.jpg', '.jpeg', '.png', '.webp', '.gif'}


def _slide_path(slot: int) -> _Path:
    return SLIDES_DIR / f'image{int(slot)}.jpg'


def _slide_versions() -> dict:
    out = {}
    for i in range(1, 5):
        p = _slide_path(i)
        out[i] = int(p.stat().st_mtime) if p.is_file() else 0
    return out


@app.context_processor
def inject_slide_versions():
    try:
        return {'slide_versions': _slide_versions()}
    except Exception:
        return {'slide_versions': {1: 0, 2: 0, 3: 0, 4: 0}}


@app.route('/admin', methods=['GET', 'POST'])
def admin_slides():
    """Password-gated UI to upload/delete login carousel slides 1–4."""
    message = None
    error = None
    admin_ok = bool(session.get('slides_admin_ok'))

    if request.method == 'POST':
        action = (request.form.get('action') or '').strip()
        if action == 'login':
            if (request.form.get('password') or '') == ADMIN_SLIDES_PASSWORD:
                session['slides_admin_ok'] = True
                admin_ok = True
            else:
                error = 'Wrong password.'
                admin_ok = False
        elif action == 'logout':
            session.pop('slides_admin_ok', None)
            admin_ok = False
        elif action == 'save_rules':
            if not admin_ok:
                error = 'Admin login required.'
            else:
                from core.llm_memory import set_setting
                db = get_db()
                if request.form.get('reset_rules') == '1':
                    set_setting(db, 'semantic_chunking_rules', '')
                    message = 'Semantic chunking rules reset to documentation defaults.'
                else:
                    rules = (request.form.get('semantic_chunking_rules') or '').strip()
                    set_setting(db, 'semantic_chunking_rules', rules)
                    message = 'Semantic chunking rules saved.'
                try:
                    log_activity('Admin', 'Updated semantic chunking rules')
                except Exception:
                    pass
        elif action == 'create_user':
            if not admin_ok:
                error = 'Admin login required.'
            else:
                email = (request.form.get('user_email') or '').strip().lower()
                full_name = (request.form.get('user_full_name') or '').strip() or (email.split('@')[0] if email else 'User')
                password = request.form.get('user_password') or ''
                role = (request.form.get('user_role') or 'user').strip().lower()
                if role not in ('user', 'admin'):
                    role = 'user'
                if not email or '@' not in email:
                    error = 'Valid email is required.'
                elif len(password) < 6:
                    error = 'Password must be at least 6 characters.'
                else:
                    try:
                        db = get_db()
                        exists = db.execute(
                            'SELECT id FROM users WHERE lower(email)=lower(?)', (email,)
                        ).fetchone()
                        if exists:
                            error = 'A user with that email already exists.'
                        else:
                            db.execute(
                                'INSERT INTO users (email, full_name, password, role, is_active) VALUES (?,?,?,?,1)',
                                (email, full_name, generate_password_hash(password), role),
                            )
                            db.commit()
                            message = f'User created: {email}'
                            try:
                                log_activity('Admin', f'Created user {email}')
                            except Exception:
                                pass
                    except Exception as e:
                        error = f'Could not create user: {e}'
        elif action == 'delete_user':
            if not admin_ok:
                error = 'Admin login required.'
            else:
                try:
                    uid = int(request.form.get('user_id') or 0)
                except ValueError:
                    uid = 0
                if not uid:
                    error = 'Invalid user.'
                else:
                    db = get_db()
                    u = db.execute('SELECT email, role FROM users WHERE id=?', (uid,)).fetchone()
                    if not u:
                        error = 'User not found.'
                    elif (u['email'] or '').lower() == 'admin@milkyway.com':
                        error = 'Cannot delete the primary admin account.'
                    else:
                        db.execute('DELETE FROM users WHERE id=?', (uid,))
                        db.commit()
                        message = f'Deleted user: {u["email"]}'
        elif action == 'set_user_active':
            if not admin_ok:
                error = 'Admin login required.'
            else:
                try:
                    uid = int(request.form.get('user_id') or 0)
                    active = 1 if request.form.get('is_active') == '1' else 0
                except ValueError:
                    uid, active = 0, 1
                if uid:
                    db = get_db()
                    db.execute('UPDATE users SET is_active=? WHERE id=?', (active, uid))
                    db.commit()
                    message = 'User status updated.'
        elif not admin_ok:
            error = 'Admin login required.'
        elif action == 'upload':
            try:
                slot = int(request.form.get('slot') or 0)
            except ValueError:
                slot = 0
            if slot not in (1, 2, 3, 4):
                error = 'Invalid slide number.'
            else:
                f = request.files.get('file')
                if not f or not f.filename:
                    error = 'Choose an image file.'
                else:
                    name = secure_filename(f.filename)
                    ext = _Path(name).suffix.lower()
                    if ext not in ALLOWED_SLIDE_EXT:
                        error = 'Use jpg, png, webp, or gif.'
                    else:
                        dest = _slide_path(slot)
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        data = f.read()
                        dest.write_bytes(data)
                        message = f'Slide {slot} uploaded.'
        elif action == 'delete':
            try:
                slot = int(request.form.get('slot') or 0)
            except ValueError:
                slot = 0
            if slot not in (1, 2, 3, 4):
                error = 'Invalid slide number.'
            else:
                p = _slide_path(slot)
                if p.is_file():
                    p.unlink()
                    message = f'Slide {slot} deleted.'
                else:
                    error = f'Slide {slot} is already empty.'

    slides = {i: (_slide_path(i).is_file()) for i in range(1, 5)}
    # version map for cache-bust in template
    versions = _slide_versions()
    slides_display = {i: versions[i] for i in range(1, 5) if versions[i]}
    semantic_rules = ''
    semantic_rules_custom = False
    if admin_ok:
        try:
            from core.llm_memory import get_semantic_rules, get_setting
            db = get_db()
            override = (get_setting(db, 'semantic_chunking_rules') or '').strip()
            semantic_rules_custom = bool(override)
            semantic_rules = get_semantic_rules(db)
        except Exception as e:
            print('[milkyway] admin rules load:', e)
            semantic_rules = ''
    admin_users = []
    if admin_ok:
        try:
            db = get_db()
            admin_users = [
                dict(r) for r in db.execute(
                    'SELECT id, email, full_name, role, is_active, created_at FROM users ORDER BY id'
                ).fetchall()
            ]
        except Exception as e:
            print('[milkyway] admin users list:', e)
    return render_template(
        'admin_slides.html',
        admin_ok=admin_ok,
        slides=slides_display,
        message=message,
        error=error,
        semantic_rules=semantic_rules,
        semantic_rules_custom=semantic_rules_custom,
        admin_users=admin_users,
    )


# ---------- AUTH ----------
LOGIN_MAX_FAILS = 3
LOGIN_LOCK_SECONDS = 5 * 60


def _login_lock_state():
    import time
    until = session.get('login_lock_until')
    if not until:
        return False, 0, None
    now = time.time()
    if now >= float(until):
        session.pop('login_lock_until', None)
        session.pop('login_fails', None)
        return False, 0, None
    remaining = int(float(until) - now)
    return True, remaining, int(float(until) * 1000)


def _register_login_failure():
    import time
    fails = int(session.get('login_fails') or 0) + 1
    session['login_fails'] = fails
    if fails >= LOGIN_MAX_FAILS:
        session['login_lock_until'] = time.time() + LOGIN_LOCK_SECONDS
        session['login_fails'] = 0
        return True
    return False


def _clear_login_failures():
    session.pop('login_fails', None)
    session.pop('login_lock_until', None)


@app.route('/login', methods=['GET', 'POST'])
def login():
    from core.db import init_app_tables
    init_app_tables()
    if session.get('user_id'):
        return redirect(url_for('dashboard'))

    locked, remaining, lock_until_ms = _login_lock_state()
    login_failed = False
    login_ok = False
    signed_out = bool(session.pop('just_signed_out', None))

    if request.method == 'POST' and not locked:
        email = (request.form.get('email') or request.form.get('manifestId') or '').strip()
        password = request.form.get('password') or request.form.get('manifestCode') or ''
        from core.oauth_store import authenticate_user
        user = authenticate_user(email, password)
        if user:
            _clear_login_failures()
            session.clear()
            session['user_id'] = user['id']
            session['user_email'] = user['email']
            session.permanent = True
            log_activity('Auth', f'Login: {user["email"]}')
            next_url = request.args.get('next') or url_for('dashboard')
            if not next_url.startswith('/'):
                next_url = url_for('dashboard')
            return redirect(next_url)
        if _register_login_failure():
            locked, remaining, lock_until_ms = _login_lock_state()
        login_failed = True

    return render_template(
        'login.html',
        mode='login',
        locked=locked,
        lock_remaining_min=max(1, (remaining + 59) // 60) if locked else 0,
        lock_until_ms=lock_until_ms,
        login_failed=login_failed,
        login_ok=login_ok,
        signed_out=signed_out,
    )


@app.route('/signup', methods=['GET', 'POST'])
def signup():
    from core.db import init_app_tables
    init_app_tables()
    if session.get('user_id'):
        return redirect(url_for('dashboard'))
    if request.method == 'POST':
        email = (request.form.get('email') or '').strip().lower()
        full_name = (request.form.get('full_name') or '').strip() or email.split('@')[0]
        password = request.form.get('password') or ''
        password_confirm = request.form.get('password_confirm') or ''
        if not email or '@' not in email:
            flash('Valid email is required.', 'error')
        elif len(password) < 8:
            flash('Password must be at least 8 characters.', 'error')
        elif password != password_confirm:
            flash('Passwords do not match.', 'error')
        else:
            try:
                db = get_db()
                existing = db.execute(
                    'SELECT id FROM users WHERE lower(email) = lower(?)', (email,)
                ).fetchone()
                if existing:
                    flash('An account with this email already exists. Please sign in.', 'error')
                else:
                    db.execute(
                        'INSERT INTO users (email, full_name, password, role) VALUES (?,?,?,?)',
                        (email, full_name, generate_password_hash(password), 'user'),
                    )
                    db.commit()
                    row = db.execute(
                        'SELECT id, email, full_name, role FROM users WHERE lower(email)=lower(?)',
                        (email,),
                    ).fetchone()
                    session.clear()
                    session['user_id'] = row['id']
                    session['user_email'] = row['email']
                    session.permanent = True
                    try:
                        log_activity('Auth', f'Signup: {email}')
                    except Exception:
                        pass
                    flash('Account created! Welcome to Milkyway.', 'success')
                    return redirect(url_for('dashboard'))
            except Exception as e:
                print('[milkyway] signup error:', e)
                flash(f'Could not create account: {e}', 'error')
    return render_template('login_signup.html', mode='signup')


@app.route('/logout')
def logout():
    session.clear()
    session['just_signed_out'] = True
    return redirect(url_for('login'))


# ---------- DASHBOARD ----------
@app.context_processor
def inject_profile():
    try:
        return {'profile': get_profile()}
    except Exception:
        return {'profile': {'name': 'Explorer', 'role': 'Administrator', 'photo': ''}}



def restore_memories_from_backup_if_empty():
    """If SQLite has zero memories but a backup JSON exists, re-import.
    Uses core.db.connect() so it works outside Flask request context (threads).
    """
    try:
        import json
        from pathlib import Path as _P
        from core.db import connect, get_db_path
        conn = connect()
        try:
            n = conn.execute('SELECT COUNT(*) FROM memories').fetchone()[0]
            if n and n > 0:
                return 0
            path = _P(get_db_path()).with_name('memories_backup.json')
            if not path.exists():
                return 0
            rows = json.loads(path.read_text(encoding='utf-8'))
            if not isinstance(rows, list) or not rows:
                return 0
            restored = 0
            for r in rows:
                try:
                    conn.execute(
                        "INSERT OR IGNORE INTO memories "
                        "(memory_id, title, content, source_ai, project, namespace, user_id) "
                        "VALUES (?,?,?,?,?,?,?)",
                        (
                            r.get('memory_id') or ('milk_r' + str(restored)),
                            (r.get('title') or 'Untitled')[:20],
                            r.get('content') or '',
                            r.get('source_ai') or 'Manual',
                            r.get('project') or 'General',
                            r.get('namespace') or 'General',
                            r.get('user_id'),
                        ),
                    )
                    restored += 1
                except Exception:
                    pass
            conn.commit()
            if restored:
                print('[milkyway] restored', restored, 'memories from backup')
            return restored
        finally:
            conn.close()
    except Exception as e:
        print('[milkyway] restore backup skip:', e)
        return 0


def backup_memories_snapshot():
    """Write a JSON snapshot. Safe in background threads (no Flask app context needed)."""
    try:
        import json
        from pathlib import Path as _P
        from core.db import connect, get_db_path
        conn = connect()
        try:
            rows = [dict(r) for r in conn.execute(
                'SELECT id, memory_id, title, content, source_ai, project, namespace, user_id, created_at, updated_at FROM memories'
            ).fetchall()]
        finally:
            conn.close()
        path = _P(get_db_path()).with_name('memories_backup.json')
        path.write_text(json.dumps(rows, ensure_ascii=False, default=str), encoding='utf-8')
    except Exception as e:
        print('[milkyway] backup snapshot skip:', e)


def sync_memories_for_user(uid):
    """Stamp only unowned rows. Never reassign memories that already have a user_id
    (that was wiping lists after refresh when another session claimed everything)."""
    if uid is None:
        return
    db = get_db()
    ensure_user_columns(db)
    try:
        db.execute(
            'UPDATE memories SET user_id = ? WHERE user_id IS NULL OR user_id = 0',
            (uid,),
        )
        db.commit()
    except Exception as e:
        print('[milkyway] sync_memories_for_user:', e)


def count_user_memories(uid):
    db = get_db()
    try:
        if uid is not None:
            sync_memories_for_user(uid)
        return db.execute('SELECT COUNT(*) FROM memories').fetchone()[0]
    except Exception:
        return 0


def list_user_memories(uid, limit=None, order='created_at DESC'):
    """Return all Hub memories for the signed-in user.
    Milkyway is a shared long-term memory hub: do not hide rows after ownership quirks.
    """
    try:
        restore_memories_from_backup_if_empty()
    except Exception:
        pass
    db = get_db()
    ensure_user_columns(db)
    if uid is not None:
        sync_memories_for_user(uid)
    # Always list the full table for authenticated sessions so refresh cannot "lose" rows
    sql = 'SELECT * FROM memories ORDER BY ' + order
    params = ()
    if limit:
        sql += ' LIMIT ?'
        params = (limit,)
    try:
        return db.execute(sql, params).fetchall()
    except Exception as e:
        print('[milkyway] list_user_memories:', e)
        return []


@app.route('/')
@login_required
def dashboard():
    db = get_db()
    profile = get_profile()
    try:
        total_namespaces = db.execute('SELECT COUNT(*) FROM namespaces').fetchone()[0]
    except Exception:
        total_namespaces = 0
    
    total_apis_fetched = 0
    total_mcps_fetched = 0
    try:
        total_apis_fetched = db.execute(
            "SELECT COUNT(*) FROM activities WHERE lower(type) LIKE '%api%' OR lower(details) LIKE '%api%' OR lower(type) LIKE '%fetch%'"
        ).fetchone()[0]
    except Exception:
        try:
            total_apis_fetched = db.execute("SELECT COUNT(*) FROM activities").fetchone()[0]
        except Exception:
            total_apis_fetched = 0
    try:
        total_mcps_fetched = db.execute(
            "SELECT COUNT(*) FROM activities WHERE lower(type) LIKE '%mcp%' OR lower(details) LIKE '%mcp%'"
        ).fetchone()[0]
    except Exception:
        try:
            # fallback: mcp connections table if any
            total_mcps_fetched = db.execute("SELECT COUNT(*) FROM mcp_connections").fetchone()[0]
        except Exception:
            try:
                total_mcps_fetched = db.execute("SELECT COUNT(*) FROM connections").fetchone()[0]
            except Exception:
                total_mcps_fetched = 0

    user = get_current_user()
    uid = user['id'] if user else None
    if uid is not None:
        sync_memories_for_user(uid)
        try:
            total_namespaces = db.execute(
                'SELECT COUNT(*) FROM namespaces WHERE user_id = ? OR user_id IS NULL', (uid,)
            ).fetchone()[0]
        except Exception:
            pass
    recent_memories = list_user_memories(uid, limit=5)
    total_memories = count_user_memories(uid)
    return render_template(
        'dashboard.html',
        profile=profile,
        total_memories=total_memories,
        total_namespaces=total_namespaces,
        total_apis_fetched=total_apis_fetched,
        total_mcps_fetched=total_mcps_fetched,
        recent_memories=recent_memories,
        recent_activities=db.execute('SELECT * FROM activities ORDER BY created_at DESC LIMIT 6').fetchall(),
    )



# ---------- MEMORIES ----------
@app.route('/memories')
@login_required
def memories():
    db = get_db()
    ensure_user_columns(db)
    user = get_current_user()
    uid = user['id'] if user else None
    view = request.args.get('view', 'all')  # all | add | namespaces
    if view not in ('all', 'add', 'namespaces'):
        view = 'all'
    namespaces = []
    mems = []
    if uid is not None:
        try:
            try:
                namespaces = db.execute(
                    'SELECT * FROM namespaces ORDER BY name'
                ).fetchall()
            except Exception:
                namespaces = db.execute(
                    'SELECT * FROM namespaces WHERE user_id = ? ORDER BY name', (uid,)
                ).fetchall()
        except Exception as e:
            print('[milkyway] memories namespaces error:', e)
            namespaces = []
        try:
            ensure_user_columns(db)
            sync_memories_for_user(uid)
            mems = list_user_memories(uid)
        except Exception as e:
            print('[milkyway] memories list error:', e)
            try:
                mems = db.execute(
                    'SELECT * FROM memories ORDER BY created_at DESC'
                ).fetchall()
            except Exception:
                mems = []
    edit_id = request.args.get('edit')
    edit_mem = None
    if edit_id:
        try:
            edit_mem = db.execute('SELECT * FROM memories WHERE id = ?', (edit_id,)).fetchone()
        except Exception:
            edit_mem = None
        if edit_mem:
            view = 'add'
    default_memory_id = 'milk_' + secrets.token_hex(4)
    # Normalize rows to dicts so missing columns never crash Jinja
    safe_mems = []
    for m in mems:
        try:
            d = dict(m)
        except Exception:
            d = m if isinstance(m, dict) else {}
        d.setdefault('indexed', 0)
        d.setdefault('title', 'Untitled')
        d.setdefault('memory_id', '')
        d.setdefault('namespace', d.get('project') or 'General')
        safe_mems.append(d)
    return render_template(
        'memories.html',
        memories=safe_mems,
        projects=db.execute('SELECT name FROM projects ORDER BY name').fetchall(),
        namespaces=namespaces,
        view=view,
        edit_mem=dict(edit_mem) if edit_mem else None,
        default_memory_id=default_memory_id,
    )


@app.route('/memories/add', methods=['POST'])
@login_required
def add_memory():
    ensure_user_columns()
    title = (request.form.get('title') or request.form.get('name') or '').strip()
    content = (request.form.get('content') or '').strip()
    memory_id = (request.form.get('memory_id') or '').strip()
    if not memory_id:
        memory_id = 'milk_' + secrets.token_hex(4)
    if not title:
        flash('Memory name is required', 'error')
        return redirect(url_for('memories', view='add'))
    if len(title) > 20:
        flash('Memory name must be 20 characters or fewer.', 'error')
        return redirect(url_for('memories', view='add'))
    if title.lower() == memory_id.lower():
        flash('Memory name and memory ID cannot be the same.', 'error')
        return redirect(url_for('memories', view='add'))
    db = get_db()
    # uniqueness of memory_id
    existing = db.execute(
        'SELECT id FROM memories WHERE lower(memory_id) = lower(?)', (memory_id,)
    ).fetchone()
    if existing:
        flash('This memory ID is already in use. Choose another.', 'error')
        return redirect(url_for('memories', view='add'))
    namespace = request.form.get('namespace') or request.form.get('project') or 'General'
    source_ai = request.form.get('source_ai') or 'Manual'
    project = request.form.get('project') or 'General'
    user = get_current_user()
    uid = user['id'] if user else None
    mem_row_id = None
    try:
        cur = db.execute(
            '''INSERT INTO memories (memory_id, title, content, source_ai, project, namespace, user_id)
               VALUES (?,?,?,?,?,?,?)''',
            (memory_id, title, content, source_ai, project, namespace, uid),
        )
        mem_row_id = cur.lastrowid
        db.commit()
    except Exception as e:
        print('[milkyway] memory insert with user_id failed:', e)
        try:
            cur = db.execute(
                'INSERT INTO memories (memory_id, title, content, source_ai, project, namespace) VALUES (?,?,?,?,?,?)',
                (memory_id, title, content, source_ai, project, namespace),
            )
            mem_row_id = cur.lastrowid
            db.commit()
        except Exception as e2:
            flash(f'Could not save memory: {e2}', 'error')
            return redirect(url_for('memories', view='add'))
    if mem_row_id and uid is not None:
        try:
            db.execute(
                'UPDATE memories SET user_id = ?, namespace = ? WHERE id = ?',
                (uid, namespace, mem_row_id),
            )
            db.commit()
        except Exception as e:
            print('[milkyway] memory user_id stamp failed:', e)
    try:
        log_activity('Memory', f'Added: {title} ({memory_id})')
    except Exception:
        pass
    # Fast path only: SQLite commit already done. No LLM / Chroma / heavy imports here.
    # Snapshot in a daemon thread so the HTTP response is instant.
    try:
        import threading
        threading.Thread(target=backup_memories_snapshot, daemon=True, name='mw-backup').start()
    except Exception:
        pass
    flash('Memory added!', 'success')
    return redirect(url_for('memories', view='all'))


@app.route('/memories/edit/<int:id>', methods=['POST'])
@login_required
def edit_memory(id):
    title = (request.form.get('title') or request.form.get('name') or '').strip()
    content = (request.form.get('content') or '').strip()
    memory_id = (request.form.get('memory_id') or '').strip()
    if not title:
        flash('Memory name is required', 'error')
        return redirect(url_for('memories', edit=id))
    if len(title) > 20:
        flash('Memory name must be 20 characters or fewer.', 'error')
        return redirect(url_for('memories', edit=id))
    if memory_id and title.lower() == memory_id.lower():
        flash('Memory name and memory ID cannot be the same.', 'error')
        return redirect(url_for('memories', edit=id))
    db = get_db()
    user = get_current_user()
    uid = user['id'] if user else None
    if uid is not None:
        mem = db.execute('SELECT * FROM memories WHERE id = ?', (id,)).fetchone()
    if not mem:
        flash('Memory not found', 'error')
        return redirect(url_for('memories'))
    if memory_id:
        clash = db.execute(
            'SELECT id FROM memories WHERE lower(memory_id) = lower(?) AND id != ?',
            (memory_id, id),
        ).fetchone()
        if clash:
            flash('This memory ID is already in use.', 'error')
            return redirect(url_for('memories', edit=id))
    else:
        memory_id = mem['memory_id'] if 'memory_id' in mem.keys() else None
    namespace = request.form.get('namespace') or request.form.get('project') or (mem['namespace'] if 'namespace' in mem.keys() else 'General')
    source_ai = request.form.get('source_ai') or (mem['source_ai'] or 'Manual')
    project = request.form.get('project') or (mem['project'] or 'General')
    try:
        db.execute(
            '''UPDATE memories SET memory_id=?, title=?, content=?, source_ai=?, project=?, namespace=?, updated_at=CURRENT_TIMESTAMP
               WHERE id=?''',
            (memory_id, title, content, source_ai, project, namespace, id),
        )
    except Exception:
        db.execute(
            'UPDATE memories SET title=?, content=?, source_ai=?, project=? WHERE id=?',
            (title, content, source_ai, project, id),
        )
    db.commit()
    log_activity('Memory', f'Updated: {title}')
    flash('Memory updated!', 'success')
    return redirect(url_for('memories', view='all'))


@app.route('/memories/<int:id>', methods=['GET', 'POST'])
@login_required
def memory_detail(id):
    db = get_db()
    user = get_current_user()
    uid = user['id'] if user else None
    if request.method == 'POST':
        # Inline edit from detail page
        title = (request.form.get('title') or request.form.get('name') or '').strip()
        content = (request.form.get('content') or '').strip()
        if not title:
            flash('Memory name is required', 'error')
            return redirect(url_for('memory_detail', id=id))
        if len(title) > 20:
            flash('Memory name must be 20 characters or fewer.', 'error')
            return redirect(url_for('memory_detail', id=id))
        if uid is not None:
            mem = db.execute(
                'SELECT * FROM memories WHERE id = ? AND (user_id = ? OR user_id IS NULL)',
                (id, uid),
            ).fetchone()
        else:
            mem = db.execute('SELECT * FROM memories WHERE id = ?', (id,)).fetchone()
        if not mem:
            flash('Memory not found', 'error')
            return redirect(url_for('memories'))
        try:
            db.execute(
                'UPDATE memories SET title=?, content=?, updated_at=CURRENT_TIMESTAMP WHERE id=?',
                (title, content, id),
            )
            db.commit()
            flash('Memory updated', 'success')
        except Exception as e:
            flash(f'Could not update: {e}', 'error')
        return redirect(url_for('memory_detail', id=id))
    if uid is not None:
        mem = db.execute('SELECT * FROM memories WHERE id = ? AND (user_id = ? OR user_id IS NULL)', (id, uid)).fetchone()
    else:
        mem = db.execute('SELECT * FROM memories WHERE id = ?', (id,)).fetchone()
    if not mem:
        flash('Memory not found', 'error')
        return redirect(url_for('memories'))
    chunks = []
    try:
        chunks = [
            dict(r)
            for r in db.execute(
                'SELECT chunk_index, content FROM memory_chunks WHERE memory_id = ? ORDER BY chunk_index',
                (id,),
            ).fetchall()
        ]
    except Exception:
        chunks = []
    return render_template('memory_detail.html', mem=dict(mem), chunks=chunks)


@app.route('/memories/delete/<int:id>', methods=['POST'])
@login_required
def delete_memory(id):
    """POST-only so link prefetch / accidental GET cannot wipe memories."""
    db = get_db()
    user = get_current_user()
    uid = user['id'] if user else None
    if uid is not None:
        mem = db.execute('SELECT title FROM memories WHERE id=?', (id,)).fetchone()
    else:
        mem = db.execute('SELECT title FROM memories WHERE id=?', (id,)).fetchone()
    if mem:
        try:
            db.execute('DELETE FROM memory_chunks WHERE memory_id = ?', (id,))
        except Exception:
            pass
        db.execute('DELETE FROM memories WHERE id=?', (id,))
        db.commit()
        # Vector cleanup off the request path
        try:
            import threading
            def _bg_del(mid=id):
                try:
                    from core.document_indexer import remove_memory_index
                    remove_memory_index(mid)
                except Exception as ie:
                    print('[milkyway] vector delete skip:', ie)
                try:
                    backup_memories_snapshot()
                except Exception:
                    pass
            threading.Thread(target=_bg_del, daemon=True, name='mw-del').start()
        except Exception:
            pass
        try:
            from core.llm_memory import set_setting
            set_setting(db, f'memory_summary_{id}', '')
        except Exception:
            pass
        log_activity('Memory', f'Deleted: {mem["title"]}')
        flash('Memory deleted', 'success')
    else:
        flash('Memory not found', 'error')
    return redirect(url_for('memories', view='all'))


@app.route('/memories/<int:id>/chunks')
@login_required
def memory_chunks(id):
    """Serenia-style semantic chunk browser for one memory."""
    ensure_user_columns()
    db = get_db()
    user = get_current_user()
    uid = user['id'] if user else None
    mem = db.execute('SELECT * FROM memories WHERE id = ?', (id,)).fetchone()
    if not mem:
        flash('Memory not found', 'error')
        return redirect(url_for('memories'))
    chunks = []
    try:
        chunks = [
            dict(r)
            for r in db.execute(
                'SELECT chunk_index, content FROM memory_chunks WHERE memory_id = ? ORDER BY chunk_index',
                (id,),
            ).fetchall()
        ]
    except Exception:
        chunks = []
    from core.chunking import format_chunk_card
    cards = [format_chunk_card(int(c.get('chunk_index') or i + 1), c.get('content') or '') for i, c in enumerate(chunks)]
    return render_template('memory_chunks.html', mem=dict(mem), chunks=chunks, cards=cards)


@app.route('/memories/<int:id>/generate-chunks', methods=['POST', 'GET'])
@login_required
def generate_memory_chunks(id):
    """Create or refresh professional semantic chunks for a memory (no Hub)."""
    ensure_user_columns()
    db = get_db()
    user = get_current_user()
    uid = user['id'] if user else None
    mem = db.execute('SELECT * FROM memories WHERE id = ?', (id,)).fetchone()
    if not mem:
        flash('Memory not found', 'error')
        return redirect(url_for('memories'))
    content = (mem['content'] or '') if mem else ''
    title = (mem['title'] or '') if mem else ''
    # Prefer AI semantic chunking (Settings API). Fall back to local split if LLM fails/timeout.
    try:
        from core.chunking import chunk_memory_content, semantic_chunks
        chunks = chunk_memory_content(db, title, content, prefer_llm=True)
        if not chunks:
            chunks = semantic_chunks(content) if content else []
    except Exception as e:
        print('[milkyway] AI chunk failed, using local split:', e)
        try:
            from core.chunking import semantic_chunks
            chunks = semantic_chunks(content) if content else []
        except Exception:
            chunks = [content] if content else []
    if not chunks and content:
        chunks = [content]
    try:
        db.execute(
            "CREATE TABLE IF NOT EXISTS memory_chunks ("
            " id INTEGER PRIMARY KEY AUTOINCREMENT,"
            " memory_id INTEGER NOT NULL,"
            " chunk_index INTEGER NOT NULL,"
            " content TEXT NOT NULL,"
            " created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP"
            ")"
        )
        db.execute('DELETE FROM memory_chunks WHERE memory_id = ?', (id,))
        for i, chunk in enumerate(chunks, start=1):
            db.execute(
                'INSERT INTO memory_chunks (memory_id, chunk_index, content) VALUES (?,?,?)',
                (id, i, chunk),
            )
        try:
            # indexing flag for retrieval
            cols = {r[1] for r in db.execute('PRAGMA table_info(memories)').fetchall()}
            if 'indexed' not in cols:
                db.execute('ALTER TABLE memories ADD COLUMN indexed INTEGER DEFAULT 0')
            db.execute(
                'UPDATE memories SET updated_at = CURRENT_TIMESTAMP, indexed = 1 WHERE id = ?',
                (id,),
            )
        except Exception:
            try:
                db.execute(
                    'UPDATE memories SET updated_at = CURRENT_TIMESTAMP WHERE id = ?',
                    (id,),
                )
            except Exception:
                pass
        db.commit()
        # Local vector index (ChromaDB + MiniLM) — never calls external APIs
        try:
            from core.document_indexer import index_memory_chunks
            md = dict(mem) if mem else {}
            index_memory_chunks(
                id,
                title,
                chunks,
                memory_id=md.get('memory_id') or '',
                namespace=md.get('namespace') or md.get('project') or '',
                source_url='',
                category='memory',
                background=True,
            )
        except Exception as ie:
            print('[milkyway] vector index skip:', ie)
    except Exception as e2:
        flash(f'Could not generate chunks: {e2}', 'error')
        return redirect(url_for('memory_detail', id=id))
    try:
        log_activity('Chunks', f'Generated {len(chunks)} chunk(s) for: {title}')
    except Exception:
        pass
    try:
        import threading
        threading.Thread(target=backup_memories_snapshot, daemon=True).start()
    except Exception:
        pass
    flash(f'Generated {len(chunks)} semantic chunk(s).', 'success')
    return redirect(url_for('memory_chunks', id=id))




@app.route('/memories/<int:id>/chunks/<int:index>/edit', methods=['POST'])
@login_required
def edit_memory_chunk(id, index):
    """Edit an existing chunk by index (1-based)."""
    ensure_user_columns()
    db = get_db()
    user = get_current_user()
    uid = user['id'] if user else None
    body = (request.form.get('chunk_body') or request.form.get('content') or '').strip()
    title = (request.form.get('chunk_title') or '').strip()
    if not body:
        flash('Chunk content is required', 'error')
        return redirect(url_for('memory_chunks', id=id))
    if uid is not None:
        mem = db.execute('SELECT id FROM memories WHERE id = ?', (id,)).fetchone()
    else:
        mem = db.execute('SELECT id FROM memories WHERE id = ?', (id,)).fetchone()
    if not mem:
        flash('Memory not found', 'error')
        return redirect(url_for('memories'))
    content = (title + '\n\n' + body).strip() if title else body
    try:
        row = db.execute(
            'SELECT id FROM memory_chunks WHERE memory_id = ? AND chunk_index = ?',
            (id, index),
        ).fetchone()
        if not row:
            flash('Chunk not found', 'error')
            return redirect(url_for('memory_chunks', id=id))
        db.execute(
            'UPDATE memory_chunks SET content = ? WHERE memory_id = ? AND chunk_index = ?',
            (content, id, index),
        )
        db.commit()
        flash(f'Chunk {index} updated.', 'success')
    except Exception as e:
        flash(f'Could not update chunk: {e}', 'error')
    return redirect(url_for('memory_chunks', id=id))


@app.route('/memories/<int:id>/chunks/add', methods=['POST'])
@login_required
def add_memory_chunk(id):
    """Manually add a user-written chunk (no 50-word minimum)."""
    ensure_user_columns()
    db = get_db()
    user = get_current_user()
    uid = user['id'] if user else None
    title = (request.form.get('chunk_title') or '').strip()
    body = (request.form.get('chunk_body') or request.form.get('content') or '').strip()
    if not body and not title:
        flash('Chunk content is required', 'error')
        return redirect(url_for('memory_chunks', id=id))
    if uid is not None:
        mem = db.execute('SELECT id FROM memories WHERE id = ?', (id,)).fetchone()
    else:
        mem = db.execute('SELECT id FROM memories WHERE id = ?', (id,)).fetchone()
    if not mem:
        flash('Memory not found', 'error')
        return redirect(url_for('memories'))
    content = (title + '\n\n' + body).strip() if title else body
    try:
        db.execute(
            "CREATE TABLE IF NOT EXISTS memory_chunks ("
            " id INTEGER PRIMARY KEY AUTOINCREMENT,"
            " memory_id INTEGER NOT NULL,"
            " chunk_index INTEGER NOT NULL,"
            " content TEXT NOT NULL,"
            " created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP"
            ")"
        )
        row = db.execute(
            'SELECT COALESCE(MAX(chunk_index), 0) FROM memory_chunks WHERE memory_id = ?',
            (id,),
        ).fetchone()
        next_idx = int(row[0] or 0) + 1
        db.execute(
            'INSERT INTO memory_chunks (memory_id, chunk_index, content) VALUES (?,?,?)',
            (id, next_idx, content),
        )
        db.commit()
        flash(f'Chunk {next_idx} added.', 'success')
    except Exception as e:
        flash(f'Could not add chunk: {e}', 'error')
    return redirect(url_for('memory_chunks', id=id))


@app.route('/memories/<int:id>/summary', methods=['GET', 'POST'])
@login_required
def memory_summary(id):
    """AI (or heuristic) summary of a memory — viewable near Chunks."""
    ensure_user_columns()
    db = get_db()
    user = get_current_user()
    uid = user['id'] if user else None
    mem = db.execute('SELECT * FROM memories WHERE id = ?', (id,)).fetchone()
    if not mem:
        flash('Memory not found', 'error')
        return redirect(url_for('memories'))
    mem = dict(mem)
    summary = ''
    error = None
    # Prefer cached summary in app_settings key memory_summary_{id}
    from core.llm_memory import get_setting, set_setting, call_llm, llm_settings
    cache_key = f'memory_summary_{id}'
    force = request.method == 'POST' or request.args.get('refresh') == '1'
    if not force:
        summary = (get_setting(db, cache_key) or '').strip()
    if not summary:
        content = (mem.get('content') or '')[:12000]
        title = mem.get('title') or 'Memory'
        try:
            cfg = llm_settings(db)
            if cfg.get('api_key'):
                summary = call_llm(
                    db,
                    [
                        {
                            'role': 'system',
                            'content': (
                                'Write a clear, professional summary of the memory content. '
                                'Use short paragraphs, no markdown tables, no raw URLs, minimal blank lines. '
                                'Cover company/entity, main services, leadership, and notable facts. '
                                '150–280 words. Do not invent facts.'
                            ),
                        },
                        {
                            'role': 'user',
                            'content': f'Title: {title}\n\nContent:\n{content}',
                        },
                    ],
                    temperature=0.2,
                    max_tokens=1200,
                )
                summary = (summary or '').strip()
                if summary:
                    set_setting(db, cache_key, summary)
            else:
                # Heuristic summary without LLM
                from core.chunking import clean_text
                plain = clean_text(content)
                words = plain.split()
                summary = ' '.join(words[:180])
                if len(words) > 180:
                    summary += '…'
                error = 'No API key in Settings — showing a short extract. Add an API key for a full AI summary.'
        except Exception as e:
            error = str(e)[:240]
            from core.chunking import clean_text
            plain = clean_text(content)
            summary = ' '.join(plain.split()[:180])
    return render_template(
        'memory_summary.html',
        mem=mem,
        summary=summary,
        error=error,
    )




@app.route('/memories/merge-preview')
@login_required
def merge_preview_page():
    """Show how selected / duplicate memories look before and after AI merge."""
    db = get_db()
    ids_raw = (request.args.get('ids') or '').strip()
    ids = []
    for part in ids_raw.split(','):
        part = part.strip()
        if part.isdigit():
            ids.append(int(part))
    before = []
    for mid in ids:
        row = db.execute('SELECT * FROM memories WHERE id=?', (mid,)).fetchone()
        if row:
            d = dict(row)
            content = d.get('content') or ''
            d['preview'] = content[:600] + ('…' if len(content) > 600 else '')
            before.append(d)
    after_title = 'Merged memory'
    after_body = ''
    if before:
        parts = []
        titles = []
        for b in before:
            titles.append(b.get('title') or 'Untitled')
            parts.append('## %s\n%s' % (b.get('title') or 'Untitled', (b.get('content') or '').strip()))
        after_body = '\n\n---\n\n'.join(parts)
        after_title = (titles[0] or 'Merged')[:20]
    return render_template(
        'merge_preview.html',
        before=before,
        after_title=after_title,
        after_body=after_body,
        ids=ids,
    )


@app.route('/api/memories/merge-preview', methods=['POST'])
@login_required
def api_merge_preview():
    """Return structured before/after for merge UI."""
    db = get_db()
    data = request.get_json(silent=True) or {}
    ids = data.get('ids') or []
    before = []
    for mid in ids:
        try:
            mid = int(mid)
        except Exception:
            continue
        row = db.execute('SELECT id, memory_id, title, content FROM memories WHERE id=?', (mid,)).fetchone()
        if row:
            d = dict(row)
            c = d.get('content') or ''
            d['preview'] = c[:500] + ('…' if len(c) > 500 else '')
            before.append(d)
    after = ''
    title = 'Merged memory'
    if before:
        after = '\n\n---\n\n'.join(
            '## %s (%s)\n%s' % (b.get('title'), b.get('memory_id') or b.get('id'), b.get('content') or '')
            for b in before
        )
        title = (before[0].get('title') or 'Merged')[:20]
    return jsonify({'ok': True, 'before': before, 'after_title': title, 'after_content': after})


@app.route('/api/memories/merge-duplicates', methods=['POST'])
@login_required
def api_merge_duplicates():
    """AI/heuristic: find near-duplicate memories, merge content, delete extras."""
    ensure_user_columns()
    db = get_db()
    user = get_current_user()
    uid = user['id'] if user else None
    data = request.get_json(silent=True) or {}
    if (data.get('confirm') or '').strip() != 'Merge Memory':
        return {'ok': False, 'error': 'Type Merge Memory to confirm'}, 400

    if uid is not None:
        rows = db.execute(
            'SELECT * FROM memories WHERE user_id = ? OR user_id IS NULL ORDER BY id',
            (uid,),
        ).fetchall()
    else:
        rows = db.execute('SELECT * FROM memories ORDER BY id').fetchall()
    mems = [dict(r) for r in rows]
    if len(mems) < 2:
        return {'ok': True, 'message': 'No duplicates found (need at least 2 memories).', 'removed': 0, 'groups': 0}

    import hashlib, re
    from collections import defaultdict

    def norm(s):
        s = re.sub(r'\s+', ' ', (s or '').lower()).strip()
        s = re.sub(r'[^a-z0-9 ]', '', s)
        return s

    def tokens(s):
        return set(norm(s).split())

    def similar(a, b):
        # Title similarity or content fingerprint overlap
        ta, tb = norm(a.get('title') or ''), norm(b.get('title') or '')
        if ta and tb and (ta == tb or ta in tb or tb in ta):
            return True
        ca, cb = tokens((a.get('content') or '')[:2000]), tokens((b.get('content') or '')[:2000])
        if not ca or not cb:
            return False
        inter = len(ca & cb)
        union = len(ca | cb) or 1
        jacc = inter / union
        if jacc >= 0.55:
            return True
        # same namespace + high word overlap on titles
        na = (a.get('namespace') or a.get('project') or '').lower()
        nb = (b.get('namespace') or b.get('project') or '').lower()
        if na and na == nb and ta and tb:
            tta, ttb = set(ta.split()), set(tb.split())
            if tta and ttb and len(tta & ttb) / max(len(tta | ttb), 1) >= 0.5:
                return True
        return False

    # Union-find style groups
    parent = {m['id']: m['id'] for m in mems}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    for i in range(len(mems)):
        for j in range(i + 1, len(mems)):
            if similar(mems[i], mems[j]):
                union(mems[i]['id'], mems[j]['id'])

    groups = defaultdict(list)
    by_id = {m['id']: m for m in mems}
    for m in mems:
        groups[find(m['id'])].append(m)

    if dry_run:
        preview = []
        for gid, members in groups.items():
            if len(members) < 2:
                continue
            members = sorted(members, key=lambda x: x['id'])
            preview.append({
                'ids': [m['id'] for m in members],
                'titles': [m.get('title') for m in members],
                'memory_ids': [m.get('memory_id') for m in members],
            })
        return jsonify({'ok': True, 'dry_run': True, 'groups': preview, 'preview_ids': (preview[0]['ids'] if preview else [])})

    removed = 0
    merged_groups = 0
    for gid, members in groups.items():
        if len(members) < 2:
            continue
        merged_groups += 1
        # Keep lowest id as primary
        members.sort(key=lambda x: x['id'])
        primary = members[0]
        titles = []
        parts = []
        seen = set()
        for m in members:
            tit = (m.get('title') or '').strip()
            if tit and tit not in titles:
                titles.append(tit)
            c = (m.get('content') or '').strip()
            if not c:
                continue
            fp = hashlib.sha1(norm(c).encode()).hexdigest()[:16]
            if fp in seen:
                continue
            seen.add(fp)
            parts.append(c)
        new_title = (titles[0] if titles else 'Merged')[:20]
        new_content = '\n\n---\n\n'.join(parts)
        db.execute(
            'UPDATE memories SET title=?, content=?, updated_at=CURRENT_TIMESTAMP, indexed=0 WHERE id=?',
            (new_title, new_content, primary['id']),
        )
        try:
            db.execute('DELETE FROM memory_chunks WHERE memory_id = ?', (primary['id'],))
        except Exception:
            pass
        for m in members[1:]:
            try:
                db.execute('DELETE FROM memory_chunks WHERE memory_id = ?', (m['id'],))
            except Exception:
                pass
            db.execute('DELETE FROM memories WHERE id = ?', (m['id'],))
            removed += 1
    db.commit()
    try:
        log_activity('Memory', 'AI merge: %s groups, %s removed' % (merged_groups, removed))
    except Exception:
        pass
    if removed == 0:
        return {'ok': True, 'message': 'No duplicate memories detected.', 'removed': 0, 'groups': 0}
    return {
        'ok': True,
        'message': 'Merged %s group(s), removed %s duplicate(s). Re-generate chunks if needed.' % (merged_groups, removed),
        'removed': removed,
        'groups': merged_groups,
    }



@app.route('/memories/merge', methods=['GET', 'POST'])
@login_required
def merge_memories():
    """Merge selected related/duplicate memories into one (destructive)."""
    ensure_user_columns()
    db = get_db()
    user = get_current_user()
    uid = user['id'] if user else None
    if request.method == 'GET':
        try:
            if uid is not None:
                mems = db.execute(
                    'SELECT id, title, memory_id, content, namespace, project FROM memories '
                    'WHERE user_id = ? OR user_id IS NULL ORDER BY title',
                    (uid,),
                ).fetchall()
            else:
                mems = db.execute(
                    'SELECT id, title, memory_id, content, namespace, project FROM memories ORDER BY title'
                ).fetchall()
        except Exception:
            mems = []
        return render_template('merge_memories.html', memories=mems)

    confirm = (request.form.get('confirm_text') or '').strip()
    if confirm != 'Merge Memory':
        flash('Type Merge Memory exactly to confirm.', 'error')
        return redirect(url_for('merge_memories'))
    ids = request.form.getlist('memory_ids')
    try:
        ids = [int(x) for x in ids]
    except Exception:
        ids = []
    if len(ids) < 2:
        flash('Select at least two memories to merge.', 'error')
        return redirect(url_for('merge_memories'))

    rows = []
    for mid in ids:
        if uid is not None:
            r = db.execute(
                'SELECT * FROM memories WHERE id = ? AND (user_id = ? OR user_id IS NULL)',
                (mid, uid),
            ).fetchone()
        else:
            r = db.execute('SELECT * FROM memories WHERE id = ?', (mid,)).fetchone()
        if r:
            rows.append(dict(r))
    if len(rows) < 2:
        flash('Could not load selected memories.', 'error')
        return redirect(url_for('merge_memories'))

    # Keep first as target; merge titles/content; delete others
    primary = rows[0]
    titles = []
    parts = []
    seen_fp = set()
    import hashlib, re

    def fp(s):
        n = re.sub(r'\s+', ' ', (s or '').lower()).strip()
        return hashlib.sha1(n.encode()).hexdigest()[:12]

    for r in rows:
        t = (r.get('title') or '').strip()
        if t and t not in titles:
            titles.append(t)
        c = (r.get('content') or '').strip()
        if not c:
            continue
        f = fp(c)
        if f in seen_fp:
            continue
        seen_fp.add(f)
        parts.append(c)
    new_title = titles[0][:20] if titles else 'Merged'
    new_content = '\n\n---\n\n'.join(parts)
    ns = primary.get('namespace') or primary.get('project') or 'General'
    try:
        db.execute(
            'UPDATE memories SET title=?, content=?, updated_at=CURRENT_TIMESTAMP WHERE id=?',
            (new_title, new_content, primary['id']),
        )
        # Drop chunks for primary (stale) and delete other memories + their chunks
        for r in rows[1:]:
            try:
                db.execute('DELETE FROM memory_chunks WHERE memory_id = ?', (r['id'],))
            except Exception:
                pass
            db.execute('DELETE FROM memories WHERE id = ?', (r['id'],))
        try:
            db.execute('DELETE FROM memory_chunks WHERE memory_id = ?', (primary['id'],))
        except Exception:
            pass
        db.commit()
        log_activity('Memory', f'Merged {len(rows)} memories into id={primary["id"]} ({new_title})')
        flash(f'Merged {len(rows)} memories into “{new_title}”. Re-generate chunks if needed.', 'success')
        return redirect(url_for('memory_detail', id=primary['id']))
    except Exception as e:
        flash(f'Merge failed: {e}', 'error')
        return redirect(url_for('merge_memories'))


@app.route('/projects')
def projects():
    db = get_db()
    return render_template('projects.html', projects=db.execute('SELECT * FROM projects ORDER BY created_at DESC').fetchall())

@app.route('/projects/add', methods=['POST'])
def add_project():
    name = request.form.get('name', '').strip()
    if not name:
        flash('Name required', 'error')
        return redirect(url_for('projects'))
    db = get_db()
    db.execute('INSERT INTO projects (name, description) VALUES (?,?)', (name, request.form.get('description','')))
    db.commit()
    log_activity('Project', f'Created: {name}')
    flash('Project created!', 'success')
    return redirect(url_for('projects'))

@app.route('/projects/delete/<int:id>')
def delete_project(id):
    db = get_db()
    p = db.execute('SELECT name FROM projects WHERE id=?', (id,)).fetchone()
    if p:
        db.execute('DELETE FROM projects WHERE id=?', (id,))
        db.commit()
        log_activity('Project', f'Deleted: {p["name"]}')
        flash('Project deleted', 'success')
    return redirect(url_for('projects'))

# ---------- DOCUMENTS ----------
@app.route('/documents')
def documents():
    db = get_db()
    return render_template('documents.html',
        documents=db.execute('SELECT * FROM documents ORDER BY created_at DESC').fetchall(),
        projects=db.execute('SELECT name FROM projects ORDER BY name').fetchall())

@app.route('/documents/add', methods=['POST'])
def add_document():
    title = request.form.get('title', '').strip()
    if not title:
        flash('Title required', 'error')
        return redirect(url_for('documents'))
    db = get_db()
    db.execute('INSERT INTO documents (title, content, file_type, project) VALUES (?,?,?,?)',
               (title, request.form.get('content',''), request.form.get('file_type','text'), request.form.get('project','General')))
    db.commit()
    log_activity('Document', f'Added: {title}')
    flash('Document added!', 'success')
    return redirect(url_for('documents'))

@app.route('/documents/delete/<int:id>')
def delete_document(id):
    db = get_db()
    d = db.execute('SELECT title FROM documents WHERE id=?', (id,)).fetchone()
    if d:
        db.execute('DELETE FROM documents WHERE id=?', (id,))
        db.commit()
        log_activity('Document', f'Deleted: {d["title"]}')
        flash('Document deleted', 'success')
    return redirect(url_for('documents'))

# ---------- KNOWLEDGE BASE ----------
@app.route('/knowledge')
def knowledge():
    db = get_db()
    return render_template('knowledge.html', items=db.execute('SELECT * FROM knowledge ORDER BY created_at DESC').fetchall())

@app.route('/knowledge/add', methods=['POST'])
def add_knowledge():
    title = request.form.get('title', '').strip()
    if not title:
        flash('Title required', 'error')
        return redirect(url_for('knowledge'))
    db = get_db()
    db.execute('INSERT INTO knowledge (title, content, tags) VALUES (?,?,?)',
               (title, request.form.get('content',''), request.form.get('tags','')))
    db.commit()
    log_activity('Knowledge', f'Added: {title}')
    flash('Knowledge entry added!', 'success')
    return redirect(url_for('knowledge'))

@app.route('/knowledge/delete/<int:id>')
def delete_knowledge(id):
    db = get_db()
    k = db.execute('SELECT title FROM knowledge WHERE id=?', (id,)).fetchone()
    if k:
        db.execute('DELETE FROM knowledge WHERE id=?', (id,))
        db.commit()
        log_activity('Knowledge', f'Deleted: {k["title"]}')
        flash('Entry deleted', 'success')
    return redirect(url_for('knowledge'))

# ---------- CONNECTED AIs ----------
@app.route('/ais')
def ais():
    db = get_db()
    return render_template('ais.html', ais=db.execute('SELECT * FROM connected_ais ORDER BY name').fetchall())

@app.route('/ais/toggle/<int:id>')
def toggle_ai(id):
    db = get_db()
    ai = db.execute('SELECT * FROM connected_ais WHERE id=?', (id,)).fetchone()
    if ai:
        new = 'offline' if ai['status'] == 'online' else 'online'
        sync = datetime.now().strftime('%Y-%m-%d %H:%M:%S') if new == 'online' else ai['last_sync']
        db.execute('UPDATE connected_ais SET status=?, last_sync=? WHERE id=?', (new, sync, id))
        db.commit()
        log_activity('AI', f'{ai["name"]} is now {new}')
        flash(f'{ai["name"]} is now {new}', 'success')
    return redirect(url_for('ais'))

@app.route('/ais/add', methods=['POST'])
def add_ai():
    name = request.form.get('name', '').strip()
    if not name:
        flash('Name required', 'error')
        return redirect(url_for('ais'))
    db = get_db()
    db.execute('INSERT INTO connected_ais (name, status) VALUES (?,?)', (name, 'offline'))
    db.commit()
    log_activity('AI', f'Connected: {name}')
    flash(f'{name} added!', 'success')
    return redirect(url_for('ais'))

# ---------- AUTOMATIONS ----------
@app.route('/automations')
def automations():
    db = get_db()
    return render_template('automations.html', items=db.execute('SELECT * FROM automations ORDER BY created_at DESC').fetchall())

@app.route('/automations/add', methods=['POST'])
def add_automation():
    name = request.form.get('name', '').strip()
    if not name:
        flash('Name required', 'error')
        return redirect(url_for('automations'))
    db = get_db()
    db.execute('INSERT INTO automations (name, trigger_type, action, status) VALUES (?,?,?,?)',
               (name, request.form.get('trigger_type','manual'), request.form.get('action',''), 'active'))
    db.commit()
    log_activity('Automation', f'Created: {name}')
    flash('Automation created!', 'success')
    return redirect(url_for('automations'))

@app.route('/automations/toggle/<int:id>')
def toggle_automation(id):
    db = get_db()
    a = db.execute('SELECT * FROM automations WHERE id=?', (id,)).fetchone()
    if a:
        new = 'paused' if a['status'] == 'active' else 'active'
        db.execute('UPDATE automations SET status=? WHERE id=?', (new, id))
        db.commit()
        flash(f'{a["name"]} is now {new}', 'success')
    return redirect(url_for('automations'))

@app.route('/automations/delete/<int:id>')
def delete_automation(id):
    db = get_db()
    a = db.execute('SELECT name FROM automations WHERE id=?', (id,)).fetchone()
    if a:
        db.execute('DELETE FROM automations WHERE id=?', (id,))
        db.commit()
        flash('Automation deleted', 'success')
    return redirect(url_for('automations'))

# ---------- MCP CONNECTIONS ----------
@app.route('/mcp')
def mcp():
    db = get_db()
    return render_template('mcp.html', connections=db.execute('SELECT * FROM mcp_connections ORDER BY created_at DESC').fetchall())

@app.route('/mcp/add', methods=['POST'])
def add_mcp():
    name = request.form.get('name', '').strip()
    if not name:
        flash('Name required', 'error')
        return redirect(url_for('mcp'))
    db = get_db()
    db.execute('INSERT INTO mcp_connections (name, endpoint, status) VALUES (?,?,?)',
               (name, request.form.get('endpoint',''), 'disconnected'))
    db.commit()
    log_activity('MCP', f'Added connection: {name}')
    flash('MCP connection added!', 'success')
    return redirect(url_for('mcp'))

@app.route('/mcp/toggle/<int:id>')
def toggle_mcp(id):
    db = get_db()
    c = db.execute('SELECT * FROM mcp_connections WHERE id=?', (id,)).fetchone()
    if c:
        new = 'disconnected' if c['status'] == 'connected' else 'connected'
        db.execute('UPDATE mcp_connections SET status=? WHERE id=?', (new, id))
        db.commit()
        flash(f'{c["name"]} is now {new}', 'success')
    return redirect(url_for('mcp'))

@app.route('/mcp/delete/<int:id>')
def delete_mcp(id):
    db = get_db()
    c = db.execute('SELECT name FROM mcp_connections WHERE id=?', (id,)).fetchone()
    if c:
        db.execute('DELETE FROM mcp_connections WHERE id=?', (id,))
        db.commit()
        flash('Connection removed', 'success')
    return redirect(url_for('mcp'))


# ---------- HUB (was Q. Station) ----------
@app.route('/hub')
def hub():
    """Legacy Hub URL — redirect to Memories (Hub UI removed)."""
    return redirect(url_for('memories'))


@app.route('/playground')
@login_required
def playground():
    db = get_db()
    user = get_current_user()
    uid = user['id'] if user else None
    try:
        total_memories = count_user_memories(uid)
        recent_memories = list_user_memories(uid, limit=8)
    except Exception:
        total_memories, recent_memories = 0, []
    namespaces = []
    try:
        if uid is not None:
            namespaces = db.execute('SELECT * FROM namespaces WHERE user_id = ? ORDER BY name', (uid,)).fetchall()
        else:
            namespaces = db.execute('SELECT * FROM namespaces ORDER BY name').fetchall()
    except Exception:
        namespaces = []
    from core.llm_memory import llm_settings
    cfg = llm_settings(db)
    return render_template(
        'playground.html',
        total_memories=total_memories,
        recent_memories=recent_memories,
        namespaces=namespaces,
        llm_base_url=cfg.get('base_url') or 'https://api.groq.com/openai/v1',
        llm_model=cfg.get('model') or 'openai/gpt-oss-20b',
        has_llm_key=bool(cfg.get('api_key')),
    )

# ---------- NAMESPACES ----------
@app.route('/namespaces')
@login_required
def namespaces_page():
    db = get_db()
    ensure_user_columns(db)
    user = get_current_user()
    uid = user['id'] if user else None
    namespaces = []
    if uid is not None:
        try:
            ensure_user_columns(db)
            # Claim recent unowned rows for this user (create path failed to stamp user_id)
            db.execute(
                """UPDATE namespaces SET user_id = ?
                   WHERE user_id IS NULL
                     AND created_at >= datetime('now', '-2 days')
                     AND id NOT IN (
                       SELECT id FROM namespaces WHERE user_id IS NOT NULL
                     )
                """,
                (uid,),
            )
            # Also claim by exact match if any still null from last hour
            db.execute(
                """UPDATE namespaces SET user_id = ?
                   WHERE user_id IS NULL AND created_at >= datetime('now', '-1 hour')
                """,
                (uid,),
            )
            db.commit()
            namespaces = db.execute(
                'SELECT * FROM namespaces WHERE user_id = ? ORDER BY created_at DESC',
                (uid,),
            ).fetchall()
            # If still empty but table has rows and no other users own data, show & claim all null
            if not namespaces:
                other_owned = db.execute(
                    'SELECT COUNT(*) FROM namespaces WHERE user_id IS NOT NULL AND user_id != ?',
                    (uid,),
                ).fetchone()[0]
                null_count = db.execute(
                    'SELECT COUNT(*) FROM namespaces WHERE user_id IS NULL'
                ).fetchone()[0]
                if other_owned == 0 and null_count > 0:
                    db.execute('UPDATE namespaces SET user_id = ? WHERE user_id IS NULL', (uid,))
                    db.commit()
                    namespaces = db.execute(
                        'SELECT * FROM namespaces WHERE user_id = ? ORDER BY created_at DESC',
                        (uid,),
                    ).fetchall()
        except Exception as e:
            print('[milkyway] namespaces list error:', e)
            try:
                namespaces = db.execute(
                    'SELECT * FROM namespaces ORDER BY created_at DESC'
                ).fetchall()
            except Exception:
                namespaces = []
    enriched = []
    total_memories = 0
    for ns in namespaces:
        d = dict(ns)
        try:
            mem_rows = db.execute(
                "SELECT title, memory_id FROM memories WHERE (namespace = ? OR project = ?) AND (user_id = ? OR user_id IS NULL)",
                (d['name'], d['name'], uid),
            ).fetchall()
            cnt = len(mem_rows)
            d['search_memories'] = ' '.join(
                ((r['title'] or '') + ' ' + (r['memory_id'] or '')).strip() for r in mem_rows
            )
        except Exception:
            try:
                mem_rows = db.execute(
                    "SELECT title, memory_id FROM memories WHERE namespace = ? OR project = ?",
                    (d['name'], d['name']),
                ).fetchall()
                cnt = len(mem_rows)
                d['search_memories'] = ' '.join(
                    ((r['title'] or '') + ' ' + (r['memory_id'] or '')).strip() for r in mem_rows
                )
            except Exception:
                cnt = 0
                d['search_memories'] = ''
        d['memory_count'] = cnt
        total_memories += cnt
        enriched.append(d)

    # Active today: namespaces touched today
    active_today = 0
    try:
        active_today = db.execute(
            "SELECT COUNT(*) FROM namespaces WHERE user_id = ? AND date(COALESCE(updated_at, created_at)) = date('now')",
            (uid,),
        ).fetchone()[0]
    except Exception:
        try:
            active_today = db.execute(
                "SELECT COUNT(*) FROM namespaces WHERE date(created_at) = date('now')"
            ).fetchone()[0]
        except Exception:
            active_today = 0

    recent_activity = []
    try:
        recent_activity = db.execute(
            'SELECT * FROM activities ORDER BY created_at DESC LIMIT 8'
        ).fetchall()
    except Exception:
        recent_activity = []

    mems = []
    if uid is not None:
        try:
            mems = db.execute(
                'SELECT id, title, memory_id, namespace, project FROM memories WHERE user_id = ? ORDER BY title',
                (uid,),
            ).fetchall()
        except Exception:
            mems = []

    return render_template(
        'namespaces.html',
        namespaces=enriched,
        memories=mems,
        total_namespaces=len(enriched),
        total_memories=total_memories,
        active_today=active_today,
        recent_activity=recent_activity,
        default_namespace_id='ns_' + secrets.token_hex(2),
    )


@app.route('/namespaces/<int:id>')
@login_required
def namespace_detail(id):
    db = get_db()
    user = get_current_user()
    uid = user['id'] if user else None
    ns = db.execute('SELECT * FROM namespaces WHERE id = ?', (id,)).fetchone()
    if not ns:
        flash('Namespace not found', 'error')
        return redirect(url_for('namespaces_page'))
    ns = dict(ns)
    if uid is not None and ('user_id' in ns.keys()) and ns['user_id'] is not None and ns['user_id'] != uid:
        flash('Namespace not found', 'error')
        return redirect(url_for('namespaces_page'))
    if uid is not None:
        mems = db.execute(
            'SELECT * FROM memories WHERE (namespace = ? OR project = ?) AND user_id = ? ORDER BY created_at DESC',
            (ns.get('name'), ns.get('name'), uid),
        ).fetchall()
        try:
            all_mems = db.execute(
                'SELECT id, title, memory_id, namespace, project FROM memories WHERE user_id = ? ORDER BY title',
                (uid,),
            ).fetchall()
        except Exception:
            all_mems = []
    else:
        mems = []
        all_mems = []
    return render_template('namespace_detail.html', ns=ns, memories=mems, all_memories=all_mems)



@app.route('/namespaces/<int:id>/detach/<int:mem_id>', methods=['POST'])
@login_required
def detach_memory_from_namespace(id, mem_id):
    """Remove memory from this namespace only (does not delete the memory)."""
    db = get_db()
    user = get_current_user()
    uid = user['id'] if user else None
    ns = db.execute('SELECT * FROM namespaces WHERE id = ?', (id,)).fetchone()
    if not ns:
        flash('Namespace not found', 'error')
        return redirect(url_for('namespaces_page'))
    ns = dict(ns)
    if uid is not None and ns.get('user_id') is not None and ns.get('user_id') != uid:
        flash('Namespace not found', 'error')
        return redirect(url_for('namespaces_page'))
    try:
        if uid is not None:
            db.execute(
                "UPDATE memories SET namespace = '', project = COALESCE(project, 'General') WHERE id = ? AND user_id = ? AND (namespace = ? OR project = ?)",
                (mem_id, uid, ns.get('name'), ns.get('name')),
            )
        else:
            db.execute(
                "UPDATE memories SET namespace = '' WHERE id = ? AND (namespace = ? OR project = ?)",
                (mem_id, ns.get('name'), ns.get('name')),
            )
        db.commit()
        flash('Memory removed from namespace', 'success')
    except Exception as e:
        print('[milkyway] detach error:', e)
        flash('Could not remove memory', 'error')
    return redirect(url_for('namespace_detail', id=id))


@app.route('/namespaces/<int:id>/edit', methods=['GET', 'POST'])
@login_required
def edit_namespace(id):
    db = get_db()
    user = get_current_user()
    uid = user['id'] if user else None
    ns = db.execute('SELECT * FROM namespaces WHERE id = ?', (id,)).fetchone()
    if not ns:
        flash('Namespace not found', 'error')
        return redirect(url_for('namespaces_page'))
    ns = dict(ns)
    if uid is not None and ('user_id' in ns.keys()) and ns['user_id'] is not None and ns['user_id'] != uid:
        flash('Namespace not found', 'error')
        return redirect(url_for('namespaces_page'))
    if request.method == 'POST':
        name = (request.form.get('name') or '').strip()
        # namespace_id is immutable after creation
        namespace_id = ns.get('namespace_id')
        description = request.form.get('description') or ''
        kind = request.form.get('kind') or ns.get('kind') or 'general'
        if not name:
            flash('Name is required', 'error')
            return redirect(url_for('edit_namespace', id=id))
        if len(name) > 20:
            flash('Namespace name must be 20 characters or fewer.', 'error')
            return redirect(url_for('edit_namespace', id=id))
        old_name = ns.get('name')
        clash = db.execute(
            "SELECT id FROM namespaces WHERE id != ? AND lower(name)=lower(?) AND (user_id = ? OR user_id IS NULL)",
            (id, name, uid),
        ).fetchone()
        if clash:
            flash('Name already in use', 'error')
            return redirect(url_for('edit_namespace', id=id))
        try:
            db.execute(
                'UPDATE namespaces SET name=?, kind=?, description=? WHERE id=?',
                (name, kind, description, id),
            )
        except Exception:
            db.execute(
                'UPDATE namespaces SET name=?, kind=?, description=? WHERE id=?',
                (name, kind, description, id),
            )
        if old_name and name != old_name:
            try:
                if uid is not None:
                    db.execute(
                        'UPDATE memories SET namespace = ? WHERE namespace = ? AND user_id = ?',
                        (name, old_name, uid),
                    )
                else:
                    db.execute(
                        'UPDATE memories SET namespace = ? WHERE namespace = ?',
                        (name, old_name),
                    )
            except Exception:
                pass
        db.commit()

        # Attach existing memories (same as create flow)
        group_ids = request.form.getlist('group_memory_ids')
        for mid in group_ids:
            try:
                if uid is not None:
                    db.execute(
                        'UPDATE memories SET namespace = ? WHERE id = ? AND user_id = ?',
                        (name, int(mid), uid),
                    )
                else:
                    db.execute('UPDATE memories SET namespace = ? WHERE id = ?', (name, int(mid)))
            except Exception:
                pass
        if group_ids:
            db.commit()

        # Optional initial memory
        create_mem = request.form.get('create_memory') == '1'
        mem_title = (request.form.get('new_memory_title') or '').strip()
        mem_content = (request.form.get('new_memory_content') or '').strip()
        if create_mem and mem_title:
            milk_id = 'milk_' + secrets.token_hex(4)
            try:
                db.execute(
                    'INSERT INTO memories (memory_id, title, content, source_ai, project, namespace, user_id) VALUES (?,?,?,?,?,?,?)',
                    (milk_id, mem_title, mem_content, 'Manual', name, name, uid),
                )
                db.commit()
            except Exception:
                try:
                    db.execute(
                        'INSERT INTO memories (memory_id, title, content, source_ai, project, namespace) VALUES (?,?,?,?,?,?)',
                        (milk_id, mem_title, mem_content, 'Manual', name, name),
                    )
                    db.commit()
                    if uid is not None:
                        db.execute('UPDATE memories SET user_id = ? WHERE memory_id = ?', (uid, milk_id))
                        db.commit()
                except Exception:
                    pass

        log_activity('Namespace', f'Updated: {name}')
        flash('Namespace updated', 'success')
        return redirect(url_for('namespace_detail', id=id))
    # Edit UI is a popup on list/detail pages; keep route for POST only
    return redirect(url_for('namespace_detail', id=id))


@app.route('/namespaces/add', methods=['GET', 'POST'])
@login_required
def add_namespace():
    db = get_db()
    ensure_user_columns(db)
    user = get_current_user()
    uid = user['id'] if user else None
    default_namespace_id = 'ns_' + secrets.token_hex(2)

    if request.method == 'GET':
        mems = []
        if uid is not None:
            try:
                mems = db.execute(
                    "SELECT id, title, memory_id, namespace, project, user_id FROM memories WHERE user_id = ? OR user_id IS NULL ORDER BY title",
                    (uid,),
                ).fetchall()
            except Exception:
                try:
                    mems = db.execute(
                        "SELECT id, title, memory_id, namespace, project FROM memories ORDER BY title"
                    ).fetchall()
                except Exception:
                    mems = []
        return render_template(
            'namespace_add.html',
            default_namespace_id=default_namespace_id,
            memories=mems,
        )

    name = (request.form.get('name') or '').strip()
    namespace_id = (request.form.get('namespace_id') or '').strip()
    if not namespace_id:
        namespace_id = default_namespace_id
    if not name:
        flash('Namespace name is required', 'error')
        return redirect(url_for('add_namespace'))
    if len(name) > 20:
        flash('Namespace name must be 20 characters or fewer.', 'error')
        return redirect(url_for('add_namespace'))
    clash = db.execute(
        "SELECT id FROM namespaces WHERE (lower(name)=lower(?) OR lower(COALESCE(namespace_id,''))=lower(?)) AND (user_id = ? OR user_id IS NULL)",
        (name, namespace_id, uid),
    ).fetchone()
    if clash:
        flash('A namespace namespace with that name or ID already exists.', 'error')
        return redirect(url_for('add_namespace'))
    kind = request.form.get('kind') or 'general'
    description = request.form.get('description') or ''
    ensure_user_columns(db)
    ns_row_id = None
    try:
        cur = db.execute(
            'INSERT INTO namespaces (namespace_id, name, kind, description, user_id) VALUES (?,?,?,?,?)',
            (namespace_id, name, kind, description, uid),
        )
        ns_row_id = cur.lastrowid
    except Exception as e1:
        print('[milkyway] ns insert with user_id failed:', e1)
        try:
            cur = db.execute(
                'INSERT INTO namespaces (namespace_id, name, kind, description) VALUES (?,?,?,?)',
                (namespace_id, name, kind, description),
            )
            ns_row_id = cur.lastrowid
        except Exception as e2:
            print('[milkyway] ns insert fallback failed:', e2)
            try:
                cur = db.execute(
                    'INSERT INTO namespaces (name, kind, description) VALUES (?,?,?)',
                    (name, kind, description),
                )
                ns_row_id = cur.lastrowid
            except Exception as e3:
                flash(f'Could not create namespace: {e3}', 'error')
                return redirect(url_for('add_namespace'))
    # Force ownership on the exact row we just created
    if ns_row_id and uid is not None:
        try:
            db.execute('UPDATE namespaces SET user_id = ? WHERE id = ?', (uid, ns_row_id))
        except Exception as e:
            print('[milkyway] ns user_id stamp failed:', e)
    db.commit()

    group_ids = request.form.getlist('group_memory_ids')
    for mid in group_ids:
        try:
            if uid is not None:
                db.execute(
                    'UPDATE memories SET namespace = ? WHERE id = ? AND user_id = ?',
                    (name, int(mid), uid),
                )
            else:
                db.execute('UPDATE memories SET namespace = ? WHERE id = ?', (name, int(mid)))
        except Exception:
            pass
    if group_ids:
        db.commit()

    create_mem = request.form.get('create_memory') == '1'
    mem_title = (request.form.get('new_memory_title') or '').strip()
    mem_content = (request.form.get('new_memory_content') or '').strip()
    if create_mem and mem_title:
        milk_id = 'milk_' + secrets.token_hex(4)
        try:
            db.execute(
                'INSERT INTO memories (memory_id, title, content, source_ai, project, namespace, user_id) VALUES (?,?,?,?,?,?,?)',
                (milk_id, mem_title, mem_content, 'Manual', name, name, uid),
            )
            db.commit()
        except Exception:
            try:
                db.execute(
                    'INSERT INTO memories (memory_id, title, content, source_ai, project, namespace) VALUES (?,?,?,?,?,?)',
                    (milk_id, mem_title, mem_content, 'Manual', name, name),
                )
                db.commit()
                if uid is not None:
                    db.execute('UPDATE memories SET user_id = ? WHERE memory_id = ?', (uid, milk_id))
                    db.commit()
            except Exception:
                pass

    log_activity('Namespace', f'Created: {name} ({namespace_id})')
    flash('Namespace created', 'success')
    if ns_row_id:
        return redirect(url_for('namespace_detail', id=ns_row_id))
    row = db.execute(
        'SELECT id FROM namespaces WHERE namespace_id = ? OR name = ? ORDER BY id DESC LIMIT 1',
        (namespace_id, name),
    ).fetchone()
    if row:
        return redirect(url_for('namespace_detail', id=row['id']))
    return redirect(url_for('namespaces_page'))


@app.route('/namespaces/delete/<int:id>')
@login_required
def delete_namespace(id):
    db = get_db()
    user = get_current_user()
    uid = user['id'] if user else None
    row = db.execute('SELECT name, user_id FROM namespaces WHERE id=?', (id,)).fetchone()
    if row:
        if uid is not None and row['user_id'] is not None and row['user_id'] != uid:
            flash('Namespace not found', 'error')
            return redirect(url_for('namespaces_page'))
        db.execute('DELETE FROM namespaces WHERE id=?', (id,))
        db.commit()
        log_activity('Namespace', f'Deleted: {row["name"]}')
        flash('Namespace deleted', 'success')
    return redirect(url_for('namespaces_page'))


# ---------- ANALYTICS ----------
@app.route('/analytics')
def analytics():
    db = get_db()
    by_ai = db.execute('SELECT source_ai, COUNT(*) as cnt FROM memories GROUP BY source_ai ORDER BY cnt DESC').fetchall()
    by_project = db.execute('SELECT project, COUNT(*) as cnt FROM memories GROUP BY project ORDER BY cnt DESC').fetchall()
    return render_template('analytics.html',
        total_memories=db.execute('SELECT COUNT(*) FROM memories').fetchone()[0],
                        total_knowledge=db.execute('SELECT COUNT(*) FROM knowledge').fetchone()[0],
        total_activities=db.execute('SELECT COUNT(*) FROM activities').fetchone()[0],
        by_ai=by_ai,
        by_project=by_project)

# ---------- HISTORY ----------
@app.route('/history')
def history():
    db = get_db()
    return render_template('history.html',
        activities=db.execute('SELECT * FROM activities ORDER BY created_at DESC LIMIT 50').fetchall())

# ---------- PRIVACY ----------
@app.route('/privacy')
def privacy():
    return render_template('privacy.html')

# ---------- SETTINGS ----------
@app.route('/settings', methods=['GET', 'POST'])
@login_required
def settings():
    from core.llm_memory import set_setting, llm_settings
    message = None
    error = None
    db = get_db()
    if request.method == 'POST':
        api_key = (request.form.get('llm_api_key') or '').strip()
        base_url = (request.form.get('llm_base_url') or '').strip() or 'https://api.groq.com/openai/v1'
        model = (request.form.get('llm_model') or '').strip()
        preset = (request.form.get('llm_model_preset') or '').strip()
        if preset and preset != 'custom':
            model = preset
        if not model:
            model = 'openai/gpt-oss-20b'
        if api_key:
            set_setting(db, 'llm_api_key', api_key)
        set_setting(db, 'llm_base_url', base_url.rstrip('/'))
        set_setting(db, 'llm_model', model)
        message = 'Inference settings saved. Playground will use the same API.'
        try:
            log_activity('Settings', 'Updated LLM inference settings')
        except Exception:
            pass
    cfg = llm_settings(db)
    return render_template(
        'settings.html',
        llm_base_url=cfg.get('base_url') or 'https://api.groq.com/openai/v1',
        llm_model=cfg.get('model') or 'openai/gpt-oss-20b',
        has_llm_key=bool(cfg.get('api_key')),
        message=message,
        error=error,
    )


# ---------- GLOBAL SEARCH ----------
@app.route('/search')
def search():
    q = request.args.get('q', '').strip()
    db = get_db()
    memories, documents, knowledge, projects = [], [], [], []
    if q:
        like = f'%{q}%'
        memories = db.execute(
            'SELECT * FROM memories WHERE title LIKE ? OR content LIKE ? OR source_ai LIKE ? OR project LIKE ? ORDER BY created_at DESC',
            (like, like, like, like)
        ).fetchall()
        documents = db.execute(
            'SELECT * FROM documents WHERE title LIKE ? OR content LIKE ? OR project LIKE ? ORDER BY created_at DESC',
            (like, like, like)
        ).fetchall()
        knowledge = db.execute(
            'SELECT * FROM knowledge WHERE title LIKE ? OR content LIKE ? OR tags LIKE ? ORDER BY created_at DESC',
            (like, like, like)
        ).fetchall()
        projects = db.execute(
            'SELECT * FROM projects WHERE name LIKE ? OR description LIKE ? ORDER BY created_at DESC',
            (like, like)
        ).fetchall()
    return render_template('search.html', q=q, memories=memories, documents=documents, knowledge=knowledge, projects=projects)


# ---------- PROFILE ----------
@app.route('/profile/update', methods=['POST'])
def update_profile():
    name = request.form.get('name', '').strip() or 'Explorer'
    role = request.form.get('role', '').strip() or 'Administrator'
    db = get_db()

    photo_path = ''
    file = request.files.get('photo')
    if file and file.filename:
        import os, uuid
        ext = os.path.splitext(file.filename)[1].lower()
        if ext in ['.jpg', '.jpeg', '.png', '.gif', '.webp']:
            fname = f'profile_{uuid.uuid4().hex[:8]}{ext}'
            upload_dir = os.path.join(os.path.dirname(__file__), 'static', 'uploads')
            os.makedirs(upload_dir, exist_ok=True)
            file.save(os.path.join(upload_dir, fname))
            photo_path = f'uploads/{fname}'

    existing = db.execute('SELECT photo FROM profile WHERE id = 1').fetchone()
    if photo_path:
        db.execute('UPDATE profile SET name=?, role=?, photo=?, updated_at=CURRENT_TIMESTAMP WHERE id=1',
                   (name, role, photo_path))
    else:
        db.execute('UPDATE profile SET name=?, role=?, updated_at=CURRENT_TIMESTAMP WHERE id=1',
                   (name, role))
    db.commit()
    log_activity('Profile', f'Updated profile: {name}')
    flash('Profile updated!', 'success')
    return redirect(request.referrer or url_for('dashboard'))



# OAuth blueprint (also registered from asgi.py)
try:
    from routes.oauth import oauth_bp
    if 'oauth' not in app.blueprints:
        app.register_blueprint(oauth_bp)
except Exception:
    pass



# ---------- API for MCP verification (same DB) ----------
@app.route('/api/memories')
def api_list_memories():
    from core.db import connect, init_app_tables
    init_app_tables()
    limit = min(int(request.args.get('limit', 20)), 100)
    conn = connect()
    try:
        try:
            rows = conn.execute(
                '''SELECT id, memory_id, title, content, source_ai, project, namespace, created_at, updated_at
                   FROM memories ORDER BY created_at DESC LIMIT ?''',
                (limit,),
            ).fetchall()
        except Exception:
            rows = conn.execute(
                'SELECT id, title, content, source_ai, project, created_at FROM memories ORDER BY created_at DESC LIMIT ?',
                (limit,),
            ).fetchall()
        return {'ok': True, 'count': len(rows), 'memories': [dict(r) for r in rows]}
    finally:
        conn.close()

@app.route('/api/memories', methods=['POST'])
def api_add_memory():
    from core.db import connect, init_app_tables
    init_app_tables()
    data = request.get_json(silent=True) or {}
    title = (data.get('title') or data.get('name') or request.form.get('title') or '').strip()
    if not title:
        return {'ok': False, 'error': 'title required'}, 400
    content = data.get('content') or request.form.get('content') or ''
    source_ai = data.get('source_ai') or request.form.get('source_ai') or 'API'
    project = data.get('project') or request.form.get('project') or 'General'
    memory_id = (data.get('memory_id') or request.form.get('memory_id') or '').strip()
    if not memory_id:
        memory_id = 'milk_' + secrets.token_hex(4)
    if title.lower() == memory_id.lower():
        return {'ok': False, 'error': 'memory name and memory_id cannot be the same'}, 400
    conn = connect()
    try:
        clash = conn.execute(
            'SELECT id FROM memories WHERE lower(memory_id)=lower(?)', (memory_id,)
        ).fetchone()
        if clash:
            return {'ok': False, 'error': 'memory_id already exists'}, 409
        cur = conn.execute(
            '''INSERT INTO memories (memory_id, title, content, source_ai, project, updated_at)
               VALUES (?,?,?,?,?,CURRENT_TIMESTAMP)''',
            (memory_id, title, content, source_ai, project),
        )
        conn.commit()
        mid = cur.lastrowid
    except Exception:
        cur = conn.execute(
            'INSERT INTO memories (title, content, source_ai, project) VALUES (?,?,?,?)',
            (title, content, source_ai, project),
        )
        conn.commit()
        mid = cur.lastrowid
        memory_id = None
    finally:
        conn.close()
    log_activity('Memory', f'API add: {title}')
    return {'ok': True, 'id': mid, 'title': title, 'memory_id': memory_id}




@app.route('/api/extract-file', methods=['POST'])
@login_required
def api_extract_file():
    """Extract text from uploaded files (pdf, images via OCR, office, text)."""
    import io, re
    f = request.files.get('file') or request.files.get('files')
    if not f or not f.filename:
        return {'ok': False, 'error': 'No file uploaded'}, 400
    name = f.filename
    ext = (name.rsplit('.', 1)[-1] if '.' in name else '').lower()
    data = f.read()
    if not data:
        return {'ok': False, 'error': 'Empty file'}, 400
    text = ''
    errors = []

    def extract_pdf(blob: bytes) -> str:
        parts = []
        # 1) pypdf
        try:
            from pypdf import PdfReader
            reader = PdfReader(io.BytesIO(blob))
            for page in reader.pages:
                parts.append(page.extract_text() or '')
            out = '\n\n'.join(parts).strip()
            if out:
                return out
        except Exception as e:
            errors.append('pypdf: %s' % e)
        # 2) PyPDF2
        try:
            from PyPDF2 import PdfReader as R2
            reader = R2(io.BytesIO(blob))
            parts = [(pg.extract_text() or '') for pg in reader.pages]
            out = '\n\n'.join(parts).strip()
            if out:
                return out
        except Exception as e:
            errors.append('PyPDF2: %s' % e)
        # 3) pdfminer.six
        try:
            from pdfminer.high_level import extract_text as pdfminer_extract
            out = (pdfminer_extract(io.BytesIO(blob)) or '').strip()
            if out:
                return out
        except Exception as e:
            errors.append('pdfminer: %s' % e)
        return ''

    def extract_image_ocr(blob: bytes) -> str:
        # Prefer pytesseract (local OCR) — never send image to external APIs
        try:
            from PIL import Image
            import pytesseract
            img = Image.open(io.BytesIO(blob))
            if img.mode not in ('RGB', 'L'):
                img = img.convert('RGB')
            out = (pytesseract.image_to_string(img) or '').strip()
            if out:
                return out
        except Exception as e:
            errors.append('ocr: %s' % e)
        return ''

    try:
        if ext in ('txt', 'md', 'csv', 'json', 'log', 'html', 'htm', 'rtf'):
            text = data.decode('utf-8', errors='replace')
            if ext in ('html', 'htm'):
                text = re.sub(r'(?is)<script[^>]*>.*?</script>', ' ', text)
                text = re.sub(r'(?is)<style[^>]*>.*?</style>', ' ', text)
                text = re.sub(r'<[^>]+>', ' ', text)
                text = re.sub(r'\s+', ' ', text)
        elif ext == 'pdf':
            text = extract_pdf(data)
            if not text:
                return {
                    'ok': False,
                    'error': 'PDF text extract failed. File may be scanned/image-only. '
                             'Install pdfminer.six or upload a text-based PDF. Details: '
                             + '; '.join(errors)[:240],
                }, 400
        elif ext in ('png', 'jpg', 'jpeg', 'gif', 'webp', 'bmp', 'tif', 'tiff'):
            text = extract_image_ocr(data)
            if not text:
                return {
                    'ok': False,
                    'error': 'Image OCR found no text. Install local OCR: pip install pytesseract pillow '
                             'and the Tesseract binary. Details: ' + '; '.join(errors)[:200],
                }, 400
        elif ext in ('docx',):
            try:
                import zipfile
                with zipfile.ZipFile(io.BytesIO(data)) as z:
                    xml = z.read('word/document.xml').decode('utf-8', errors='replace')
                text = re.sub(r'<w:tab[^/]*/>', '\t', xml)
                text = re.sub(r'</w:p>', '\n', text)
                text = re.sub(r'<[^>]+>', '', text)
                text = re.sub(r'\n{3,}', '\n\n', text).strip()
            except Exception as e:
                return {'ok': False, 'error': 'DOCX extract failed: %s' % e}, 400
        elif ext in ('xlsx', 'xls'):
            try:
                import openpyxl
                wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
                rows = []
                for ws in wb.worksheets:
                    for row in ws.iter_rows(values_only=True):
                        cells = [str(c) for c in row if c is not None and str(c).strip()]
                        if cells:
                            rows.append(', '.join(cells))
                text = '\n'.join(rows)
            except Exception as e:
                # fallback: try csv-ish decode
                try:
                    text = data.decode('utf-8', errors='replace')
                except Exception:
                    return {'ok': False, 'error': 'Spreadsheet extract failed: %s' % e}, 400
        else:
            try:
                text = data.decode('utf-8')
            except Exception:
                return {'ok': False, 'error': 'Unsupported file type: .%s' % ext}, 400
    except Exception as e:
        return {'ok': False, 'error': str(e)[:240]}, 400

    text = (text or '').strip()
    if not text:
        return {'ok': False, 'error': 'No text extracted from file'}, 400
    try:
        from core.chunking import clean_text
        cleaned = clean_text(text)
        if cleaned:
            text = cleaned
    except Exception:
        pass
    title = name.rsplit('.', 1)[0].replace('_', ' ').replace('-', ' ')[:80]
    organize = (request.form.get('organize') or '1') == '1'
    chunks = []
    if organize:
        try:
            from core.llm_memory import organize_and_chunk_text
            db = get_db()
            title2, organized, chunks = organize_and_chunk_text(
                db, title, text[:14000], source_url='file://%s' % name
            )
            if organized:
                text = organized
                title = title2 or title
        except Exception as e:
            print('[milkyway] extract-file organize:', e)
    return {
        'ok': True,
        'title': title,
        'content': text,
        'chunks': chunks[:24],
        'filename': name,
        'chars': len(text),
    }


@app.route('/api/fetch-url', methods=['POST'])
def api_fetch_url():
    """Fetch one or more webpages; organize + semantic-chunk with configured LLM."""
    import re as _re
    from html import unescape
    from core.llm_memory import organize_and_chunk_text
    data = request.get_json(silent=True) or {}
    raw_urls = data.get('urls') or data.get('url') or request.form.get('urls') or request.form.get('url') or ''
    if isinstance(raw_urls, str):
        urls = [u.strip() for u in _re.split(r'[\n,]+', raw_urls) if u.strip()]
    elif isinstance(raw_urls, (list, tuple)):
        urls = [str(u).strip() for u in raw_urls if str(u).strip()]
    else:
        urls = []
    if not urls:
        return {'ok': False, 'error': 'url required'}, 400
    if len(urls) > 8:
        return {'ok': False, 'error': 'Maximum 8 URLs per import'}, 400
    organize = bool(data.get('organize', True))
    results, combined_parts, all_chunks, titles = [], [], [], []
    headers = {
        'User-Agent': 'MilkywayMemoryBot/1.0 (+https://milkyway.local)',
        'Accept': 'text/html,application/xhtml+xml,text/plain;q=0.9,*/*;q=0.8',
    }
    try:
        import httpx
    except Exception as e:
        return {'ok': False, 'error': 'httpx missing: %s' % e}, 500

    def _extract(html):
        title = ''
        mt = _re.search(r'<title[^>]*>(.*?)</title>', html, _re.I | _re.S)
        if mt:
            title = _re.sub(r'\s+', ' ', unescape(_re.sub(r'<[^>]+>', '', mt.group(1)))).strip()
        body = _re.sub(r'(?is)<(script|style|noscript|svg|iframe|nav|footer|header)[^>]*>.*?</\1>', ' ', html)
        body = _re.sub(r'(?is)<!--.*?-->', ' ', body)
        body = _re.sub(r'(?is)<[^>]+>', '\n', body)
        body = unescape(body)
        body = _re.sub(r'[ \t]+', ' ', body)
        body = _re.sub(r'\n{3,}', '\n\n', body)
        body = _re.sub(r' +\n', '\n', body).strip()
        if len(body) > 14000:
            body = body[:14000] + '\n\n[...truncated]'
        return title, body

    db = get_db()
    with httpx.Client(timeout=25.0, follow_redirects=True, headers=headers) as client:
        for url in urls:
            if not url.startswith(('http://', 'https://')):
                url = 'https://' + url
            try:
                resp = client.get(url)
                if resp.status_code >= 400:
                    results.append({'url': url, 'ok': False, 'error': 'HTTP %s' % resp.status_code})
                    continue
                title, body = _extract(resp.text or '')
                if not body:
                    results.append({'url': url, 'ok': False, 'error': 'No readable text'})
                    continue
                if organize:
                    title2, organized, chunks = organize_and_chunk_text(db, title, body, source_url=url)
                else:
                    title2, organized, chunks = title, body, []
                # Final display cleanup: dense readable prose
                try:
                    from core.chunking import clean_text
                    organized = clean_text(organized or '')
                except Exception:
                    organized = (organized or '').strip()
                results.append({
                    'url': url, 'ok': True, 'title': title2, 'content': organized,
                    'chunks': chunks, 'chars': len(organized or ''),
                })
                titles.append(title2 or title or url)
                header = (title2 or title or url).strip()
                block = organized
                if header and not organized.lower().startswith(header.lower()[:20].lower()):
                    block = header + '\n\n' + organized
                combined_parts.append(block)
                for c in chunks:
                    all_chunks.append(c)
            except Exception as e:
                results.append({'url': url, 'ok': False, 'error': str(e)[:200]})

    ok_count = sum(1 for r in results if r.get('ok'))
    if ok_count == 0:
        return {'ok': False, 'error': (results[0].get('error') if results else 'Fetch failed'), 'results': results}, 400
    combined = '\n\n---\n\n'.join(combined_parts)
    main_title = titles[0] if len(titles) == 1 else 'Imported (%s pages)' % ok_count
    return {
        'ok': True, 'title': main_title, 'content': combined, 'chunks': all_chunks[:40],
        'chars': len(combined), 'results': results, 'count': ok_count,
    }




@app.route('/api/vector/status')
@login_required
def api_vector_status():
    from core.embedding_engine import embedding_status, chroma_persist_dir
    from core.vector_database import chroma_status
    return {
        'ok': True,
        'embedding': embedding_status(),
        'chroma': chroma_status(),
        'persist_dir': str(chroma_persist_dir()),
    }


@app.route('/api/vector/search', methods=['POST'])
@login_required
def api_vector_search():
    """Local hybrid search (Chroma + BM25). No external APIs."""
    data = request.get_json(silent=True) or {}
    q = (data.get('query') or data.get('q') or '').strip()
    if not q:
        return {'ok': False, 'error': 'query required'}, 400
    top_k = int(data.get('top_k') or data.get('k') or 8)
    min_score = float(data.get('min_score') or 0.15)
    memory_id = data.get('memory_id')
    namespace = data.get('namespace')
    try:
        from core.hybrid_search import hybrid_search
        hits = hybrid_search(
            q,
            top_k=top_k,
            min_score=min_score,
            memory_id=str(memory_id) if memory_id else None,
            namespace=namespace,
        )
        return {'ok': True, 'query': q, 'count': len(hits), 'results': hits}
    except Exception as e:
        return {'ok': False, 'error': str(e)[:300]}, 400


@app.route('/api/vector/reindex/<int:id>', methods=['POST'])
@login_required
def api_vector_reindex(id):
    ensure_user_columns()
    db = get_db()
    user = get_current_user()
    uid = user['id'] if user else None
    if uid is not None:
        mem = db.execute(
            'SELECT * FROM memories WHERE id=? AND (user_id=? OR user_id IS NULL)',
            (id, uid),
        ).fetchone()
    else:
        mem = db.execute('SELECT * FROM memories WHERE id=?', (id,)).fetchone()
    if not mem:
        return {'ok': False, 'error': 'Memory not found'}, 404
    try:
        chunks = [
            r['content']
            for r in db.execute(
                'SELECT content FROM memory_chunks WHERE memory_id=? ORDER BY chunk_index',
                (id,),
            ).fetchall()
        ]
    except Exception:
        chunks = []
    if not chunks and mem['content']:
        chunks = [mem['content']]
    try:
        from core.document_indexer import index_memory_chunks
        res = index_memory_chunks(
            id,
            mem['title'] or '',
            chunks,
            memory_id=mem['memory_id'] or '',
            namespace=mem['namespace'] or mem['project'] or '',
        )
        return {'ok': True, **res}
    except Exception as e:
        return {'ok': False, 'error': str(e)[:300]}, 400



@app.route('/api/playground/chat', methods=['POST'])
@login_required
def api_playground_chat():
    """Chat with full memory awareness + optional create memory/namespace actions."""
    from core.llm_memory import call_llm, llm_settings
    import re, json as _json
    data = request.get_json(silent=True) or {}
    message = (data.get('message') or data.get('prompt') or '').strip()
    if not message:
        return {'ok': False, 'error': 'message required'}, 400
    use_memory = data.get('use_memory', True)
    user = get_current_user()
    uid = user['id'] if user else None
    db = get_db()
    ensure_user_columns(db)

    context_bits = []
    ns_bits = []
    mem_count = 0
    if use_memory:
        try:
            mems = list_user_memories(uid, limit=80)
            mem_count = len(mems)
            for m in mems:
                try:
                    mid = m['id']
                    title = m['title'] or 'Untitled'
                    ns = m['namespace'] or m['project'] or 'General'
                    milk = m['memory_id'] or ''
                    indexed = int(m['indexed'] or 0) if 'indexed' in m.keys() else 0
                except Exception:
                    try:
                        d = dict(m)
                        mid = d.get('id')
                        title = d.get('title') or 'Untitled'
                        ns = d.get('namespace') or d.get('project') or 'General'
                        milk = d.get('memory_id') or ''
                        indexed = int(d.get('indexed') or 0)
                    except Exception:
                        continue
                # Prefer indexed chunks (cheaper / more relevant) over full body
                body = ''
                if indexed:
                    try:
                        ch = db.execute(
                            'SELECT content FROM memory_chunks WHERE memory_id = ? ORDER BY chunk_index LIMIT 8',
                            (mid,),
                        ).fetchall()
                        if ch:
                            body = ' | '.join((r[0] or '')[:400] for r in ch)
                    except Exception:
                        body = ''
                if not body:
                    try:
                        body = (m['content'] or '')[:900]
                    except Exception:
                        body = (dict(m).get('content') or '')[:900]
                context_bits.append(
                    'id=%s | %s | ns=%s | %s | %s' % (mid, milk, ns, title, body)
                )
        except Exception as e:
            print('[milkyway] playground memory load:', e)
        try:
            if uid is not None:
                nss = db.execute(
                    'SELECT name, namespace_id FROM namespaces WHERE user_id = ? OR user_id IS NULL ORDER BY name LIMIT 40',
                    (uid,),
                ).fetchall()
            else:
                nss = db.execute('SELECT name, namespace_id FROM namespaces ORDER BY name LIMIT 40').fetchall()
            for n in nss:
                ns_bits.append('%s (%s)' % (n['name'], n['namespace_id'] or ''))
        except Exception:
            pass

    hybrid_bits = []
    try:
        import re as _re
        from core.hybrid_search import hybrid_search
        milk_ids = _re.findall(r'\bmilk_[a-zA-Z0-9]+\b', message)
        ns_ids = _re.findall(r'\bns_[a-zA-Z0-9]+\b', message)
        mem_pk = None
        ns_name = None
        if milk_ids:
            row = db.execute(
                'SELECT id, title, namespace, project FROM memories WHERE memory_id = ? LIMIT 1',
                (milk_ids[0],),
            ).fetchone()
            if row:
                mem_pk = str(row['id'])
                hybrid_bits.append('Scoped to memory %s (%s)' % (milk_ids[0], row['title']))
        if ns_ids and not mem_pk:
            row = db.execute(
                'SELECT name FROM namespaces WHERE namespace_id = ? LIMIT 1',
                (ns_ids[0],),
            ).fetchone()
            if row:
                ns_name = row['name']
                hybrid_bits.append('Scoped to namespace %s (%s)' % (ns_ids[0], ns_name))
            else:
                ns_name = ns_ids[0]
        hits = hybrid_search(
            message,
            top_k=8,
            min_score=0.1,
            memory_id=mem_pk,
            namespace=ns_name,
        )
        for h in hits:
            meta = h.get('metadata') or {}
            hybrid_bits.append(
                '[score=%.2f | %s | milk=%s | chunk %s]\n%s'
                % (
                    float(h.get('score') or 0),
                    meta.get('title') or '',
                    meta.get('memory_key') or meta.get('memory_id') or '',
                    meta.get('chunk_index') or '',
                    (h.get('document') or '')[:900],
                )
            )
    except Exception as he:
        print('[milkyway] hybrid search skip:', he)

    system = (
        'You are Milkyway Playground — an assistant with full access to the user\'s knowledge base.\n'
        'You know every memory and namespace listed below (including items previously stored or synced).\n'
        'Prefer indexed chunk summaries when answering to stay accurate and concise.\n'
        'If the user asks you to create a memory or namespace, reply with a short confirmation AND include a single JSON action block on its own line in this exact form:\n'
        'ACTION:{"type":"create_memory","title":"...","content":"...","namespace":"General"}\n'
        'or ACTION:{"type":"create_namespace","name":"..."}\n'
        'Only emit ACTION when the user clearly requests creation. Never invent ACTION for normal Q&A.\n'
        'Do not claim you cannot create things — the system will execute valid ACTION blocks.'
    )
    if ns_bits:
        system += '\n\nNamespaces (%s):\n' % len(ns_bits) + '\n'.join(ns_bits)
    if hybrid_bits:
        system += '\n\nTop hybrid search hits (local Chroma+BM25):\n' + '\n'.join(hybrid_bits)
    if context_bits:
        system += '\n\nMemories (%s) — use these as ground truth:\n' % mem_count + '\n'.join(context_bits)
    else:
        system += '\n\n(No memories stored yet.)'

    try:
        ov_model = (data.get('model') or '').strip() or None
        ov_key = (data.get('api_key') or '').strip() or None
        ov_base = (data.get('base_url') or '').strip() or None
        reply = call_llm(
            db,
            [
                {'role': 'system', 'content': system},
                {'role': 'user', 'content': message},
            ],
            temperature=0.3,
            max_tokens=2048,
            model=ov_model,
            api_key=ov_key,
            base_url=ov_base,
        )
        actions = []
        # Execute ACTION blocks
        for match in re.finditer(r'ACTION:\s*(\{.*?\})', reply or '', re.S):
            try:
                act = _json.loads(match.group(1))
            except Exception:
                continue
            atype = (act.get('type') or '').strip()
            if atype == 'create_memory':
                title = (act.get('title') or 'Untitled')[:20]
                content = (act.get('content') or '').strip()
                ns = (act.get('namespace') or 'General')[:20]
                milk_id = 'milk_' + secrets.token_hex(4)
                try:
                    db.execute(
                        'INSERT INTO memories (memory_id, title, content, source_ai, project, namespace, user_id, indexed) VALUES (?,?,?,?,?,?,?,0)',
                        (milk_id, title, content, 'Playground', ns, ns, uid),
                    )
                    db.commit()
                    actions.append({'type': 'create_memory', 'title': title, 'memory_id': milk_id})
                except Exception as e:
                    actions.append({'type': 'create_memory', 'error': str(e)[:120]})
            elif atype == 'create_namespace':
                name = (act.get('name') or '').strip()[:20]
                if name:
                    ns_id = 'ns_' + secrets.token_hex(2)
                    try:
                        db.execute(
                            'INSERT INTO namespaces (namespace_id, name, user_id) VALUES (?,?,?)',
                            (ns_id, name, uid),
                        )
                        db.commit()
                        actions.append({'type': 'create_namespace', 'name': name, 'namespace_id': ns_id})
                    except Exception as e:
                        actions.append({'type': 'create_namespace', 'error': str(e)[:120]})
        # Strip ACTION lines from visible reply
        clean_reply = re.sub(r'ACTION:\s*\{.*?\}\s*', '', reply or '', flags=re.S).strip()
        if actions:
            notes = []
            for a in actions:
                if a.get('error'):
                    notes.append('Could not %s: %s' % (a.get('type'), a['error']))
                elif a.get('type') == 'create_memory':
                    notes.append('Created memory “%s” (%s).' % (a.get('title'), a.get('memory_id')))
                elif a.get('type') == 'create_namespace':
                    notes.append('Created namespace “%s”.' % a.get('name'))
            if notes:
                clean_reply = (clean_reply + '\n\n' + '\n'.join(notes)).strip()
        used_model = ov_model or llm_settings(db)['model']
        return {
            'ok': True,
            'reply': clean_reply,
            'model': used_model,
            'memories_used': mem_count,
            'actions': actions,
        }
    except Exception as e:
        return {'ok': False, 'error': str(e)[:300]}, 400



@app.route('/api/charts')
def api_charts():
    """Memory growth + activity for dashboard charts."""
    from core.db import connect, init_app_tables
    from datetime import datetime, timedelta
    init_app_tables()
    conn = connect()
    try:
        # last 14 days memory counts by created date
        labels = []
        mem_counts = []
        req_counts = []
        today = datetime.utcnow().date()
        for i in range(13, -1, -1):
            d = today - timedelta(days=i)
            labels.append(d.strftime('%b %d'))
            day = d.isoformat()
            m = conn.execute(
                "SELECT COUNT(*) FROM memories WHERE date(created_at)=?",
                (day,),
            ).fetchone()[0]
            a = conn.execute(
                "SELECT COUNT(*) FROM activities WHERE date(created_at)=?",
                (day,),
            ).fetchone()[0]
            mem_counts.append(m)
            req_counts.append(a)
        # cumulative memories
        cum = []
        total = 0
        for c in mem_counts:
            total += c
            cum.append(total)
        # if all zero, seed visual from total so chart isn't empty
        if total == 0:
            n = conn.execute("SELECT COUNT(*) FROM memories").fetchone()[0]
            if n:
                cum = [max(0, n - (13 - i)) for i in range(14)]
        return {
            'ok': True,
            'memory_labels': labels,
            'memory_counts': cum,
            'request_labels': labels,
            'request_counts': req_counts,
        }
    finally:
        conn.close()


@app.route('/api/build')
def api_build():
    """Debug: confirm which code the local server is running."""
    import time
    from pathlib import Path as _P
    root = _P(app.root_path)
    files = {}
    for rel in ('templates/playground.html', 'templates/memory_detail.html', 'static/app.js', 'core/chunking.py'):
        fp = root / rel
        files[rel] = int(fp.stat().st_mtime) if fp.is_file() else None
    return {
        'ok': True,
        'is_prod': _running_prod(),
        'spa_enabled': _running_prod(),
        'started_at': getattr(app, '_started_at', None),
        'root': str(root),
        'files_mtime': files,
    }


@app.route('/api/health')
def api_health():

    from core.db import connect, init_app_tables, get_db_path
    init_app_tables()
    conn = connect()
    try:
        n = conn.execute('SELECT COUNT(*) FROM memories').fetchone()[0]
    finally:
        conn.close()
    return {'ok': True, 'memories': n, 'db_path': get_db_path()}



@app.route('/database')
@login_required
def database_page():
    """Export / import the full SQLite database."""
    from core.db import get_db_path
    import os
    path = get_db_path()
    size = 0
    try:
        size = os.path.getsize(path)
    except Exception:
        pass
    return render_template('database.html', db_path=path, db_size=size, active='database')


@app.route('/database/export')
@login_required
def database_export():
    from core.db import get_db_path
    from flask import send_file
    import os
    path = get_db_path()
    if not os.path.isfile(path):
        flash('Database file not found', 'error')
        return redirect(url_for('database_page'))
    return send_file(
        path,
        as_attachment=True,
        download_name='milkyway_backup.db',
        mimetype='application/octet-stream',
    )


@app.route('/database/import', methods=['POST'])
@login_required
def database_import():
    """Replace the live SQLite DB with an uploaded .db file."""
    from core.db import get_db_path
    import os, shutil, time
    f = request.files.get('file')
    if not f or not f.filename:
        flash('Choose a .db file to import', 'error')
        return redirect(url_for('database_page'))
    name = (f.filename or '').lower()
    if not (name.endswith('.db') or name.endswith('.sqlite') or name.endswith('.sqlite3')):
        flash('File must be a SQLite database (.db)', 'error')
        return redirect(url_for('database_page'))
    dest = get_db_path()
    # Close request DB connection
    try:
        db = getattr(g, '_database', None)
        if db is not None:
            db.close()
            g._database = None
    except Exception:
        pass
    backup = dest + '.pre_import_%s' % int(time.time())
    try:
        if os.path.isfile(dest):
            shutil.copy2(dest, backup)
        # write upload to temp then replace
        tmp = dest + '.import_tmp'
        f.save(tmp)
        # quick validity check
        import sqlite3
        test = sqlite3.connect(tmp)
        try:
            test.execute('SELECT name FROM sqlite_master LIMIT 1').fetchone()
        finally:
            test.close()
        os.replace(tmp, dest)
        flash('Database imported successfully. Sign in again if needed.', 'success')
    except Exception as e:
        flash('Import failed: %s' % e, 'error')
        try:
            if os.path.isfile(tmp):
                os.remove(tmp)
        except Exception:
            pass
    return redirect(url_for('database_page'))


if __name__ == '__main__':
    # Keep existing data; only create missing tables / seed once
    init_db()
    print('\n🚀 Milkyway Dashboard running!')
    print('👉 http://127.0.0.1:5000')
    print('🌌 MCP server:  python mcp_server.py          (stdio for Claude Desktop)')
    print('               python mcp_server.py --transport http  (remote link)\n')
    app.run(debug=True, host='0.0.0.0', port=5000)
