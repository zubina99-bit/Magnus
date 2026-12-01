"""Database-backed authentication; session tokens are never written to browser storage."""
import hashlib
import os
import re
import secrets
import db as dbmod
import time
import uuid
from contextlib import closing
from flask import g, jsonify, redirect, request
from werkzeug.security import check_password_hash, generate_password_hash



def browser_cookie_flags(secure_default=False):
    # Over HTTPS, keep planner cookies usable inside an embedded preview frame
    # (SameSite=None requires Secure; Partitioned survives third-party cookie blocking);
    # mutations stay protected by the Origin check.
    https = request.is_secure or request.headers.get('X-Forwarded-Proto', '').split(',')[0].strip() == 'https'
    if https:
        return {'samesite': 'None', 'secure': True, 'partitioned': True}
    return {'samesite': 'Strict', 'secure': secure_default}

def install_auth(app, connect, seed_practice=None):
    with closing(connect(app.config['DATABASE'])) as db:
        db.executescript('''
        CREATE TABLE IF NOT EXISTS accounts (id TEXT PRIMARY KEY, login_id TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS login_sessions (token_hash TEXT PRIMARY KEY, account_id TEXT NOT NULL REFERENCES accounts(id), expires INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS login_attempts (key TEXT PRIMARY KEY, failures INTEGER NOT NULL, until INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS classroom_workspaces (selector_hash TEXT PRIMARY KEY, account_id TEXT UNIQUE NOT NULL REFERENCES accounts(id));
        ''')
        db.commit()
    # Unknown IDs still pay the password hashing cost, preventing a timing shortcut.
    dummy = generate_password_hash(secrets.token_urlsafe(32))

    def session_token():
        # An explicit header from an embedded planner frame wins; it keeps previews signed in
        # when the browser blocks third-party cookies (headers are never sent cross-site).
        token = request.headers.get('X-Planner-Session', '') or request.cookies.get('ws-session', '')
        return token if re.fullmatch(r'[A-Za-z0-9_-]{20,64}', token) else ''

    def digest(token):
        return hashlib.sha256(token.encode()).hexdigest()

    @app.before_request
    def authenticate():
        g.account_id = None
        g.classroom_demo = False
        if app.config.get('AUTH_TEST_BYPASS'):
            return
        if request.method not in ('GET', 'HEAD', 'OPTIONS'):
            origin = request.headers.get('Origin')
            if request.headers.get('Sec-Fetch-Site') == 'cross-site' or (origin and origin.rstrip('/') not in {request.host_url.rstrip('/'), 'https://' + request.host}):
                return jsonify(error='This request must come from your planner.'), 403
            if request.method in ('POST', 'PUT', 'PATCH') and request.path != '/api/demo/exit' and not request.is_json:
                return jsonify(error='Send a JSON request.'), 415
        token = session_token()
        if token:
            with closing(connect(app.config['DATABASE'])) as db:
                row = db.execute('SELECT a.id, a.login_id, EXISTS(SELECT 1 FROM classroom_workspaces c WHERE c.account_id=a.id) AS classroom_demo FROM login_sessions s JOIN accounts a ON a.id=s.account_id WHERE s.token_hash=? AND s.expires>?', (digest(token), int(time.time()))).fetchone()
                if row:
                    g.account_id, g.login_id = row['id'], row['login_id']
                    g.classroom_demo = bool(row['classroom_demo'])
                    if g.classroom_demo:
                        g.login_id = 'admin'
        # The planner page is only a shell (all data comes from signed-in APIs), so an
        # embedded frame may load it and then authenticate its API calls with a header.
        # Only an explicit top-level browser navigation is redirected to sign in.
        shell = request.path == '/magnus' and request.headers.get('Sec-Fetch-Dest') != 'document'
        public = shell or request.path in ('/', '/planner') or request.path.startswith('/static/') or request.path in ('/api/auth/login', '/api/auth/register', '/api/auth/me')
        if not public and not g.account_id:
            if request.path.startswith('/api/'):
                return jsonify(error='Sign in to open Magnus.'), 401
            return redirect('/')

    def cookie_flags():
        return browser_cookie_flags(app.config['AUTH_COOKIE_SECURE'])

    def signed_in(db, account):
        token = secrets.token_urlsafe(32)
        now = int(time.time())
        db.execute('DELETE FROM login_sessions WHERE expires<=?', (now,))
        db.execute('INSERT INTO login_sessions VALUES (?, ?, ?)', (digest(token), account['id'], now + 7 * 86400))
        db.commit()
        response = jsonify(login_id=account['login_id'], redirect='/magnus', session=token)
        response.set_cookie('ws-session', token, max_age=7 * 86400, httponly=True, **cookie_flags())
        response.delete_cookie('ws-demo', **cookie_flags())
        return response

    @app.get('/api/auth/me')
    def me():
        return jsonify(authenticated=bool(g.account_id), login_id=getattr(g, 'login_id', None), classroom_demo=g.classroom_demo)

    def classroom_login():
        # Public classroom credentials do NOT select a shared or privileged account.
        # An opaque browser cookie restores only this browser's fictional workspace.
        selector = request.cookies.get('ws-classroom', '')
        if not re.fullmatch(r'[A-Za-z0-9_-]{43}', selector):
            selector = secrets.token_urlsafe(32)
        with closing(connect(app.config['DATABASE'])) as db:
            row = db.execute('SELECT account_id FROM classroom_workspaces WHERE selector_hash=?', (digest(selector),)).fetchone()
            account_id = row['account_id'] if row else uuid.uuid4().hex
            if not row:
                db.execute('INSERT INTO accounts VALUES (?, ?, ?)', (account_id, 'classroom-' + account_id, generate_password_hash(secrets.token_urlsafe(32))))
                db.execute('INSERT INTO classroom_workspaces VALUES (?, ?)', (digest(selector), account_id))
            if seed_practice:
                directory = os.path.abspath(app.config['DATABASE']) + '.accounts'
                os.makedirs(directory, exist_ok=True)
                seed_practice(os.path.join(directory, account_id + '.db'))
            response = signed_in(db, {'id': account_id, 'login_id': 'admin'})
            response.set_cookie('ws-classroom', selector, max_age=7 * 86400, httponly=True, **cookie_flags())
            return response

    def credentials():
        body = request.get_json(silent=True) or {}
        if not isinstance(body, dict):
            return None, None, 'Send a JSON object with Login ID and password.'
        login, password = body.get('login_id'), body.get('password')
        if not isinstance(login, str) or not re.fullmatch(r'[a-zA-Z0-9_.-]{3,40}', login.strip()):
            return None, None, 'Use a Login ID of 3–40 letters, numbers, dots, dashes or underscores.'
        if not isinstance(password, str) or not 10 <= len(password) <= 128:
            return None, None, 'Use a password with 10–128 characters.'
        return login.strip().lower(), password, None

    @app.post('/api/auth/register')
    def register():
        login, password, error = credentials()
        if error:
            return jsonify(error=error), 400
        account = {'id': uuid.uuid4().hex, 'login_id': login}
        hashed = generate_password_hash(password)
        with closing(connect(app.config['DATABASE'])) as db:
            try:
                db.execute('INSERT INTO accounts VALUES (?, ?, ?)', (account['id'], login, hashed))
                return signed_in(db, account)
            except dbmod.IntegrityError:
                return jsonify(error='That Login ID is unavailable. Choose another.'), 409

    @app.post('/api/auth/login')
    def login():
        body = request.get_json(silent=True)
        if isinstance(body, dict) and isinstance(body.get('login_id'), str) and body['login_id'].strip().lower() == 'admin' and body.get('password') == 'admin':
            return classroom_login()
        login_id, password, error = credentials()
        if error:
            return jsonify(error=error), 400
        key = digest((request.remote_addr or '') + ':' + login_id)
        now = int(time.time())
        with closing(connect(app.config['DATABASE'])) as db:
            attempt = db.execute('SELECT * FROM login_attempts WHERE key=?', (key,)).fetchone()
            if attempt and attempt['until'] > now and attempt['failures'] >= 5:
                return jsonify(error='Too many attempts. Please try again in 10 minutes.'), 429
            account = db.execute('SELECT * FROM accounts WHERE login_id=?', (login_id,)).fetchone()
            valid = check_password_hash(account['password_hash'] if account else dummy, password)
            if not account or not valid:
                failures = attempt['failures'] + 1 if attempt and attempt['until'] > now else 1
                db.execute('INSERT INTO login_attempts VALUES (?, ?, ?) ON CONFLICT (key) DO UPDATE SET failures=excluded.failures, until=excluded.until', (key, failures, now + 600))
                db.commit()
                return jsonify(error='Login ID or password is incorrect.'), 401
            db.execute('DELETE FROM login_attempts WHERE key=?', (key,))
            return signed_in(db, account)

    @app.post('/api/auth/logout')
    def logout():
        with closing(connect(app.config['DATABASE'])) as db:
            db.execute('DELETE FROM login_sessions WHERE token_hash=?', (digest(session_token()),))
            db.commit()
        response = jsonify(redirect='/')
        response.delete_cookie('ws-session', **cookie_flags())
        response.delete_cookie('ws-demo', **cookie_flags())
        return response

    def account_path():
        if app.config.get('AUTH_TEST_BYPASS'):
            return app.config['DATABASE']
        directory = os.path.abspath(app.config['DATABASE']) + '.accounts'
        os.makedirs(directory, exist_ok=True)
        return os.path.join(directory, g.account_id + '.db')

    return account_path