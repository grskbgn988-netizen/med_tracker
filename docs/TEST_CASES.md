# Тест-кейсы приложения «Трекер приёма лекарств»

Автоматические тесты лежат в папке `tests/` и запускаются независимо от приложения.
Unit-тесты не обращаются к БД, интеграционные работают на отдельной временной базе
(рабочая `med_tracker.db` не затрагивается).

## 1. Регистрация

| ID | Сценарий | Ожидаемый результат | Автотест |
|----|----------|---------------------|----------|
| REG-01 | Логин «anna», пароль «pass123» | Пользователь создан, возвращён id, запись есть в БД | `TestRegistration.test_register_returns_id_and_saves_user` |
| REG-02 | Логин короче 3 символов (в т.ч. из пробелов) | Ошибка, пользователь не сохранён | `TestRegistrationValidation.test_short_login_rejected`, `TestRegistration.test_invalid_data_rejected_and_not_saved` |
| REG-03 | Пароль короче 6 символов | Ошибка, пользователь не сохранён | `test_short_password_rejected`, `test_invalid_data_rejected_and_not_saved` |
| REG-04 | Граничные значения: логин 3 символа, пароль 6 символов | Принимаются | `test_boundary_lengths_accepted` |
| REG-05 | Логин уже занят | Ошибка «Такой логин уже занят» | `test_duplicate_login_rejected` |
| REG-06 | Логин отличается только регистром (Alice / alice) | Считается занятым | `test_duplicate_login_is_case_insensitive` |
| REG-07 | Пароль в БД | Хранится только хеш (не открытый пароль); два хеша одного пароля различаются | `TestPasswords.test_hash_is_not_plaintext_and_differs_each_time`, `test_password_is_not_stored_in_plaintext` |
| REG-08 | Логин с пробелами по краям | Пробелы обрезаются | `test_valid_credentials_return_trimmed_login`, `test_login_is_trimmed` |

## 2. Авторизация

| ID | Сценарий | Ожидаемый результат | Автотест |
|----|----------|---------------------|----------|
| AUTH-01 | Верные логин и пароль | Возвращён id пользователя | `TestAuthorization.test_login_success` |
| AUTH-02 | Неверный пароль (в т.ч. другой регистр) | Вход отклонён | `test_wrong_password`, `TestPasswords.test_verify_password_correct_and_wrong` |
| AUTH-03 | Несуществующий логин | Вход отклонён | `test_unknown_user` |
| AUTH-04 | Пустой логин или пароль | Вход отклонён | `test_empty_fields` |
| AUTH-05 | Логин в другом регистре | Вход выполнен | `test_login_is_case_insensitive` |

## 3. Бизнес-функция 1: курсы и приёмы

| ID | Сценарий | Ожидаемый результат | Автотест |
|----|----------|---------------------|----------|
| COURSE-01 | Курс на 2 дня, 2 приёма в день | Создано 4 записи в журнале со статусом «ожидает», дата окончания = старт + 1 день | `test_course_generates_full_schedule`, `test_build_schedule_size_and_order` |
| COURSE-02 | Расписание через границу года | Даты считаются корректно | `test_build_schedule_size_and_order` |
| COURSE-03 | Неверное время (`25:99`, `abc`, пусто), неверная дата | Понятная ошибка, ничего не создано | `test_parse_times_invalid`, `test_parse_start_date`, `test_invalid_course_creates_nothing` |
| COURSE-04 | Время с повторами и в разном порядке | Нормализуется, сортируется, без дублей | `test_parse_times_valid_sorted_and_deduplicated`, `test_parse_times_normalizes_format` |
| COURSE-05 | Пустое название, доза ≤ 0, дней ≤ 0 или > 365, отрицательные остаток и порог | Ошибка валидации | `test_invalid_values_rejected`, `test_boundary_values_accepted`, `test_nan_and_infinity_rejected` |
| COURSE-06 | Отметка «Принято» | Статус и время отметки сохранены, остаток уменьшен на дозу, при достижении порога — предупреждение | `test_mark_taken_decreases_stock_and_warns`, `test_stock_after_intake` |
| COURSE-07 | Остаток меньше дозы | Остаток не уходит в минус; дробные дозы считаются без погрешности | `test_stock_never_negative`, `test_float_rounding` |
| COURSE-08 | Повторная отметка «Принято» | Ошибка, остаток списан один раз | `test_mark_taken_twice_rejected_and_stock_not_decreased_twice` |
| COURSE-09 | «Пропущено» после «Принято» | Списанное количество возвращается в остаток, время отметки сбрасывается | `test_missed_after_taken_returns_dose_to_stock`, `test_stock_after_undo`, `test_undo_returns_only_deducted_amount` |
| COURSE-10 | Повторное «Пропущено» или несуществующая запись | Ошибка | `test_missed_twice_rejected`, `test_unknown_log_rejected` |
| COURSE-11 | Чужие записи и курсы | Недоступны: отметка и удаление отклоняются | `test_user_cannot_touch_foreign_data` |
| COURSE-12 | Удаление курса | Курс и весь его журнал удалены | `test_delete_course_removes_its_logs` |
| COURSE-13 | Отменить отметку приёма (позитивный) | Статус «Ожидает», списанное вернулось | `test_cancel_mark_returns_to_pending` |
| COURSE-14 | Слишком длинные логин и название (негативный) | Ошибка | `test_too_long_values_rejected` |

## 4. Бизнес-функция 2: поиск и фильтрация

