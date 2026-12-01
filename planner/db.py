"""Database backend adapter.

SQLite is the default so the standalone submission keeps running with Python
alone. PLANNER_DB_BACKEND=postgres selects PostgreSQL: each former SQLite file
maps to one schema (planner_root, acct_<hex>, demo_<hex>) so every query stays
account-scoped. psycopg and boto3 are imported lazily only in postgres mode.
Connections authenticate with a libpq-style env; when PGPASSWORD is unset an
IAM database auth token is generated (RDS; GRANT rds_iam required) and cached.
"""
import hashlib
import os
import re
import sqlite3
import time

BACKEND = os.environ.get("PLANNER_DB_BACKEND", "sqlite").strip().lower()
IntegrityError = sqlite3.IntegrityError

_TOKEN = {"value": None, "expires": 0.0}


def is_postgres():
    return BACKEND == "postgres"


def _namespace(database_path):
    """Schema prefix isolating apps/tests that share one PostgreSQL database."""
    flag = os.environ.get("PLANNER_PG_NAMESPACE", "")
    if not flag:
        return ""
    digest = hashlib.sha1(os.path.abspath(database_path).encode()).hexdigest()
    return "n" + digest[:10] + "_"


def pg_schema(path, database_path):
    """Map a logical planner database path to its PostgreSQL schema name."""
    base = os.path.basename(path)
    prefix = _namespace(database_path)
    if os.path.abspath(path) == os.path.abspath(database_path):
        return prefix + "planner_root"
    parent = os.path.basename(os.path.dirname(path))
    if parent.endswith(".demos") and re.fullmatch(r"[0-9a-f]{32}\.db", base):
        if parent == os.path.basename(os.path.abspath(database_path)) + ".demos":
            return prefix + "demo_" + base[:-3]
        # Account-scoped demo dirs (<account>.db.demos): keep the same
        # per-account isolation the SQLite file layout enforces.
        owner = parent[:-len(".db.demos")]
        owner = owner if re.fullmatch(r"[0-9a-f]{32}", owner) \
            else hashlib.sha1(parent.encode()).hexdigest()[:32]
        return prefix + "demo_" + owner[:16] + "_" + base[:-3]
    if parent == os.path.basename(os.path.abspath(database_path)) + ".accounts" \
            and re.fullmatch(r"[0-9a-f]{32}\.db", base):
        return prefix + "acct_" + base[:-3]
    raise ValueError(f"unmapped database path: {path}")


def _pg_password():
    if os.environ.get("PGPASSWORD"):
        return os.environ["PGPASSWORD"]
    if _TOKEN["value"] and _TOKEN["expires"] > time.time() + 60:
        return _TOKEN["value"]
    import boto3  # lazy: only needed for RDS IAM auth
    region = os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION")
    client = boto3.client("rds", region_name=region)
    _TOKEN["value"] = client.generate_db_auth_token(
        os.environ["PGHOST"], int(os.environ.get("PGPORT", "5432")), os.environ["PGUSER"])
    _TOKEN["expires"] = time.time() + 600
    return _TOKEN["value"]


def _pg_sslmode():
    """IAM-token connections must verify the RDS CA; password logins (tests,
    local dev) fall back to the libpq default unless PGSSLMODE is set."""
    if os.environ.get("PGPASSWORD"):
        return os.environ.get("PGSSLMODE", "prefer")
    return os.environ.get("PGSSLMODE", "verify-full")


_ENSURED = set()


def _ensure_schema(schema):
    if schema in _ENSURED:
        return
    from psycopg import sql
    probe = _pg_connect("public")
    try:
        probe.execute(sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(sql.Identifier(schema)))
        probe.commit()
    finally:
        probe.close()
    _ENSURED.add(schema)
    if os.environ.get("PLANNER_PG_NAMESPACE") and not _CLEANUP_REGISTERED[0]:
        _CLEANUP_REGISTERED[0] = True
        import atexit
        atexit.register(_drop_test_schemas)


_CLEANUP_REGISTERED = [False]


def _drop_test_schemas():
    """Remove namespaced test schemas so repeated suites leave the DB clean."""
    try:
        from psycopg import sql
        probe = _pg_connect("public")
        try:
            for schema in _ENSURED:
                probe.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(
                    sql.Identifier(schema)))
            probe.commit()
        finally:
            probe.close()
    except Exception:
        pass


