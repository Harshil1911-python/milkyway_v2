from flask import Flask, render_template, request, redirect, url_for, g, flash
import sqlite3
from datetime import datetime
import os

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'milkyway-secret-key-change-in-production')
app.config['DATABASE'] = __import__('core.db', fromlist=['get_db_path']).get_db_path()

def get_db():
    db = getattr(g, '_database', None)
    if db is None:
        db = g._database = sqlite3.connect(app.config['DATABASE'])
        db.row_factory = sqlite3.Row
    return db

@app.teardown_appcontext
def close_connection(exception):
    db = getattr(g, '_database', None)
    if db is not None:
        db.close()

def log_activity(action, details):
    db = get_db()
    db.execute('INSERT INTO activities (action, details) VALUES (?, ?)', (action, details))
    db.commit()

def init_db():
    with app.app_context():
        db = get_db()
        db.executescript('''
            CREATE TABLE IF NOT EXISTS memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                content TEXT,
                source_ai TEXT,
                project TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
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
    db = get_db()
    row = db.execute('SELECT * FROM profile WHERE id = 1').fetchone()
    if not row:
        db.execute("INSERT INTO profile (id, name, role) VALUES (1, 'Explorer', 'Administrator')")
        db.commit()
        row = db.execute('SELECT * FROM profile WHERE id = 1').fetchone()
    return row

# ---------- DASHBOARD ----------
@app.context_processor
def inject_profile():
    try:
        return {'profile': get_profile()}
    except Exception:
        return {'profile': {'name': 'Explorer', 'role': 'Administrator', 'photo': ''}}

@app.route('/')
def dashboard():
    db = get_db()
    profile = get_profile()
    return render_template('dashboard.html',
        profile=profile,
        total_memories=db.execute('SELECT COUNT(*) FROM memories').fetchone()[0],
        total_projects=db.execute('SELECT COUNT(*) FROM projects').fetchone()[0],
        online_ais=db.execute("SELECT COUNT(*) FROM connected_ais WHERE status='online'").fetchone()[0],
        total_ais=db.execute('SELECT COUNT(*) FROM connected_ais').fetchone()[0],
        total_docs=db.execute('SELECT COUNT(*) FROM documents').fetchone()[0],
        recent_memories=db.execute('SELECT * FROM memories ORDER BY created_at DESC LIMIT 5').fetchall(),
        recent_activities=db.execute('SELECT * FROM activities ORDER BY created_at DESC LIMIT 6').fetchall(),
    )

# ---------- MEMORIES ----------
@app.route('/memories')
def memories():
    db = get_db()
    try:
        namespaces = db.execute('SELECT * FROM namespaces ORDER BY name').fetchall()
    except Exception:
        namespaces = []
    return render_template('memories.html',
        memories=db.execute('SELECT * FROM memories ORDER BY created_at DESC').fetchall(),
        projects=db.execute('SELECT name FROM projects ORDER BY name').fetchall(),
        namespaces=namespaces)

@app.route('/memories/add', methods=['POST'])
def add_memory():
    title = request.form.get('title', '').strip()
    if not title:
        flash('Title is required', 'error')
        return redirect(url_for('memories'))
    db = get_db()
    namespace = request.form.get('namespace') or request.form.get('project') or 'General'
    try:
        db.execute('INSERT INTO memories (title, content, source_ai, project, namespace) VALUES (?,?,?,?,?)',
                   (title, request.form.get('content',''), request.form.get('source_ai','Manual'), request.form.get('project','General'), namespace))
    except Exception:
        db.execute('INSERT INTO memories (title, content, source_ai, project) VALUES (?,?,?,?)',
                   (title, request.form.get('content',''), request.form.get('source_ai','Manual'), request.form.get('project','General')))
    db.commit()
    log_activity('Memory', f'Added: {title}')
    flash('Memory added!', 'success')
    return redirect(url_for('memories'))

@app.route('/memories/delete/<int:id>')
def delete_memory(id):
    db = get_db()
    mem = db.execute('SELECT title FROM memories WHERE id=?', (id,)).fetchone()
    if mem:
        db.execute('DELETE FROM memories WHERE id=?', (id,))
        db.commit()
        log_activity('Memory', f'Deleted: {mem["title"]}')
        flash('Memory deleted', 'success')
    return redirect(url_for('memories'))

# ---------- PROJECTS ----------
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


# ---------- PLAYGROUND ----------
@app.route('/playground')
def playground():
    db = get_db()
    return render_template('playground.html',
        total_memories=db.execute('SELECT COUNT(*) FROM memories').fetchone()[0],
        recent_memories=db.execute('SELECT * FROM memories ORDER BY created_at DESC LIMIT 8').fetchall(),
    )

# ---------- NAMESPACES ----------
@app.route('/namespaces/add', methods=['POST'])
def add_namespace():
    name = request.form.get('name', '').strip()
    if not name:
        flash('Namespace name required', 'error')
        return redirect(url_for('memories'))
    db = get_db()
    try:
        db.execute('INSERT INTO namespaces (name, kind, description) VALUES (?,?,?)',
                   (name, request.form.get('kind','general'), request.form.get('description','')))
        db.commit()
        log_activity('Namespace', f'Created: {name}')
        flash('Namespace created', 'success')
    except Exception as e:
        flash(str(e), 'error')
    return redirect(url_for('memories'))

@app.route('/namespaces/delete/<int:id>')
def delete_namespace(id):
    db = get_db()
    row = db.execute('SELECT name FROM namespaces WHERE id=?', (id,)).fetchone()
    if row:
        db.execute('DELETE FROM namespaces WHERE id=?', (id,))
        db.commit()
        log_activity('Namespace', f'Deleted: {row["name"]}')
        flash('Namespace deleted', 'success')
    return redirect(url_for('memories'))

# ---------- ANALYTICS ----------
@app.route('/analytics')
def analytics():
    db = get_db()
    by_ai = db.execute('SELECT source_ai, COUNT(*) as cnt FROM memories GROUP BY source_ai ORDER BY cnt DESC').fetchall()
    by_project = db.execute('SELECT project, COUNT(*) as cnt FROM memories GROUP BY project ORDER BY cnt DESC').fetchall()
    return render_template('analytics.html',
        total_memories=db.execute('SELECT COUNT(*) FROM memories').fetchone()[0],
        total_projects=db.execute('SELECT COUNT(*) FROM projects').fetchone()[0],
        total_docs=db.execute('SELECT COUNT(*) FROM documents').fetchone()[0],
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
@app.route('/settings')
def settings():
    return render_template('settings.html')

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
    title = (data.get('title') or request.form.get('title') or '').strip()
    if not title:
        return {'ok': False, 'error': 'title required'}, 400
    content = data.get('content') or request.form.get('content') or ''
    source_ai = data.get('source_ai') or request.form.get('source_ai') or 'API'
    project = data.get('project') or request.form.get('project') or 'General'
    conn = connect()
    try:
        cur = conn.execute(
            'INSERT INTO memories (title, content, source_ai, project) VALUES (?,?,?,?)',
            (title, content, source_ai, project),
        )
        conn.commit()
        mid = cur.lastrowid
    finally:
        conn.close()
    log_activity('Memory', f'API add: {title}')
    return {'ok': True, 'id': mid, 'title': title}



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


if __name__ == '__main__':
    # Keep existing data; only create missing tables / seed once
    init_db()
    print('\n🚀 Milkyway Dashboard running!')
    print('👉 http://127.0.0.1:5000')
    print('🌌 MCP server:  python mcp_server.py          (stdio for Claude Desktop)')
    print('               python mcp_server.py --transport http  (remote link)\n')
    app.run(debug=True, host='0.0.0.0', port=5000)
