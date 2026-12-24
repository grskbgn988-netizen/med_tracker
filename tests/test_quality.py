"""Тесты по видам из лекции о качестве ПО: сквозной, негативный и нефункциональные."""

import unittest

import web_app
from app.db import db_session
from app.logic import get_medications, login_user, register_user
from tests.test_web import WebTestCase


class EndToEndTest(WebTestCase):
    """Сквозной тест: весь путь пользователя от регистрации до отчёта."""

    def test_full_user_scenario(self):
        self.register()
        self.add_course()
        self.post("/logs/1/take")
        self.post("/logs/1/undo")
        self.post("/logs/1/take")
        report = self.client.get("/export").get_data(as_text=True)
        self.assertIn("Принято", report)

    def test_undo_without_mark_shows_error(self):
        self.register()
        self.add_course()
        self.assertIn("отменять нечего", self.post("/logs/1/undo"))

    def test_form_keeps_values_after_error(self):
        self.register()
        html = self.add_course(name="Омега", schedule_times="25:00")
        self.assertIn('value="Омега"', html)


class NonFunctionalTest(WebTestCase):
    """Нефункциональные тесты: безопасность, нагрузка, отказоустойчивость."""

    def test_sql_injection_does_not_log_in(self):
        register_user("anna", "secret1", web_app.app.config["DB_PATH"])
        self.assertIsNone(login_user("anna' OR '1'='1", "secret1", web_app.app.config["DB_PATH"]))

    def test_hundred_requests_in_a_row(self):
        self.register()
        for _ in range(100):
            self.assertEqual(self.client.get("/").status_code, 200)

    def test_failed_transaction_is_rolled_back(self):
        database = web_app.app.config["DB_PATH"]
        user_id = register_user("anna", "secret1", database)
        with self.assertRaises(RuntimeError):
            with db_session(database) as conn:
                conn.execute(
                    "INSERT INTO medications (user_id, name, dosage_amount, dosage_unit, schedule_times,"
                    " start_date, end_date, stock_quantity) VALUES (?, 'X', 1, 'шт.', '09:00',"
                    " '2026-12-01', '2026-12-01', 1)",
                    (user_id,),
                )
                raise RuntimeError("сбой посередине операции")
        self.assertEqual(get_medications(user_id, database), [])


if __name__ == "__main__":
    unittest.main()
