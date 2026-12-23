"""Database tables and file encryption."""
import os, sqlite3
from pathlib import Path
from cryptography.fernet import Fernet

DATA = Path(os.getenv("DATA_DIR", Path(__file__).parent / "data"))

SCHEMA = """
CREATE TABLE users(id TEXT PRIMARY KEY, firm_id TEXT, name TEXT, email TEXT UNIQUE, salt BLOB, pw BLOB);
CREATE TABLE matters(id TEXT PRIMARY KEY, firm_id TEXT, name TEXT, client_id TEXT);
CREATE TABLE firms(id TEXT PRIMARY KEY, name TEXT);
CREATE TABLE clients(id TEXT PRIMARY KEY, firm_id TEXT, name TEXT);
CREATE TABLE memberships(user_id TEXT, matter_id TEXT, role TEXT, PRIMARY KEY(user_id, matter_id));
CREATE TABLE sessions(token_hash TEXT PRIMARY KEY, user_id TEXT, expires REAL);
CREATE TABLE documents(id TEXT PRIMARY KEY, matter_id TEXT, name TEXT, blob TEXT, folder_id TEXT, replaces TEXT);
CREATE TABLE drafts(doc_id TEXT PRIMARY KEY, version INTEGER, body BLOB);
CREATE TABLE revisions(doc_id TEXT, version INTEGER, body BLOB, user_id TEXT, at TEXT DEFAULT CURRENT_TIMESTAMP, note TEXT, parents TEXT, PRIMARY KEY(doc_id, version));
CREATE TABLE ai_requests(id INTEGER PRIMARY KEY, doc_id TEXT, key TEXT, matter_id TEXT, user_id TEXT, version INTEGER, attempt INTEGER, status TEXT, body BLOB, error TEXT DEFAULT '', outcome TEXT, applied INTEGER, feedback TEXT);
CREATE TABLE context(id INTEGER PRIMARY KEY, matter_id TEXT, body BLOB);
CREATE TABLE ai_services(matter_id TEXT, service TEXT, enabled INTEGER, PRIMARY KEY(matter_id, service));
CREATE TABLE branches(id TEXT PRIMARY KEY, doc_id TEXT, name TEXT);
CREATE TABLE reviews(id INTEGER PRIMARY KEY, doc_id TEXT, source TEXT, target TEXT, state TEXT, choices BLOB, merged TEXT);
CREATE TABLE approvals(review_id INTEGER, hash TEXT, source_rev TEXT, target_rev TEXT, user_id TEXT, at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE review_notes(review_id INTEGER, body BLOB);
CREATE TABLE saves(save_id TEXT, user_id TEXT, doc_id TEXT, body BLOB, PRIMARY KEY(save_id, user_id, doc_id));
CREATE TABLE comments(id INTEGER PRIMARY KEY, doc_id TEXT, block_id TEXT, version INTEGER, body BLOB, user_id TEXT, resolved INTEGER DEFAULT 0);
CREATE TABLE corrections(matter_id TEXT, field TEXT, value TEXT, user_id TEXT, at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE folders(id TEXT PRIMARY KEY, matter_id TEXT, parent_id TEXT, name TEXT);
CREATE TABLE invitations(token_hash TEXT PRIMARY KEY, matter_id TEXT, email TEXT, role TEXT, expires REAL, used INTEGER DEFAULT 0);
CREATE TABLE activity(at TEXT DEFAULT CURRENT_TIMESTAMP, user_id TEXT, matter_id TEXT, action TEXT);
"""

def connect():
    DATA.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DATA / "app.db", check_same_thread=False)
    con.row_factory = sqlite3.Row
    return con

def cipher():
    """The key lives in its own file, never in the database or the code."""
    path = DATA / "secret.key"
    if not path.exists():
        DATA.mkdir(parents=True, exist_ok=True)
        path.write_bytes(Fernet.generate_key())
    return Fernet(path.read_bytes())
