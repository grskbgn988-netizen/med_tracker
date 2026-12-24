"""Тесты веб-страниц: имитируем браузер и проверяем, что приложение отвечает правильно.

Каждый тест работает с отдельной временной базой.
Запуск из корня проекта:  python -m unittest tests.test_web -v
"""

import tempfile
import unittest
from pathlib import Path

import web_app
from app.db import init_db


class WebTestCase(unittest.TestCase):
    """Общая подготовка и помощники для тестов веб-страниц."""

    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        web_app.app.config["DB_PATH"] = str(Path(self.tmp_dir.name) / "web_test.db")
        web_app.app.config["TESTING"] = True
        init_db(web_app.app.config["DB_PATH"])
        self.client = web_app.app.test_client()  # «виртуальный браузер»

    def tearDown(self):
        self.tmp_dir.cleanup()

    # --- помощники ---
    def post(self, url, **data):
        return self.client.post(url, data=data, follow_redirects=True).get_data(as_text=True)

    def register(self, username="anna", password="secret1"):
        return self.post("/register", username=username, password=password)

    def add_course(self, **overrides):
        data = dict(name="Витамин D", dosage_amount="1", dosage_unit="капс.", schedule_times="09:00",
                    start_date="2026-12-10", days_count="2", stock_quantity="5")
        data.update(overrides)
        return self.post("/courses", **data)


class TestWebApp(WebTestCase):
    # --- тесты ---
    def test_login_page_shown_to_guest(self):
        html = self.client.get("/").get_data(as_text=True)
        self.assertIn("Войти", html)
        self.assertIn("Создать аккаунт", html)

    def test_register_logs_user_in(self):
        html = self.register()
        self.assertIn("Аккаунт создан", html)
        self.assertIn("Пользователь: anna", html)

    def test_register_errors_are_shown(self):
        self.assertIn("не короче 3", self.register(username="ab"))
        self.assertIn("не короче 6", self.register(username="anna", password="123"))
        self.register()
        self.client.get("/logout")
        self.assertIn("уже занят", self.register())

    def test_login_wrong_and_correct_password(self):
        self.register()
        self.client.get("/logout")
        self.assertIn("Неверный логин или пароль", self.post("/login", username="anna", password="wrong"))
        self.assertIn("Пользователь: anna", self.post("/login", username="anna", password="secret1"))

    def test_logout_returns_to_login_page(self):
        self.register()
        self.client.get("/logout")
        self.assertIn("Войти", self.client.get("/").get_data(as_text=True))

    def test_protected_pages_redirect_guest_to_login(self):
        for url in ("/export",):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 302)
        response = self.client.post("/courses", data={})
        self.assertEqual(response.status_code, 302)

    def test_add_course_shows_schedule(self):
        self.register()
        self.assertIn("Курс добавлен", self.add_course())
        html = self.client.get("/?tab=logs").get_data(as_text=True)
        self.assertIn("Витамин D", html)
        self.assertEqual(html.count("✓ Принято"), 2)  # 2 дня × 1 приём

    def test_add_course_with_letters_in_number_shows_error(self):
        self.register()
        self.assertIn("должно быть числом", self.add_course(dosage_amount="abc"))

    def test_take_intake_twice_shows_error_not_crash(self):
        self.register()
        self.add_course()
        self.assertIn("Приём отмечен", self.post("/logs/1/take"))
        self.assertIn("уже отмечен", self.post("/logs/1/take"))  # раньше это ломало сервер

    def test_filters_and_empty_state(self):
        self.register()
        self.add_course()
        found = self.client.get("/?tab=logs&search=витамин").get_data(as_text=True)
        self.assertIn("Витамин D", found)
        empty = self.client.get("/?tab=logs&search=аспирин").get_data(as_text=True)
        self.assertIn("Ничего не найдено", empty)

    def test_stats_page_and_csv_export(self):
        self.register()
        self.add_course()
        self.post("/logs/1/take")
        stats = self.client.get("/?tab=stats").get_data(as_text=True)
        self.assertIn("Соблюдение курса", stats)
        response = self.client.get("/export")
        self.assertEqual(response.status_code, 200)
        self.assertIn("Витамин D".encode("utf-8"), response.data)

    def test_delete_button_asks_confirmation(self):
        self.register()
        self.add_course()
        html = self.client.get("/?tab=courses").get_data(as_text=True)
        self.assertIn("return confirm(", html)

    def test_statuses_have_own_colors(self):
        self.register()
        self.add_course()
        self.post("/logs/1/take")
        self.post("/logs/2/miss")
        html = self.client.get("/?tab=logs").get_data(as_text=True)
        self.assertIn("badge-taken", html)
        self.assertIn("badge-missed", html)

    def test_page_is_adapted_for_phones(self):
        self.assertIn('name="viewport"', self.client.get("/").get_data(as_text=True))

    def test_help_page_available(self):
        self.assertIn("Как пользоваться", self.client.get("/help").get_data(as_text=True))

    def test_user_cannot_mark_other_users_intake(self):
        self.register("anna", "secret1")
        self.add_course()
        self.client.get("/logout")
        self.register("boris", "secret2")
        self.assertIn("не найдена", self.post("/logs/1/take"))


if __name__ == "__main__":
    unittest.main()
