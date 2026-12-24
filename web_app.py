"""Веб-приложение «Трекер приёма лекарств» (Flask).

Как это работает:
  - браузер отправляет запрос на адрес (например, /courses);
  - функция-маршрут (@app.route) вызывает бизнес-логику из app/logic.py;
  - результат показывается через HTML-шаблон из папки templates/.

Запуск:  python web_app.py   ->   http://127.0.0.1:5000
"""

import io
import os
import secrets
import tempfile
from datetime import date
from functools import wraps
from pathlib import Path

from flask import Flask, flash, redirect, render_template, request, send_file, session, url_for

from app.db import DEFAULT_DB_PATH, PROJECT_DIR, init_db
from app.logic import (
    MIN_PASSWORD_LENGTH,
    MIN_USERNAME_LENGTH,
    STATUS_LABELS,
    add_medication_course,
    delete_medication,
    export_logs_to_csv,
    filter_intake_logs,
    get_analytics_summary,
    get_medications,
    login_user,
    mark_intake_missed,
    mark_intake_pending,
    mark_intake_taken,
    register_user,
)


def load_secret_key():
    """Секретный ключ нужен Flask, чтобы подписывать сессию (так браузер «помнит» вход).

    Берём ключ из переменной окружения, а если её нет - создаём случайный
    и сохраняем в файл, чтобы вход не слетал при перезапуске сервера.
    """
    key = os.environ.get("FLASK_SECRET_KEY")
    if key:
        return key
    key_file = Path(PROJECT_DIR) / ".secret_key"
    if not key_file.exists():
        key_file.write_text(secrets.token_hex(32))
    return key_file.read_text().strip()


app = Flask(__name__)
app.secret_key = load_secret_key()
app.config["DB_PATH"] = DEFAULT_DB_PATH   # в тестах подменяется на временную базу
init_db(app.config["DB_PATH"])


def db_path():
    return app.config["DB_PATH"]


def login_required(view):
    """Декоратор: пускает на страницу только вошедших пользователей, остальных отправляет на вход."""
    @wraps(view)                      # сохраняет имя исходной функции (оно нужно Flask)
    def wrapper(*args, **kwargs):     # *args, **kwargs - любые аргументы, передаём их дальше
        if "user_id" not in session:
            return redirect(url_for("index"))
        return view(*args, **kwargs)
    return wrapper


def parse_number(text, field_name, as_int=False):
    """Переводит текст из формы в число. Если там не число - понятная ошибка."""
    try:
        text = text.strip().replace(",", ".")
        return int(text) if as_int else float(text)
    except ValueError:
        raise ValueError(f"поле «{field_name}» должно быть числом") from None


# ---------------------------------------------------------------------------
# Вход, регистрация, выход
# ---------------------------------------------------------------------------

@app.route("/register", methods=["POST"])
def register():
    """Регистрация: при успехе сразу выполняет вход."""
    username = request.form.get("username", "")
    password = request.form.get("password", "")
    try:
        user_id = register_user(username, password, db_path())
    except ValueError as error:
        flash(str(error), "error")
        return redirect(url_for("index"))

    session["user_id"] = user_id
    session["username"] = username.strip()
    flash("Аккаунт создан. Добро пожаловать!", "ok")
    return redirect(url_for("index"))


@app.route("/login", methods=["POST"])
def login():
    """Вход: запоминает пользователя в сессии."""
    username = request.form.get("username", "")
    password = request.form.get("password", "")
    user_id = login_user(username, password, db_path())
    if user_id is None:
        flash("Неверный логин или пароль. Проверьте раскладку и Caps Lock или создайте аккаунт ниже.", "error")
        return redirect(url_for("index"))

    session["user_id"] = user_id
    session["username"] = username.strip()
    return redirect(url_for("index"))


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("index"))


@app.route("/help")
def help_page():
    return render_template("help.html")


# ---------------------------------------------------------------------------
# Главная страница. Три вкладки = три бизнес-функции
# ---------------------------------------------------------------------------

