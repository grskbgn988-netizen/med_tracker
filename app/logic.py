"""Бизнес-логика приложения «Трекер приёма лекарств».

Файл состоит из двух частей:
  1. «Чистые» функции - только считают и проверяют, с базой не работают.
     Их проверяют unit-тесты.
  2. Функции с базой данных - регистрация, вход, курсы, приёмы, аналитика.
     Их проверяют интеграционные тесты.

Стиль кода: имена функций и переменных в snake_case, константы ЗАГЛАВНЫМИ буквами.
"""

import csv
import math
import sqlite3
from datetime import date, datetime, timedelta

from werkzeug.security import check_password_hash, generate_password_hash

from app.db import DEFAULT_DB_PATH, db_session

MIN_USERNAME_LENGTH = 3     # минимальная длина логина
MIN_PASSWORD_LENGTH = 6     # минимальная длина пароля
MAX_COURSE_DAYS = 365       # максимальная длительность курса
MAX_USERNAME_LENGTH = 50    # как VARCHAR(50) в таблице users
MAX_NAME_LENGTH = 100       # как VARCHAR(100) в таблице medications

# Названия статусов приёма (в базе хранятся английские слова, пользователю показываем русские)
STATUS_LABELS = {"pending": "Ожидает", "taken": "Принято", "missed": "Пропущено"}


# ===========================================================================
# ЧАСТЬ 1. Чистые функции (без базы данных)
# ===========================================================================

def hash_password(password):
    """Превращает пароль в хеш. Сам пароль в базе не хранится."""
    return generate_password_hash(password)


def verify_password(password, password_hash):
    """Проверяет, подходит ли введённый пароль к сохранённому хешу."""
    return check_password_hash(password_hash, password)


def validate_credentials(username, password):
    """Проверяет логин и пароль при регистрации. Возвращает логин без лишних пробелов."""
    username = username.strip()
    if len(username) < MIN_USERNAME_LENGTH:
        raise ValueError(f"Логин должен быть не короче {MIN_USERNAME_LENGTH} символов")
    if len(username) > MAX_USERNAME_LENGTH:
        raise ValueError(f"Логин должен быть не длиннее {MAX_USERNAME_LENGTH} символов")
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"Пароль должен быть не короче {MIN_PASSWORD_LENGTH} символов")
    return username


def parse_schedule_times(raw_times):
    """Превращает строку "21:00, 09:00" в список ["09:00", "21:00"] (по порядку, без повторов)."""
    parts = [part.strip() for part in raw_times.split(",") if part.strip()]
    if not parts:
        raise ValueError("Укажите хотя бы одно время приёма, например: 09:00, 21:00")

    times = set()  # set убирает повторы
    for part in parts:
        try:
            times.add(datetime.strptime(part, "%H:%M").strftime("%H:%M"))
        except ValueError:
            raise ValueError(f"Неверное время «{part}». Используйте формат ЧЧ:ММ, например 09:00") from None
    return sorted(times)


def parse_start_date(raw_date):
    """Превращает строку "2026-12-31" в дату."""
    try:
        return date.fromisoformat(raw_date.strip())
    except ValueError:
        raise ValueError("Дата начала должна быть в формате ГГГГ-ММ-ДД, например 2026-12-31") from None


def validate_course_input(name, dosage_amount, dosage_unit, days_count, stock_quantity, low_stock_threshold):
    """Проверяет данные курса. Возвращает очищенные название и единицу измерения."""
    # float("nan") и float("inf") тоже превращаются в числа, поэтому отсекаем их отдельно
    for number in (dosage_amount, stock_quantity, low_stock_threshold):
        if not math.isfinite(number):
            raise ValueError("Введите обычное число, например 1 или 0.5")

    name = name.strip()
    dosage_unit = dosage_unit.strip() or "шт."
    if not name:
        raise ValueError("Введите название препарата")
    if len(name) > MAX_NAME_LENGTH:
        raise ValueError(f"Название должно быть не длиннее {MAX_NAME_LENGTH} символов")
    if dosage_amount <= 0:
        raise ValueError("Дозировка должна быть больше 0")
    if days_count <= 0:
        raise ValueError("Длительность курса должна быть больше 0 дней")
    if days_count > MAX_COURSE_DAYS:
        raise ValueError(f"Длительность курса не может превышать {MAX_COURSE_DAYS} дней")
    if stock_quantity < 0:
        raise ValueError("Остаток в упаковке не может быть отрицательным")
    if low_stock_threshold < 0:
        raise ValueError("Порог остатка не может быть отрицательным")
    return name, dosage_unit


