"""Buổi 10. Một hàng SQLite lưu trọn một lượt hỏi và đáp của một phiên."""

import json
import sqlite3
from contextlib import closing, nullcontext
from pathlib import Path


class Memory:
    def __init__(self, path):
        """Tạo file và bảng lần đầu. Mở lại cùng đường dẫn sẽ giữ lịch sử cũ."""
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS chat_turns (
                    id INTEGER PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    question TEXT NOT NULL,
                    standalone TEXT NOT NULL,
                    answer TEXT NOT NULL,
                    sources TEXT NOT NULL,
                    route TEXT NOT NULL,
                    created_utc TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE INDEX IF NOT EXISTS chat_session_turn ON chat_turns(session_id, id);
            """)

    def history(self, session, limit=20):
        """Đọc N lượt mới nhất rồi đảo lại để người đọc thấy thứ tự cũ đến mới."""
        if not session.strip() or limit < 1:
            raise ValueError("Cần tên phiên và giới hạn dương.")
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            # Dấu ? truyền dữ liệu riêng với SQL, kể cả khi tên phiên chứa dấu nháy.
            rows = db.execute("""
                SELECT * FROM chat_turns WHERE session_id=? ORDER BY id DESC LIMIT ?
            """, (session, limit)).fetchall()
        return [{**row, "sources": json.loads(row["sources"])} for row in reversed(rows)]

    def append(self, session, question, standalone, result, route, previous_id, *, connection=None):
        """Chỉ ghi sau khi RAG thành công. Tránh ghi đè ngữ cảnh khi hai terminal cùng hỏi."""
        # Nếu agent đã mở giao dịch, để agent quyết định lúc commit cả đơn lẫn lịch sử.
        manager = closing(sqlite3.connect(self.path)) if connection is None else nullcontext(connection)
        with manager as db, (db if connection is None else nullcontext()):
            # Chỉ khóa lúc ghi, không giữ khóa trong lúc chờ LLM sinh văn bản.
            if connection is None:
                db.execute("BEGIN IMMEDIATE")
            current = db.execute("SELECT MAX(id) FROM chat_turns WHERE session_id=?", (session,)).fetchone()[0]
            if current != previous_id:
                raise RuntimeError("Phiên vừa có lượt mới. Hãy gửi lại câu hỏi để dùng đúng ngữ cảnh.")
            cursor = db.execute("""
                INSERT INTO chat_turns(session_id, question, standalone, answer, sources, route)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (session, question, standalone, result["answer"],
                  json.dumps(result["sources"], ensure_ascii=False), route))
            return cursor.lastrowid
