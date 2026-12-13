"""Texts of the window and of the background status, in Russian and English."""

from __future__ import annotations

from typing import Any

NOUNS = {
    "ru": ("инструмент", "инструмента", "инструментов"),
    "en": ("instrument", "instruments", "instruments"),
}

TEXTS: dict[str, dict[str, str]] = {
    "ru": {
        "app_title": "Kontakt для REAPER",
        "subtitle": "Инструменты Kontakt в браузере эффектов REAPER",
        "found": "Найдено",
        "kontakt": "Kontakt {version}",
        "kontakt_missing": "Kontakt не найден",
        "reaper": "REAPER",
        "reaper_missing": "REAPER не найден",
        "reaper_open": "открыт",
        "change": "Изменить",
        "choose": "Выбрать",
        "libraries": "Библиотеки",
        "select_all": "Все",
        "select_none": "Ничего",
        "search": "Найти библиотеку",
        "library_count": "{count} {instruments}",
        "library_ready": "уже в REAPER",
        "estimate": "{count} {instruments} · ~{time} · ~{size}",
        "nothing_to_do": "Все выбранные инструменты уже в REAPER",
        "add": "Добавить в REAPER",
        "autoupdate": "Обновлять при запуске REAPER",
        "adding": "Добавляем инструменты",
        "of": "из",
        "remaining": "Осталось примерно {time}",
        "starting": "Запускаем Kontakt…",
        "almost": "Почти готово",
        "now": "Сейчас",
        "minimize": "Свернуть",
        "pause": "Пауза",
        "paused": "На паузе",
        "paused_note": "Уже добавленное сохранено. Продолжить можно в любой момент.",
        "resume": "Продолжить",
        "done": "Готово",
        "done_summary": "{count} {instruments} в браузере FX",
        "step_restart": "Перезапустите REAPER",
        "step_open": "Откройте REAPER",
        "step_search": "Add FX → наберите название",
        "step_insert": "Двойной клик — Kontakt с инструментом",
        "auto_note": "Новые библиотеки добавятся сами при запуске REAPER",
        "folders_later": "Папки «Kontakt - …» появятся после перезапуска REAPER",
        "failed": "Не загрузилось: {count}",
        "close": "Закрыть",
        "back": "Назад",
        "busy": "Сейчас идёт фоновое обновление. Попробуйте через минуту.",
        "stop_title": "Остановить загрузку?",
        "stop_text": "Уже добавленное останется, остальное догрузится при следующем запуске REAPER.",
        "stop_and_close": "Остановить и закрыть",
        "keep_going": "Продолжить",
        "choose_kontakt_title": "Выберите папку, где лежит Kontakt 8.vst3 или Kontakt 7.vst3",
        "choose_reaper_title": "Выберите папку ресурсов REAPER (в ней лежит reaper.ini)",
        "invalid_kontakt": "В этой папке нет Kontakt 8.vst3 или Kontakt 7.vst3 (или Kontakt ни разу не запускался).",
        "need_template": "Откройте REAPER один раз и закройте его, затем снова нажмите «Добавить в REAPER».",
        "invalid_reaper": "В этой папке нет reaper.ini. В REAPER: Options → Show REAPER resource path.",
        "error": "Что-то пошло не так: {message}",
        "status_loaded": "загружено инструментов: {count}",
        "status_written": "цепочек записано: {count}",
        "status_removed": "цепочек удалено: {count}",
        "status_failed": "не загрузилось: {count}",
        "status_folders": "папки браузера FX обновлены",
        "status_folders_wait": "папки браузера FX обновятся после закрытия REAPER",
        "status_template": "нужен шаблон блока Kontakt {version}: он будет снят при следующем запуске REAPER",
        "status_error": "ошибка автообновления: {message}",
    },
    "en": {
        "app_title": "Kontakt for REAPER",
        "subtitle": "Kontakt instruments in REAPER's FX browser",
        "found": "Found",
        "kontakt": "Kontakt {version}",
        "kontakt_missing": "Kontakt not found",
        "reaper": "REAPER",
        "reaper_missing": "REAPER not found",
        "reaper_open": "open",
        "change": "Change",
        "choose": "Choose",
        "libraries": "Libraries",
        "select_all": "All",
        "select_none": "None",
        "search": "Find a library",
        "library_count": "{count} {instruments}",
        "library_ready": "already in REAPER",
        "estimate": "{count} {instruments} · ~{time} · ~{size}",
        "nothing_to_do": "All selected instruments are already in REAPER",
        "add": "Add to REAPER",
        "autoupdate": "Update when REAPER starts",
        "adding": "Adding instruments",
        "of": "of",
        "remaining": "About {time} left",
        "starting": "Starting Kontakt…",
        "almost": "Almost done",
        "now": "Now",
        "minimize": "Minimize",
        "pause": "Pause",
        "paused": "Paused",
        "paused_note": "What's done is saved. You can continue at any time.",
        "resume": "Continue",
        "done": "Done",
        "done_summary": "{count} {instruments} in the FX browser",
        "step_restart": "Restart REAPER",
        "step_open": "Open REAPER",
        "step_search": "Add FX → type the name",
        "step_insert": "Double-click — Kontakt with the instrument",
        "auto_note": "New libraries are added automatically when REAPER starts",
        "folders_later": "The «Kontakt - …» folders appear after REAPER restarts",
        "failed": "Not loaded: {count}",
        "close": "Close",
        "back": "Back",
        "busy": "A background update is running. Try again in a minute.",
        "stop_title": "Stop loading?",
        "stop_text": "What's done stays; the rest is added the next time REAPER starts.",
        "stop_and_close": "Stop and close",
        "keep_going": "Keep going",
        "choose_kontakt_title": "Choose the folder that contains Kontakt 8.vst3 or Kontakt 7.vst3",
        "choose_reaper_title": "Choose REAPER's resource folder (it contains reaper.ini)",
        "invalid_kontakt": "This folder has no Kontakt 8.vst3 or Kontakt 7.vst3 (or Kontakt has never been started).",
        "need_template": "Open REAPER once and close it, then press «Add to REAPER» again.",
        "invalid_reaper": "This folder has no reaper.ini. In REAPER: Options → Show REAPER resource path.",
        "error": "Something went wrong: {message}",
        "status_loaded": "instruments loaded: {count}",
        "status_written": "chains written: {count}",
        "status_removed": "chains removed: {count}",
        "status_failed": "not loaded: {count}",
        "status_folders": "FX browser folders updated",
        "status_folders_wait": "FX browser folders update after REAPER closes",
        "status_template": "a Kontakt {version} block template is needed: it is captured the next time REAPER starts",
        "status_error": "background update failed: {message}",
    },
}