def build_schedule(start_date, days_count, times):
    """Составляет расписание: список пар (дата, время) на каждый день курса.

    Пример: старт 2026-12-10, 2 дня, времена ["09:00", "21:00"] даст 4 приёма.
    """
    schedule = []
    for day_number in range(days_count):
        day = (start_date + timedelta(days=day_number)).isoformat()
        for time_value in times:
            schedule.append((day, time_value))
    return schedule


def stock_after_intake(stock, dose):
    """Остаток после приёма одной дозы (меньше нуля не бывает)."""
    return max(0.0, round(stock - dose, 2))


def stock_after_undo(stock, deducted):
    """Остаток, если приём отменили (списанное возвращается в упаковку)."""
    return round(stock + deducted, 2)


def adherence_percent(taken_count, total_count):
    """Процент принятых приёмов от всех запланированных."""
    if total_count == 0:
        return 0.0
    return round(taken_count / total_count * 100, 1)


def is_low_stock(stock, threshold):
    """True, если лекарство заканчивается (остаток не больше порога)."""
    return stock <= threshold


# ===========================================================================
# ЧАСТЬ 2. Функции, которые работают с базой данных
# ===========================================================================

# --- Регистрация и вход ---

def register_user(username, password, db_path=DEFAULT_DB_PATH):
    """Создаёт пользователя и возвращает его id.

    Если логин или пароль не подходят, или логин занят - вызывает ValueError.
    """
    username = validate_credentials(username, password)
    # "?" в запросе - место для значения. Значения передаются отдельно: это защита от SQL-инъекций
    created_at = datetime.now().isoformat(timespec="seconds")
    try:
        with db_session(db_path) as conn:
            cursor = conn.execute(
                "INSERT INTO users (username, password_hash, created_at) VALUES (?, ?, ?)",
                (username, hash_password(password), created_at),
            )
            return cursor.lastrowid  # id только что добавленной строки
    except sqlite3.IntegrityError:  # сработало условие UNIQUE: такой логин уже есть
        raise ValueError("Такой логин уже занят") from None


def login_user(username, password, db_path=DEFAULT_DB_PATH):
    """Проверяет логин и пароль. Возвращает id пользователя или None, если не подошло."""
    username = username.strip()
    if not username or not password:
        return None
    with db_session(db_path) as conn:
        user = conn.execute(
            "SELECT id, password_hash FROM users WHERE username = ?", (username,)
        ).fetchone()
    if user is None or not verify_password(password, user["password_hash"]):
        return None
    return user["id"]


# --- ФИЧА 1. Курсы лекарств и отметка приёмов ---

