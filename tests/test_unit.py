"""Unit-тесты изолированной бизнес-логики (без базы данных).

Запуск из корня проекта:  python -m unittest tests.test_unit -v
"""

import unittest
from datetime import date

from app.logic import (
    build_schedule,
    adherence_percent,
    stock_after_intake,
    stock_after_undo,
    hash_password,
    is_low_stock,
    parse_schedule_times,
    parse_start_date,
    validate_course_input,
    validate_credentials,
    verify_password,
)


class TestPasswords(unittest.TestCase):
    """Хеширование и проверка пароля."""

    def test_hash_is_not_plaintext_and_differs_each_time(self):
        first = hash_password("secret123")
        second = hash_password("secret123")
        self.assertNotIn("secret123", first)
        self.assertNotEqual(first, second)  # у каждого хеша своя случайная «соль»

    def test_verify_password_correct_and_wrong(self):
        stored = hash_password("secret123")
        self.assertTrue(verify_password("secret123", stored))
        self.assertFalse(verify_password("Secret123", stored))
        self.assertFalse(verify_password("", stored))


class TestRegistrationValidation(unittest.TestCase):
    """REG-02…REG-04, REG-08: проверка логина и пароля при регистрации."""

    def test_valid_credentials_return_trimmed_login(self):
        self.assertEqual(validate_credentials("  anna  ", "pass123"), "anna")

    def test_short_login_rejected(self):
        with self.assertRaises(ValueError):
            validate_credentials("ab", "pass123")
        with self.assertRaises(ValueError):
            validate_credentials("   a  ", "pass123")  # пробелы не считаются

    def test_short_password_rejected(self):
        with self.assertRaises(ValueError):
            validate_credentials("anna", "12345")

    def test_boundary_lengths_accepted(self):
        self.assertEqual(validate_credentials("abc", "123456"), "abc")


class TestScheduleParsing(unittest.TestCase):
    """COURSE-01…COURSE-04: разбор времени, даты и построение расписания."""

    def test_parse_times_valid_sorted_and_deduplicated(self):
        self.assertEqual(parse_schedule_times("21:00, 08:30, 08:30"), ["08:30", "21:00"])

    def test_parse_times_normalizes_format(self):
        self.assertEqual(parse_schedule_times("9:05"), ["09:05"])

    def test_parse_times_invalid(self):
        for bad in ("25:99", "abc", "09-00", "   ", ",,"):
            with self.subTest(value=bad):
                with self.assertRaises(ValueError):
                    parse_schedule_times(bad)

    def test_parse_start_date(self):
        self.assertEqual(parse_start_date(" 2026-12-31 "), date(2026, 12, 31))
        for bad in ("31.12.2026", "2026-13-01", ""):
            with self.subTest(value=bad):
                with self.assertRaises(ValueError):
                    parse_start_date(bad)

    def test_build_schedule_size_and_order(self):
        schedule = build_schedule(date(2026, 12, 30), 3, ["09:00", "21:00"])
        self.assertEqual(len(schedule), 6)
        self.assertEqual(schedule[0], ("2026-12-30", "09:00"))
        self.assertEqual(schedule[-1], ("2027-01-01", "21:00"))  # переход через год


class TestCourseValidation(unittest.TestCase):
    """COURSE-05: проверка параметров курса."""

    def valid(self, **overrides):
        params = dict(
            name="Витамин D", dosage_amount=1.0, dosage_unit="капс.",
            days_count=7, stock_quantity=10.0, low_stock_threshold=3.0,
        )
        params.update(overrides)
        return validate_course_input(**params)

    def test_valid_input_is_cleaned(self):
        self.assertEqual(self.valid(name="  Витамин D "), ("Витамин D", "капс."))

    def test_empty_unit_gets_default(self):
        self.assertEqual(self.valid(dosage_unit="  ")[1], "шт.")

    def test_invalid_values_rejected(self):
        cases = {
            "empty name": dict(name="   "),
            "zero dose": dict(dosage_amount=0),
            "negative dose": dict(dosage_amount=-1),
            "zero days": dict(days_count=0),
            "too many days": dict(days_count=366),
            "negative stock": dict(stock_quantity=-0.5),
            "negative threshold": dict(low_stock_threshold=-1),
        }
        for title, overrides in cases.items():
            with self.subTest(case=title):
                with self.assertRaises(ValueError):
                    self.valid(**overrides)

    def test_nan_and_infinity_rejected(self):
        for bad in (float("nan"), float("inf")):
            with self.subTest(value=bad):
                with self.assertRaises(ValueError):
                    self.valid(dosage_amount=bad)

    def test_too_long_values_rejected(self):
        with self.assertRaises(ValueError):
            self.valid(name="а" * 101)
        with self.assertRaises(ValueError):
            validate_credentials("a" * 51, "secret1")

    def test_boundary_values_accepted(self):
        self.valid(days_count=365, stock_quantity=0, low_stock_threshold=0)


class TestStockAndStatistics(unittest.TestCase):
    """COURSE-06, COURSE-07, STAT-02, STAT-03: расчёт остатка, порога и процента соблюдения."""

    def test_stock_after_intake(self):
        self.assertEqual(stock_after_intake(10.0, 1.5), 8.5)

    def test_stock_never_negative(self):
        self.assertEqual(stock_after_intake(0.5, 2.0), 0.0)

    def test_stock_after_undo(self):
        self.assertEqual(stock_after_undo(8.5, 1.5), 10.0)

    def test_float_rounding(self):
        self.assertEqual(stock_after_intake(0.3, 0.1), 0.2)

    def test_low_stock_threshold_is_inclusive(self):
        self.assertTrue(is_low_stock(3.0, 3.0))
        self.assertTrue(is_low_stock(1.5, 3.0))
        self.assertFalse(is_low_stock(3.1, 3.0))

    def test_adherence_percent(self):
        self.assertEqual(adherence_percent(0, 0), 0.0)
        self.assertEqual(adherence_percent(3, 4), 75.0)
        self.assertEqual(adherence_percent(4, 4), 100.0)
        self.assertEqual(adherence_percent(1, 3), 33.3)


if __name__ == "__main__":
    unittest.main()
