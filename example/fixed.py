import sqlite3
from contextlib import closing


def init(path):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE accounts(phone TEXT PRIMARY KEY)")
        db.execute("CREATE TABLE events(phone TEXT UNIQUE)")


def register(path, phone, verified):
    key = phone.replace(" ", "").replace("-", "")
    if not verified or not key:
        return False
    with closing(sqlite3.connect(path)) as db, db:
        row = db.execute(
            "INSERT INTO accounts VALUES (?) ON CONFLICT(phone) DO NOTHING", (key,)
        )
        if not row.rowcount:
            return False
        db.execute("INSERT INTO events VALUES (?)", (key,))
        return True