def add_medication_course(user_id, name, dosage_amount, dosage_unit, schedule_times_raw,
                          start_date_str, days_count, stock_quantity,
                          low_stock_threshold=3.0, db_path=DEFAULT_DB_PATH):
    """Создаёт курс и сразу формирует расписание приёмов. Возвращает id курса."""
    # 1. Проверяем и разбираем введённые данные
    name, dosage_unit = validate_course_input(
        name, dosage_amount, dosage_unit, days_count, stock_quantity, low_stock_threshold
    )
    times = parse_schedule_times(schedule_times_raw)
    start_date = parse_start_date(start_date_str)
    end_date = start_date + timedelta(days=days_count - 1)
    schedule = build_schedule(start_date, days_count, times)

    # 2. Записываем курс и все приёмы в базу одной транзакцией
    with db_session(db_path) as conn:
        cursor = conn.execute(
            """INSERT INTO medications (user_id, name, dosage_amount, dosage_unit, schedule_times,
                                        start_date, end_date, stock_quantity, low_stock_threshold)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (user_id, name, dosage_amount, dosage_unit, ", ".join(times),
             start_date.isoformat(), end_date.isoformat(), stock_quantity, low_stock_threshold),
        )
        medication_id = cursor.lastrowid
        # executemany выполняет один запрос много раз: по разу на каждый приём из расписания
        conn.executemany(
            """INSERT INTO intake_logs (medication_id, user_id, scheduled_date, scheduled_time)
               VALUES (?, ?, ?, ?)""",
            [(medication_id, user_id, day, time_value) for day, time_value in schedule],
        )
        return medication_id


def get_medications(user_id, db_path=DEFAULT_DB_PATH):
    """Все курсы пользователя (новые сверху)."""
    with db_session(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM medications WHERE user_id = ? ORDER BY id DESC", (user_id,)
        ).fetchall()

    medications = []
    for row in rows:
        medication = dict(row)  # строка базы -> обычный словарь
        # Признак "заканчивается" считаем здесь, чтобы правило было записано в одном месте
        medication["is_low"] = is_low_stock(medication["stock_quantity"], medication["low_stock_threshold"])
        medications.append(medication)
    return medications


def delete_medication(medication_id, user_id, db_path=DEFAULT_DB_PATH):
    """Удаляет курс вместе со всеми его приёмами. Возвращает True, если курс был найден."""
    with db_session(db_path) as conn:
        cursor = conn.execute(
            "DELETE FROM medications WHERE id = ? AND user_id = ?", (medication_id, user_id)
        )
        return cursor.rowcount > 0


def _get_log(conn, log_id, user_id):
    """Находит приём по id. Приёмы других пользователей не находятся."""
    log = conn.execute(
        "SELECT * FROM intake_logs WHERE id = ? AND user_id = ?", (log_id, user_id)
    ).fetchone()
    if log is None:
        raise ValueError("Запись приёма не найдена")
    return log


def _get_medication(conn, medication_id):
    """Находит курс по id."""
    return conn.execute("SELECT * FROM medications WHERE id = ?", (medication_id,)).fetchone()


def mark_intake_taken(log_id, user_id, db_path=DEFAULT_DB_PATH):
    """Отмечает приём как выполненный и списывает дозу с остатка."""
    with db_session(db_path) as conn:
        log = _get_log(conn, log_id, user_id)
        if log["status"] == "taken":
            raise ValueError("Этот приём уже отмечен как выполненный. Чтобы исправить, нажмите «Отменить»")
        medication = _get_medication(conn, log["medication_id"])

        new_stock = stock_after_intake(medication["stock_quantity"], medication["dosage_amount"])
        now = datetime.now().isoformat(timespec="seconds")
        # Запоминаем, сколько реально списали: в упаковке могло быть меньше полной дозы
        deducted = round(medication["stock_quantity"] - new_stock, 2)
        conn.execute(
            "UPDATE intake_logs SET status = 'taken', taken_at = ?, deducted_amount = ? WHERE id = ?",
            (now, deducted, log_id),
        )
        conn.execute("UPDATE medications SET stock_quantity = ? WHERE id = ?", (new_stock, medication["id"]))

        return {
            "med_name": medication["name"],
            "new_stock": new_stock,
            "unit": medication["dosage_unit"],
            "low_stock": is_low_stock(new_stock, medication["low_stock_threshold"]),
        }


def mark_intake_missed(log_id, user_id, db_path=DEFAULT_DB_PATH):
    """Отмечает приём как пропущенный. Если он был «принят», доза возвращается в остаток."""
    with db_session(db_path) as conn:
        log = _get_log(conn, log_id, user_id)
        if log["status"] == "missed":
            raise ValueError("Этот приём уже отмечен как пропущенный")

        if log["status"] == "taken":
            medication = _get_medication(conn, log["medication_id"])
            # Возвращаем ровно столько, сколько списали, а не всю дозу
            restored = stock_after_undo(medication["stock_quantity"], log["deducted_amount"])
            conn.execute("UPDATE medications SET stock_quantity = ? WHERE id = ?", (restored, medication["id"]))

        conn.execute(
            "UPDATE intake_logs SET status = 'missed', taken_at = NULL, deducted_amount = 0 WHERE id = ?",
            (log_id,),
        )


def mark_intake_pending(log_id, user_id, db_path=DEFAULT_DB_PATH):
    """Отменяет отметку: приём снова «Ожидает» (эвристика «Контроль и свобода»)."""
    with db_session(db_path) as conn:
        log = _get_log(conn, log_id, user_id)
        if log["status"] == "pending":
            raise ValueError("Этот приём ещё не отмечен, отменять нечего")

        if log["status"] == "taken":
            medication = _get_medication(conn, log["medication_id"])
            # Возвращаем в упаковку ровно то, что списали
            restored = stock_after_undo(medication["stock_quantity"], log["deducted_amount"])
            conn.execute("UPDATE medications SET stock_quantity = ? WHERE id = ?", (restored, medication["id"]))

        conn.execute(
            "UPDATE intake_logs SET status = 'pending', taken_at = NULL, deducted_amount = 0 WHERE id = ?",
            (log_id,),
        )


# --- ФИЧА 2. Поиск и фильтрация журнала приёмов ---

def filter_intake_logs(user_id, search_query="", status="all", target_date="", db_path=DEFAULT_DB_PATH):
    """Возвращает приёмы пользователя. Можно отфильтровать по названию, статусу и дате."""
    sql = """
        SELECT l.id, l.scheduled_date, l.scheduled_time, l.status, l.taken_at,
               m.name AS med_name, m.dosage_amount, m.dosage_unit
        FROM intake_logs l
        JOIN medications m ON m.id = l.medication_id
        WHERE l.user_id = ?
    """
    params = [user_id]  # значения для знаков "?", в том же порядке

    # Добавляем условия только для тех фильтров, которые пользователь заполнил

    if status != "all":
        sql += " AND l.status = ?"
        params.append(status)
    if target_date.strip():
        sql += " AND l.scheduled_date = ?"
        params.append(target_date.strip())
    sql += " ORDER BY l.scheduled_date, l.scheduled_time, l.id"

    with db_session(db_path) as conn:
        logs = [dict(row) for row in conn.execute(sql, params).fetchall()]

    # Поиск по названию делаем в Python, потому что SQLite не умеет lower() для русских букв
    query = search_query.strip().lower()
    if query:
        logs = [log for log in logs if query in log["med_name"].lower()]
    return logs


# --- ФИЧА 3. Аналитика и экспорт отчёта ---

def get_analytics_summary(user_id, db_path=DEFAULT_DB_PATH):
    """Сводка: сколько приёмов принято/пропущено/ожидает, процент соблюдения, что заканчивается."""
    logs = filter_intake_logs(user_id, db_path=db_path)
    # Считаем, сколько приёмов в каждом статусе
    counts = {"pending": 0, "taken": 0, "missed": 0}
    for log in logs:
        counts[log["status"]] += 1

    low_stock_meds = []
    for medication in get_medications(user_id, db_path):
        if medication["is_low"]:
            low_stock_meds.append(medication)

    return {
        "total": len(logs),
        "taken": counts["taken"],
        "missed": counts["missed"],
        "pending": counts["pending"],
        "adherence_percent": adherence_percent(counts["taken"], len(logs)),
        "low_stock_meds": low_stock_meds,
    }


def export_logs_to_csv(user_id, output_path, db_path=DEFAULT_DB_PATH):
    """Сохраняет журнал приёмов в CSV-файл (его можно открыть в Excel)."""
    logs = filter_intake_logs(user_id, db_path=db_path)
    # utf-8-sig, чтобы Excel правильно показал русские буквы
    with open(output_path, "w", newline="", encoding="utf-8-sig") as file:
        writer = csv.writer(file, delimiter=";")
        writer.writerow(["Дата", "Время", "Препарат", "Дозировка", "Статус", "Время отметки"])
        for log in logs:
            writer.writerow([
                log["scheduled_date"],
                log["scheduled_time"],
                log["med_name"],
                f"{log['dosage_amount']} {log['dosage_unit']}",
                STATUS_LABELS[log["status"]],
                log["taken_at"] or "",
            ])
    return output_path