def noun(lang: str, count: int) -> str:
    one, few, many = NOUNS[lang]
    if lang != "ru":
        return one if count == 1 else many
    tail = count % 100
    if 11 <= tail <= 14:
        return many
    return one if tail % 10 == 1 else few if 2 <= tail % 10 <= 4 else many


UNITS = {"ru": ("мин", "ч", "МБ", "ГБ", ","), "en": ("min", "h", "MB", "GB", ".")}


def duration(lang: str, minutes: int) -> str:
    """45 мин, 1 ч 35 мин, 14 ч: hours once it is long, minutes dropped past ten hours."""
    minute, hour = UNITS[lang][0], UNITS[lang][1]
    if minutes < 60:
        return f"{minutes} {minute}"
    hours, rest = divmod(minutes, 60)
    if rest == 0 or hours >= 10:
        return f"{round(minutes / 60)} {hour}"
    return f"{hours} {hour} {rest} {minute}"


def size(lang: str, megabytes: int) -> str:
    mb, gb, point = UNITS[lang][2], UNITS[lang][3], UNITS[lang][4]
    if megabytes < 1000:
        return f"{megabytes} {mb}"
    return f"{megabytes / 1024:.1f}".replace(".", point) + f" {gb}"


def t(lang: str, key: str, **values: Any) -> str:
    """The text ``key`` in ``lang``; a ``count`` value also fills ``{instruments}`` with the right plural."""
    if "count" in values:
        values.setdefault("instruments", noun(lang, int(values["count"])))
    return TEXTS[lang][key].format(**values)
