import os
import sqlite3
from pathlib import Path

DATA = Path(os.environ.get("READER_DATA", "data")).resolve()
DATA.mkdir(parents=True, exist_ok=True)


def connect():
    db = sqlite3.connect(DATA / "reader.sqlite3", timeout=30)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db


def init():
    with connect() as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript('''
        CREATE TABLE IF NOT EXISTS documents (
          id TEXT PRIMARY KEY, title TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'queued',
          total_pages INTEGER NOT NULL DEFAULT 0, processed_pages INTEGER NOT NULL DEFAULT 0,
          last_page INTEGER NOT NULL DEFAULT 1, direction TEXT NOT NULL DEFAULT 'rtl',
          error TEXT, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
          updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS pages (
          document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
          number INTEGER NOT NULL, width INTEGER NOT NULL, height INTEGER NOT NULL,
          regions TEXT NOT NULL DEFAULT '[]', method TEXT NOT NULL, warning TEXT,
          PRIMARY KEY(document_id, number));
        CREATE TABLE IF NOT EXISTS ocr_jobs (
          id TEXT PRIMARY KEY, document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
          number INTEGER NOT NULL, area TEXT, status TEXT NOT NULL DEFAULT 'queued', error TEXT,
          created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS vocabulary (
          id INTEGER PRIMARY KEY, chinese TEXT NOT NULL, pinyin TEXT NOT NULL,
          definition TEXT NOT NULL, sentence TEXT NOT NULL DEFAULT '',
          document_id TEXT REFERENCES documents(id) ON DELETE SET NULL,
          source_title TEXT NOT NULL DEFAULT '', page INTEGER,
          created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
          UNIQUE(chinese, pinyin));
        CREATE TABLE IF NOT EXISTS dictionary (
          simplified TEXT NOT NULL, traditional TEXT NOT NULL, pinyin TEXT NOT NULL,
          definition TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS dictionary_term ON dictionary(simplified);
        ''')
