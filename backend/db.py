"""Database tables and file encryption."""
import os, sqlite3
from pathlib import Path
from cryptography.fernet import Fernet

DATA = Path(os.getenv("DATA_DIR", Path(__file__).parent / "data"))

SCHEMA = """
CREATE TABLE users(id TEXT PRIMARY KEY, firm_id TEXT, name TEXT, email TEXT UNIQUE, salt BLOB, pw BLOB);
CREATE TABLE matters(id TEXT PRIMARY KEY, firm_id TEXT, name TEXT);
CREATE TABLE memberships(user_id TEXT, matter_id TEXT, role TEXT, PRIMARY KEY(user_id, matter_id));
CREATE TABLE sessions(token_hash TEXT PRIMARY KEY, user_id TEXT, expires REAL);
CREATE TABLE documents(id TEXT PRIMARY KEY, matter_id TEXT, name TEXT, blob TEXT, folder_id TEXT);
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