| ID | Сценарий | Ожидаемый результат | Автотест |
|----|----------|---------------------|----------|
| FILTER-01 | Поиск по части названия, любым регистром, кириллицей | Находятся нужные препараты | `test_search_is_case_insensitive_for_cyrillic`, `test_search_partial_and_no_match` |
| FILTER-02 | Поиск без совпадений | Пустой список | `test_search_partial_and_no_match` |
| FILTER-03 | Фильтр по статусу (все / ожидает / принято / пропущено) | Корректное количество записей | `test_filter_by_status` |
| FILTER-04 | Фильтр по дате | Только записи этой даты | `test_filter_by_date` |
| FILTER-05 | Комбинация фильтров | Применяются одновременно | `test_combined_filters` |
| FILTER-06 | Порядок результатов | По дате и времени по возрастанию | `test_results_sorted_by_date_and_time` |

## 5. Бизнес-функция 3: аналитика и экспорт

| ID | Сценарий | Ожидаемый результат | Автотест |
|----|----------|---------------------|----------|
| STAT-01 | Пользователь без курсов | Нули, процент 0, без деления на ноль | `test_empty_user_has_zero_stats`, `test_adherence_percent` |
| STAT-02 | Приёмы в разных статусах | Верные счётчики и процент соблюдения | `test_summary_counts_and_low_stock`, `test_adherence_percent` |
| STAT-03 | Малый остаток | Препарат попадает в список при остатке ≤ порога | `test_summary_counts_and_low_stock`, `test_low_stock_threshold_is_inclusive` |
| STAT-04 | Статистика разных пользователей | Не смешивается | `test_stats_are_per_user` |
| STAT-05 | Экспорт в CSV | Заголовок, строка на каждый приём, кириллица читается (UTF-8 с BOM, разделитель «;») | `test_export_csv_content` |

## 6. Интерфейс (веб-страницы)

Часть интерфейсных сценариев проверяется автоматически (`tests/test_web.py`), остальное проверяется вручную в браузере.

| ID | Сценарий | Ожидаемый результат | Проверка |
|----|----------|---------------------|----------|
| UI-01 | Открыть сайт без входа | Страница входа с кнопками «Войти» и «Создать аккаунт» | авто: `test_login_page_shown_to_guest` |
| UI-02 | Зарегистрироваться | Выполнен вход, сообщение «Аккаунт создан», в шапке имя пользователя | авто: `test_register_logs_user_in` |
| UI-03 | Регистрация с коротким логином/паролем или занятым логином | Красное сообщение с причиной | авто: `test_register_errors_are_shown` |
| UI-04 | Вход с неверным и с верным паролем | Сообщение «Неверный логин или пароль» / вход выполнен | авто: `test_login_wrong_and_correct_password` |
| UI-05 | Нажать «Выйти» | Возврат на страницу входа | авто: `test_logout_returns_to_login_page` |
| UI-06 | Открыть защищённую страницу без входа | Перенаправление на вход | авто: `test_protected_pages_redirect_guest_to_login` |
| UI-07 | Добавить курс | Сообщение об успехе, в журнале появились приёмы с кнопками | авто: `test_add_course_shows_schedule` |
| UI-08 | Ввести в поле «Доза» буквы | Понятное сообщение об ошибке, без падения | авто: `test_add_course_with_letters_in_number_shows_error` |
| UI-09 | Дважды нажать «Принято» на одном приёме | Сообщение об ошибке, сервер не падает | авто: `test_take_intake_twice_shows_error_not_crash` |
| UI-10 | Поиск, а затем поиск без результатов | Найденные записи / надпись «Ничего не найдено» | авто: `test_filters_and_empty_state` |
| UI-11 | Вкладка аналитики и скачивание CSV | Показатели на странице, файл скачивается | авто: `test_stats_page_and_csv_export` |
| UI-12 | Открыть справку | Страница с инструкцией | авто: `test_help_page_available` |
| UI-13 | Чужие данные | Приём другого пользователя отметить нельзя | авто: `test_user_cannot_mark_other_users_intake` |
| UI-14 | Нажать «Удалить» у курса | Браузер спрашивает подтверждение; после «ОК» курс исчезает | авто: `test_delete_button_asks_confirmation` + вручную |
| UI-15 | Статусы в таблице | «Принято» зелёным, «Пропущено» красным, «Ожидает» жёлтым | авто: `test_statuses_have_own_colors` + вручную |
| UI-16 | Открыть сайт с телефона | Страница подстраивается под ширину экрана | авто: `test_page_is_adapted_for_phones` + вручную |

## 7. Сквозные и нефункциональные сценарии

| ID | Сценарий | Ожидаемый результат | Проверка |
|----|----------|---------------------|----------|
| SCEN-01 | Сквозной путь: регистрация, курс, приём, отмена, отчёт | Все шаги выполняются, приём есть в отчёте | `test_full_user_scenario` |
| SCEN-02 | Отменить неотмеченный приём (негативный) | Сообщение «отменять нечего» | `test_undo_without_mark_shows_error` |
| SCEN-03 | Ошибка в форме курса | Введённые значения сохраняются | `test_form_keeps_values_after_error` |
| NF-01 | SQL-инъекция в поле логина | Вход не выполнен | `test_sql_injection_does_not_log_in` |
| NF-02 | 100 запросов подряд | Все успешны | `test_hundred_requests_in_a_row` |
| NF-03 | Сбой посередине транзакции | Изменения отменены | `test_failed_transaction_is_rolled_back` |