@app.route("/")
def index():
    # Не вошли - показываем страницу входа
    if "user_id" not in session:
        return render_template(
            "auth.html", min_username=MIN_USERNAME_LENGTH, min_password=MIN_PASSWORD_LENGTH
        )

    user_id = session["user_id"]
    tab = request.args.get("tab", "logs")   # какая вкладка открыта: logs / courses / stats

    # Фильтры журнала приёмов (приходят из формы в адресной строке)
    search = request.args.get("search", "")
    status = request.args.get("status", "all")
    day = request.args.get("date", "")
    if request.args.get("today"):
        day = date.today().isoformat()

    return render_template(
        "dashboard.html",
        tab=tab,
        # то, что пользователь ввёл в форму курса перед ошибкой (чтобы не вводить заново)
        form=session.pop("course_form", {}),
        # вкладка 1: журнал приёмов с фильтрами
        logs=filter_intake_logs(user_id, search, status, day, db_path()),
        search=search,
        status=status,
        day=day,
        status_labels=STATUS_LABELS,
        # вкладка 2: курсы
        medications=get_medications(user_id, db_path()),
        today=date.today().isoformat(),
        # вкладка 3: аналитика (также нужна в шапке)
        stats=get_analytics_summary(user_id, db_path()),
    )


# ---------------------------------------------------------------------------
# Фича 1: курсы и отметка приёмов
# ---------------------------------------------------------------------------

@app.route("/courses", methods=["POST"])
@login_required
def create_course():
    form = request.form
    try:
        add_medication_course(
            user_id=session["user_id"],
            name=form.get("name", ""),
            dosage_amount=parse_number(form.get("dosage_amount", ""), "Доза"),
            dosage_unit=form.get("dosage_unit", ""),
            schedule_times_raw=form.get("schedule_times", ""),
            start_date_str=form.get("start_date", ""),
            days_count=parse_number(form.get("days_count", ""), "Дней курса", as_int=True),
            stock_quantity=parse_number(form.get("stock_quantity", ""), "Остаток"),
            db_path=db_path(),
        )
        flash("Курс добавлен, расписание приёмов сформировано.", "ok")
    except ValueError as error:
        flash(f"Ошибка: {error}", "error")
        session["course_form"] = form.to_dict()  # запоминаем введённое
    return redirect(url_for("index", tab="courses"))


@app.route("/courses/<int:course_id>/delete", methods=["POST"])
@login_required
def remove_course(course_id):
    if delete_medication(course_id, session["user_id"], db_path()):
        flash("Курс удалён.", "ok")
    return redirect(url_for("index", tab="courses"))


@app.route("/logs/<int:log_id>/take", methods=["POST"])
@login_required
def take_log(log_id):
    try:
        result = mark_intake_taken(log_id, session["user_id"], db_path())
        message = f"Приём отмечен. Остаток «{result['med_name']}»: {result['new_stock']} {result['unit']}."
        if result["low_stock"]:
            flash(message + " Внимание: лекарство заканчивается!", "warn")
        else:
            flash(message, "ok")
    except ValueError as error:
        flash(f"Ошибка: {error}", "error")
    # referrer - страница, с которой нажали кнопку: возвращаемся туда и фильтры не теряются
    return redirect(request.referrer or url_for("index"))


@app.route("/logs/<int:log_id>/miss", methods=["POST"])
@login_required
def miss_log(log_id):
    try:
        mark_intake_missed(log_id, session["user_id"], db_path())
        flash("Приём отмечен как пропущенный.", "ok")
    except ValueError as error:
        flash(f"Ошибка: {error}", "error")
    return redirect(request.referrer or url_for("index"))


@app.route("/logs/<int:log_id>/undo", methods=["POST"])
@login_required
def undo_log(log_id):
    try:
        mark_intake_pending(log_id, session["user_id"], db_path())
        flash("Отметка отменена: приём снова ожидает.", "ok")
    except ValueError as error:
        flash(f"Ошибка: {error}", "error")
    return redirect(request.referrer or url_for("index"))


# ---------------------------------------------------------------------------
# Фича 3: экспорт отчёта в CSV
# ---------------------------------------------------------------------------

@app.route("/export")
@login_required
def export_csv():
    # Файл собираем во временной папке и сразу отдаём браузеру на скачивание
    with tempfile.TemporaryDirectory() as folder:
        csv_path = Path(folder) / "report.csv"
        export_logs_to_csv(session["user_id"], csv_path, db_path())
        data = csv_path.read_bytes()
    return send_file(
        io.BytesIO(data),
        mimetype="text/csv",
        as_attachment=True,
        download_name="med_tracker_report.csv",
    )


if __name__ == "__main__":
    # host 127.0.0.1 = приложение доступно только на этом компьютере
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", 5000)), debug=False)