def _pg_connect(schema):
    import psycopg
    from psycopg import sql
    conn = psycopg.connect(
        host=os.environ["PGHOST"],
        port=int(os.environ.get("PGPORT", "5432")),
        dbname=os.environ["PGDATABASE"],
        user=os.environ["PGUSER"],
        password=_pg_password(),
        sslmode=_pg_sslmode(),
        sslrootcert=os.environ.get("PGSSLROOTCERT") or None,
        autocommit=False,
    )
    conn.execute(sql.SQL("SET search_path TO {}").format(sql.Identifier(schema)))
    # SET inside an open transaction is undone by ROLLBACK; commit so the
    # search_path survives the app's own rollbacks for the connection's life.
    conn.commit()
    return conn


class PgRow(dict):
    """dict with sqlite3.Row-style positional access too."""
    __slots__ = ("_values",)

    def __init__(self, mapping, values):
        super().__init__(mapping)
        object.__setattr__(self, "_values", values)

    def __getitem__(self, key):
        if isinstance(key, int):
            return self._values[key]
        return super().__getitem__(key)


class PgCursor:
    def __init__(self, cursor):
        self._cursor = cursor

    def _row(self, tup):
        if tup is None:
            return None
        names = [c.name for c in self._cursor.description]
        return PgRow(dict(zip(names, tup)), tup)

    def fetchone(self):
        return self._row(self._cursor.fetchone())

    def fetchall(self):
        return [self._row(t) for t in self._cursor.fetchall()]

    def __iter__(self):
        return iter(self.fetchall())

    @property
    def rowcount(self):
        return self._cursor.rowcount

    @property
    def lastrowid(self):
        raise AttributeError("lastrowid is not portable; use RETURNING")


_TABLE_INFO = re.compile(r"^\s*PRAGMA\s+table_info\s*\(\s*([A-Za-z_][A-Za-z0-9_]*)\s*\)\s*;?\s*$")


def _translate(statement):
    """SQLite SQL -> PostgreSQL SQL for the statements this app issues."""
    if statement == "BEGIN IMMEDIATE":
        return "SELECT pg_advisory_xact_lock(hashtext(current_schema()))"
    if statement == "PRAGMA foreign_keys = ON":
        return "SELECT 1"
    m = _TABLE_INFO.match(statement)
    if m:
        return ("SELECT column_name AS name FROM information_schema.columns "
                f"WHERE table_schema = current_schema() AND table_name = '{m.group(1)}'")
    if statement.startswith("DELETE FROM sqlite_sequence"):
        tables = re.findall(r"'([a-z_]+)'", statement)
        return " ".join(f"ALTER SEQUENCE {t}_id_seq RESTART WITH 1;" for t in tables)
    return statement.replace("?", "%s")


class PgConnection:
    def __init__(self, conn):
        self._conn = conn

    def execute(self, statement, params=()):
        cur = self._conn.cursor()
        cur.execute(_translate(statement), params)
        return PgCursor(cur)

    def executemany(self, statement, seq):
        cur = self._conn.cursor()
        cur.executemany(_translate(statement), seq)
        return PgCursor(cur)

    def executescript(self, script):
        cur = self._conn.cursor()
        for statement in script.split(";"):
            if statement.strip():
                cur.execute(statement)
        return PgCursor(cur)

    def commit(self):
        self._conn.commit()

    def rollback(self):
        self._conn.rollback()

    def close(self):
        self._conn.close()

    @property
    def in_transaction(self):
        return self._conn.info.transaction_status.name != "IDLE"


def _translate_errors(fn):
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except Exception as exc:
            if type(exc).__module__.startswith("psycopg") and type(exc).__name__ == "UniqueViolation":
                raise IntegrityError(str(exc)) from exc
            raise
    return wrapper


def connect(path, database_path=None):
    """sqlite3-compatible connection. In postgres mode path maps to a schema."""
    if is_postgres():
        database_path = database_path or os.environ.get(
            "PLANNER_DB_PATH", os.path.join(os.path.dirname(os.path.abspath(__file__)), "planner.db"))
        schema = pg_schema(path, database_path)
        _ensure_schema(schema)
        conn = PgConnection(_pg_connect(schema))
        conn.execute = _translate_errors(conn.execute)
        conn.executemany = _translate_errors(conn.executemany)
        return conn
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def target_exists(path, database_path=None):
    """Whether this demo/account target already holds data (demo cookie check)."""
    if is_postgres():
        schema = pg_schema(path, database_path or os.environ["PLANNER_DB_PATH"])
        probe = _pg_connect("public")
        try:
            row = probe.execute(
                "SELECT 1 FROM information_schema.schemata WHERE schema_name = %s",
                (schema,)).fetchone()
            return row is not None
        finally:
            probe.close()
    return os.path.isfile(path)


def pg_public_conn():
    """Direct connection (search_path=public) for schema administration."""
    return _pg_connect("public")
