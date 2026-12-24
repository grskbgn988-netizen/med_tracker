"""База данных: подключение к SQLite и создание таблиц.

В базе три таблицы:
  users       - пользователи (логин и хеш пароля)
  medications - курсы лекарств (название, доза, расписание, остаток)
  intake_logs - журнал приёмов (каждая запись = один приём в конкретную дату и время)
"""

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

# Файл базы лежит в папке проекта. Путь можно поменять переменной окружения MED_DB_PATH.
PROJECT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = os.environ.get("MED_DB_PATH") or str(PROJECT_DIR / "med_tracker.db")


@contextmanager
def db_session(db_path=DEFAULT_DB_PATH):
    """Открывает базу, отдаёт соединение и сам всё завершает.

    Всё, что внутри блока `with`, выполняется как одна транзакция:
    если ошибки не было - данные сохраняются (commit),
    если была - всё откатывается (rollback). В конце соединение закрывается.
    """
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row            # к столбцам можно обращаться по имени: row["name"]
    conn.execute("PRAGMA foreign_keys = ON")  # включаем связи между таблицами (каскадное удаление)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path=DEFAULT_DB_PATH):
    """Создаёт таблицы, если их ещё нет."""
    with db_session(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                username      VARCHAR(50) NOT NULL UNIQUE COLLATE NOCASE,  -- NOCASE: Anna и anna это один логин
                password_hash VARCHAR(255) NOT NULL,
                created_at    TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS medications (
                id                  INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id             INTEGER NOT NULL,
                name                VARCHAR(100) NOT NULL,
                dosage_amount       REAL NOT NULL CHECK (dosage_amount > 0),       -- доза за один приём
                dosage_unit         VARCHAR(20) NOT NULL,       -- табл., мл, капс. ...
                schedule_times      TEXT NOT NULL,       -- время приёмов, например "09:00, 21:00"
                start_date          DATE NOT NULL,
                end_date            DATE NOT NULL,
                stock_quantity      REAL NOT NULL CHECK (stock_quantity >= 0),       -- сколько осталось в упаковке
                low_stock_threshold REAL NOT NULL DEFAULT 3.0,
                FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS intake_logs (
                id             INTEGER PRIMARY KEY AUTOINCREMENT,
                medication_id  INTEGER NOT NULL,
                user_id        INTEGER NOT NULL,
                scheduled_date DATE NOT NULL,
                scheduled_time VARCHAR(5) NOT NULL,
                status         VARCHAR(10) NOT NULL DEFAULT 'pending'
                               CHECK (status IN ('pending', 'taken', 'missed')),
                taken_at       TEXT,
                deducted_amount REAL NOT NULL DEFAULT 0,  -- сколько списали из упаковки
                FOREIGN KEY (medication_id) REFERENCES medications (id) ON DELETE CASCADE,
                FOREIGN KEY (user_id)       REFERENCES users (id)       ON DELETE CASCADE
            );
            """
        )
