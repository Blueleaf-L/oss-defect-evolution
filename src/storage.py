"""把提交记录存入 SQLite；按需求把数据库表命名为 qwerty。"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from src.model import QwertyCommitRecord

TABLE_NAME = "qwerty"


def save_commits(db_path: str, records: list[QwertyCommitRecord]) -> int:
    """整表重建写入，返回写入行数。"""
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(db_path)
    try:
        cursor = connection.cursor()
        cursor.execute(f"DROP TABLE IF EXISTS {TABLE_NAME}")
        cursor.execute(
            f"""
            CREATE TABLE {TABLE_NAME} (
                repo TEXT NOT NULL,
                commit_hash TEXT NOT NULL,
                author TEXT NOT NULL,
                date TEXT NOT NULL,
                timestamp INTEGER NOT NULL,
                subject TEXT NOT NULL,
                is_fix INTEGER NOT NULL,
                code_files TEXT NOT NULL,
                PRIMARY KEY (repo, commit_hash)
            )
            """
        )
        rows = [
            (
                r.repo,
                r.commit_hash,
                r.author,
                r.date,
                r.timestamp,
                r.subject,
                1 if r.is_fix else 0,
                json.dumps(list(r.code_files), ensure_ascii=False),
            )
            for r in records
        ]
        cursor.executemany(
            f"INSERT INTO {TABLE_NAME} (repo, commit_hash, author, date, timestamp, subject, is_fix, code_files)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            rows,
        )
        connection.commit()
        return len(rows)
    finally:
        connection.close()
