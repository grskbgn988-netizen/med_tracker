# Трекер приёма лекарств (веб-приложение)

Лабораторная работа №2. Стек: Python, Flask, SQLite, HTML/CSS.
Возможности: регистрация и вход, курсы лекарств с автоматическим расписанием, отметка приёмов,
поиск и фильтры, аналитика соблюдения, экспорт в CSV, справка.

## Запуск на своём компьютере

```bash
pip install -r requirements.txt
python web_app.py
```

Откройте в браузере: **http://127.0.0.1:5000**

## Тесты

Тесты лежат отдельно в папке `tests/` и работают на временной базе (рабочая `med_tracker.db` не затрагивается).

```bash
python -m unittest discover -s tests -t . -v      # все тесты
python -m unittest tests.test_unit -v             # unit-тесты (без БД)
python -m unittest tests.test_integration -v      # интеграционные (с БД)
python -m unittest tests.test_web -v              # веб-страницы
python -m unittest tests.test_quality -v          # сквозной и нефункциональные
```

Список тест-кейсов: `docs/TEST_CASES.md`.

## Размещение в интернете (PythonAnywhere)

1. Зарегистрировать бесплатный аккаунт Beginner на pythonanywhere.com.
2. **Consoles → Bash** (вместо ВАШ_GITHUB подставить свой логин):
   ```bash
   git clone https://github.com/ВАШ_GITHUB/med_tracker.git
   pip install --user -r med_tracker/requirements.txt
   ```
3. **Web → Add a new web app → Manual configuration** → Python 3.10 или новее.
4. В поле **Source code** указать `/home/ВАШ_ЛОГИН/med_tracker`.
5. Открыть **WSGI configuration file**, заменить всё содержимое на:
   ```python
   import sys
   sys.path.insert(0, "/home/ВАШ_ЛОГИН/med_tracker")
   from web_app import app as application
   ```
6. Нажать **Reload**. Адрес сайта: `https://ВАШ_ЛОГИН.pythonanywhere.com`.

Бесплатный сайт действует один месяц, срок продлевается кнопкой на вкладке **Web**.

## Структура проекта

- `web_app.py`: маршруты Flask (что происходит при открытии страниц и нажатии кнопок)
- `app/logic.py`: бизнес-логика (проверки, расчёты, функции работы с базой)
- `app/db.py`: подключение к SQLite и создание таблиц
- `templates/`: HTML-страницы, `static/style.css`: оформление
- `tests/`: unit-, интеграционные и веб-тесты

Соглашения по коду: snake_case для функций и переменных, ЗАГЛАВНЫЕ буквы для констант, комментарии на русском.
