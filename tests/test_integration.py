"""Интеграционные тесты: код + настоящая БД SQLite.

Для каждого теста создаётся отдельная временная база (она не пересекается
с рабочей med_tracker.db) и удаляется после теста.

Запуск из корня проекта:  python -m unittest tests.test_integration -v
"""

import tempfile
import unittest
from pathlib import Path

from app.db import db_session, init_db
from app.logic import (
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


class BaseDbTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.test_db = Path(self.tmp_dir.name) / "test_med_tracker.db"
        init_db(self.test_db)

    def tearDown(self):
        self.tmp_dir.cleanup()

    def make_user(self, name="alice"):
        return register_user(name, "pass123", db_path=self.test_db)

    def make_course(self, user_id, **overrides):
        params = dict(
            user_id=user_id, name="Витамин D", dosage_amount=1.0, dosage_unit="капс.",
            schedule_times_raw="09:00, 21:00", start_date_str="2026-12-10", days_count=2,
            stock_quantity=5.0, low_stock_threshold=2.0, db_path=self.test_db,
        )
        params.update(overrides)
        return add_medication_course(**params)


class TestRegistration(BaseDbTestCase):
    """Интеграционные тесты регистрации (обязательный критерий лабораторной)."""

    def test_register_returns_id_and_saves_user(self):
        user_id = self.make_user("alice")
        self.assertIsInstance(user_id, int)
        with db_session(self.test_db) as conn:
            row = conn.execute("SELECT username FROM users WHERE id = ?", (user_id,)).fetchone()
        self.assertEqual(row["username"], "alice")

    def test_password_is_not_stored_in_plaintext(self):
        self.make_user("alice")
        with db_session(self.test_db) as conn:
            stored = conn.execute("SELECT password_hash FROM users").fetchone()[0]
        self.assertNotIn("pass123", stored)

    def test_duplicate_login_rejected(self):
        self.make_user("alice")
        with self.assertRaisesRegex(ValueError, "занят"):
            register_user("alice", "other456", db_path=self.test_db)

    def test_duplicate_login_is_case_insensitive(self):
        self.make_user("Alice")
        with self.assertRaisesRegex(ValueError, "занят"):
            register_user("alice", "other456", db_path=self.test_db)

    def test_invalid_data_rejected_and_not_saved(self):
        with self.assertRaises(ValueError):
            register_user("ab", "pass123", db_path=self.test_db)
        with self.assertRaises(ValueError):
            register_user("alice", "123", db_path=self.test_db)
        with db_session(self.test_db) as conn:
            count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        self.assertEqual(count, 0)

    def test_login_is_trimmed(self):
        self.make_user("  bob  ")
        self.assertIsNotNone(login_user("bob", "pass123", db_path=self.test_db))


class TestAuthorization(BaseDbTestCase):
    """Интеграционные тесты авторизации (обязательный критерий лабораторной)."""

    def test_login_success(self):
        user_id = self.make_user("alice")
        self.assertEqual(login_user("alice", "pass123", db_path=self.test_db), user_id)

    def test_login_is_case_insensitive(self):
        user_id = self.make_user("alice")
        self.assertEqual(login_user("ALICE", "pass123", db_path=self.test_db), user_id)

    def test_wrong_password(self):
        self.make_user("alice")
        self.assertIsNone(login_user("alice", "wrong", db_path=self.test_db))
        self.assertIsNone(login_user("alice", "PASS123", db_path=self.test_db))  # пароль чувствителен к регистру

    def test_unknown_user(self):
        self.assertIsNone(login_user("ghost", "pass123", db_path=self.test_db))

    def test_empty_fields(self):
        self.make_user("alice")
        self.assertIsNone(login_user("", "pass123", db_path=self.test_db))
        self.assertIsNone(login_user("alice", "", db_path=self.test_db))


class TestCoursesAndIntakes(BaseDbTestCase):
    """Фича 1: курсы и отметки приёмов."""

    def test_course_generates_full_schedule(self):
        user_id = self.make_user()
        self.make_course(user_id)
        logs = filter_intake_logs(user_id, db_path=self.test_db)
        self.assertEqual(len(logs), 4)  # 2 дня × 2 приёма
        self.assertTrue(all(item["status"] == "pending" for item in logs))
        meds = get_medications(user_id, db_path=self.test_db)
        self.assertEqual(meds[0]["end_date"], "2026-12-11")

    def test_invalid_course_creates_nothing(self):
        user_id = self.make_user()
        with self.assertRaises(ValueError):
            self.make_course(user_id, schedule_times_raw="99:99")
        with self.assertRaises(ValueError):
            self.make_course(user_id, start_date_str="не дата")
        self.assertEqual(get_medications(user_id, db_path=self.test_db), [])

    def test_mark_taken_decreases_stock_and_warns(self):
        user_id = self.make_user()
        self.make_course(user_id, stock_quantity=3.0, low_stock_threshold=2.0)
        first = filter_intake_logs(user_id, db_path=self.test_db)[0]

        result = mark_intake_taken(first["id"], user_id, db_path=self.test_db)

        self.assertEqual(result["new_stock"], 2.0)
        self.assertTrue(result["low_stock"])
        taken = filter_intake_logs(user_id, status="taken", db_path=self.test_db)
        self.assertEqual(len(taken), 1)
        self.assertIsNotNone(taken[0]["taken_at"])

    def test_mark_taken_twice_rejected_and_stock_not_decreased_twice(self):
        user_id = self.make_user()
        self.make_course(user_id, stock_quantity=5.0)
        log_id = filter_intake_logs(user_id, db_path=self.test_db)[0]["id"]
        mark_intake_taken(log_id, user_id, db_path=self.test_db)
        with self.assertRaises(ValueError):
            mark_intake_taken(log_id, user_id, db_path=self.test_db)
        self.assertEqual(get_medications(user_id, db_path=self.test_db)[0]["stock_quantity"], 4.0)

    def test_missed_after_taken_returns_dose_to_stock(self):
        user_id = self.make_user()
        self.make_course(user_id, stock_quantity=5.0)
        log_id = filter_intake_logs(user_id, db_path=self.test_db)[0]["id"]
        mark_intake_taken(log_id, user_id, db_path=self.test_db)
        mark_intake_missed(log_id, user_id, db_path=self.test_db)

        self.assertEqual(get_medications(user_id, db_path=self.test_db)[0]["stock_quantity"], 5.0)
        row = filter_intake_logs(user_id, status="missed", db_path=self.test_db)[0]
        self.assertIsNone(row["taken_at"])

    def test_undo_returns_only_deducted_amount(self):
        user_id = self.make_user()
        self.make_course(user_id, dosage_amount=2.0, stock_quantity=0.5)
        log_id = filter_intake_logs(user_id, db_path=self.test_db)[0]["id"]
        mark_intake_taken(log_id, user_id, db_path=self.test_db)
        mark_intake_missed(log_id, user_id, db_path=self.test_db)
        self.assertEqual(get_medications(user_id, db_path=self.test_db)[0]["stock_quantity"], 0.5)

    def test_cancel_mark_returns_to_pending(self):
        user_id = self.make_user()
        self.make_course(user_id, stock_quantity=5)
        log_id = filter_intake_logs(user_id, db_path=self.test_db)[0]["id"]
        mark_intake_taken(log_id, user_id, db_path=self.test_db)
        mark_intake_pending(log_id, user_id, db_path=self.test_db)
        self.assertEqual(len(filter_intake_logs(user_id, status="pending", db_path=self.test_db)), 4)
        self.assertEqual(get_medications(user_id, db_path=self.test_db)[0]["stock_quantity"], 5)

    def test_missed_twice_rejected(self):
        user_id = self.make_user()
        self.make_course(user_id)
        log_id = filter_intake_logs(user_id, db_path=self.test_db)[0]["id"]
        mark_intake_missed(log_id, user_id, db_path=self.test_db)
        with self.assertRaises(ValueError):
            mark_intake_missed(log_id, user_id, db_path=self.test_db)

    def test_unknown_log_rejected(self):
        user_id = self.make_user()
        with self.assertRaises(ValueError):
            mark_intake_taken(9999, user_id, db_path=self.test_db)

    def test_user_cannot_touch_foreign_data(self):
        alice = self.make_user("alice")
        bob = self.make_user("bob")
        self.make_course(alice)
        alice_log = filter_intake_logs(alice, db_path=self.test_db)[0]["id"]
        alice_med = get_medications(alice, db_path=self.test_db)[0]["id"]

        with self.assertRaises(ValueError):
            mark_intake_taken(alice_log, bob, db_path=self.test_db)
        with self.assertRaises(ValueError):
            mark_intake_missed(alice_log, bob, db_path=self.test_db)
        self.assertFalse(delete_medication(alice_med, bob, db_path=self.test_db))
        self.assertEqual(filter_intake_logs(bob, db_path=self.test_db), [])
        self.assertEqual(len(filter_intake_logs(alice, db_path=self.test_db)), 4)

    def test_delete_course_removes_its_logs(self):
        user_id = self.make_user()
        med_id = self.make_course(user_id)
        self.assertTrue(delete_medication(med_id, user_id, db_path=self.test_db))
        self.assertEqual(get_medications(user_id, db_path=self.test_db), [])
        self.assertEqual(filter_intake_logs(user_id, db_path=self.test_db), [])


class TestSearchAndFilters(BaseDbTestCase):
    """Фича 2: поиск и фильтрация."""

    def setUp(self):
        super().setUp()
        self.user_id = self.make_user()
        self.make_course(self.user_id, name="Витамин D")
        self.make_course(self.user_id, name="Магний B6", schedule_times_raw="08:00", start_date_str="2026-12-11")
        logs = filter_intake_logs(self.user_id, db_path=self.test_db)
        mark_intake_taken(logs[0]["id"], self.user_id, db_path=self.test_db)
        mark_intake_missed(logs[1]["id"], self.user_id, db_path=self.test_db)

    def test_search_is_case_insensitive_for_cyrillic(self):
        found = filter_intake_logs(self.user_id, search_query="ВИТАМИН", db_path=self.test_db)
        self.assertEqual(len(found), 4)
        self.assertTrue(all(item["med_name"] == "Витамин D" for item in found))

    def test_search_partial_and_no_match(self):
        self.assertEqual(len(filter_intake_logs(self.user_id, search_query="магн", db_path=self.test_db)), 2)
        self.assertEqual(filter_intake_logs(self.user_id, search_query="аспирин", db_path=self.test_db), [])

    def test_filter_by_status(self):
        for status, expected in (("taken", 1), ("missed", 1), ("pending", 4), ("all", 6)):
            with self.subTest(status=status):
                self.assertEqual(
                    len(filter_intake_logs(self.user_id, status=status, db_path=self.test_db)), expected
                )

    def test_filter_by_date(self):
        day = filter_intake_logs(self.user_id, target_date="2026-12-11", db_path=self.test_db)
        self.assertTrue(all(item["scheduled_date"] == "2026-12-11" for item in day))
        self.assertEqual(len(day), 3)  # 11 декабря: витамин 09:00 и 21:00 + магний 08:00

    def test_combined_filters(self):
        result = filter_intake_logs(
            self.user_id, search_query="витамин", status="pending", target_date="2026-12-11",
            db_path=self.test_db,
        )
        self.assertEqual(len(result), 2)

    def test_results_sorted_by_date_and_time(self):
        logs = filter_intake_logs(self.user_id, db_path=self.test_db)
        keys = [(item["scheduled_date"], item["scheduled_time"]) for item in logs]
        self.assertEqual(keys, sorted(keys))


class TestAnalyticsAndExport(BaseDbTestCase):
    """Фича 3: аналитика и экспорт."""

    def test_empty_user_has_zero_stats(self):
        user_id = self.make_user()
        stats = get_analytics_summary(user_id, db_path=self.test_db)
        self.assertEqual((stats["total"], stats["adherence_percent"]), (0, 0.0))
        self.assertEqual(stats["low_stock_meds"], [])

    def test_summary_counts_and_low_stock(self):
        user_id = self.make_user()
        self.make_course(user_id, stock_quantity=2.0, low_stock_threshold=1.5)
        logs = filter_intake_logs(user_id, db_path=self.test_db)
        mark_intake_taken(logs[0]["id"], user_id, db_path=self.test_db)
        mark_intake_missed(logs[1]["id"], user_id, db_path=self.test_db)

        stats = get_analytics_summary(user_id, db_path=self.test_db)
        self.assertEqual((stats["total"], stats["taken"], stats["missed"], stats["pending"]), (4, 1, 1, 2))
        self.assertEqual(stats["adherence_percent"], 25.0)
        self.assertEqual(len(stats["low_stock_meds"]), 1)

    def test_stats_are_per_user(self):
        alice = self.make_user("alice")
        bob = self.make_user("bob")
        self.make_course(alice)
        self.assertEqual(get_analytics_summary(bob, db_path=self.test_db)["total"], 0)

    def test_export_csv_content(self):
        user_id = self.make_user()
        self.make_course(user_id)
        csv_path = Path(self.tmp_dir.name) / "report.csv"
        export_logs_to_csv(user_id, csv_path, db_path=self.test_db)

        lines = csv_path.read_text(encoding="utf-8-sig").splitlines()
        self.assertEqual(lines[0], "Дата;Время;Препарат;Дозировка;Статус;Время отметки")
        self.assertEqual(len(lines), 1 + 4)  # заголовок + 4 приёма
        self.assertIn("Витамин D", lines[1])
        self.assertIn("2026-12-10;09:00", lines[1])
        self.assertIn("Ожидает", lines[1])  # статус на русском


if __name__ == "__main__":
    unittest.main()
