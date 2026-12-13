# Загрузчик NKI (kontakt-loader)

**Статус:** active
**Модули:** native/loader/src/host.cpp, native/loader/src/main.cpp, native/loader/src/protocol.cpp, native/loader/src/settle.cpp, native/CMakeLists.txt, kontakt_fxchains/loader.py
**Тесты:** native/loader/tests/loader_tests.cpp (`ctest --test-dir native/build -C Release`), tests/test_loader.py (`py -3.12 -m pytest tests/test_loader.py`)

## Назначение
У Kontakt нет программного способа загрузить инструмент. Загрузчик делает то же, что пользователь:
открывает Kontakt в своём процессе, «перетаскивает» файл NKI на его окно и сохраняет получившееся
состояние плагина. Из этих состояний собираются FX-цепочки; Eclectic и другие программы не нужны.

## Для пользователя
Отдельно запускать не нужно: его вызывают `warm`, `refresh` и автообновление. Во время работы окна не
появляются, процесс идёт с пониженным приоритетом; на инструмент уходит 5–40 секунд (первый — дольше,
пока запускается Kontakt). Причины ошибок в отчёте:
- «Kontakt не загрузил инструмент» — файл повреждён, библиотека не активирована или требует другой
  версии Kontakt; проверьте, открывается ли NKI в самом Kontakt;
- «редактор Kontakt не принял перетаскивание» / «Kontakt отказался принять файл» — обновите Kontakt;
- «инструмент грузился дольше таймаута» — повторите `refresh` или увеличьте `--timeout`;
- «загрузчик аварийно завершился / завис на этом инструменте» — Kontakt упал на этом NKI; остальные
  инструменты загружаются дальше. Подробности — в `%LOCALAPPDATA%\kontakt-fxchains\loader.log`.

## Как это работает
`kontakt-loader.exe` (C++, Steinberg VST3 SDK 3.8.1, MIT):
1. Загружает модуль Kontakt (.vst3) один раз и выбирает класс Audio Module.
2. На каждый NKI создаёт новый экземпляр (`PlugProvider`), запускает `process()` с тишиной в фоновом
   потоке, создаёт редактор и прикрепляет его к скрытому окну.
3. Редактор Kontakt 8 — окно Qt 6.6, которое принимает файлы только через OLE (`RegisterDragDrop`).
   Загрузчик берёт его `IDropTarget` из свойства окна `OleDropTargetInterface` (в своём процессе, с
   проверкой таблицы методов) и вызывает DragEnter → DragOver → Drop с объектом данных Проводника для
   NKI (`IShellItem` → `BHID_DataObject`) в точке на 3/4 ширины окна — над стойкой инструментов.
4. Ждёт, пока состояние «осядет» (`settle.cpp`): Kontakt всё время меняет несколько байт, поэтому
   изменение считается только больше 256 байт и 1 % размера. Готово, когда размер заметно отличается от
   исходного и `--settle` секунд не менялся заметно.
5. Проверяет формат (u64 длина, u32 1, `hsin`), пишет файл атомарно (`.tmp` + замена) и разбирает экземпляр.
6. DLL Kontakt не выгружается: его потоки переживают компоненты, обычный выход процесса падает. Процесс
   завершается через `TerminateProcess` после записи всех результатов.

`loader.py` запускает загрузчик порциями по `--batch` NKI (`CREATE_NO_WINDOW`, `BELOW_NORMAL`), пишет
задания в stdin отдельным потоком и читает события из stdout. Если процесс оборвался — текущий NKI
помечается «аварийно», остальные уходят в новый процесс; если событий нет дольше `timeout + 60` секунд —
процесс убивается, NKI помечается «завис». Строки не-JSON в stdout (лог Kontakt) пропускаются.
Для окна `load_instruments` сообщает о начале и итоге каждого инструмента (`on_start`, `on_result`) и
принимает `cancel` (пауза): загрузчик сразу останавливается, загруженное остаётся в кэше, отчёт
помечается `cancelled`. stderr загрузчика — в `loader.log` (не больше 5 МБ, одна прошлая копия).

## Контракт
`kontakt-loader --plugin <Kontakt.vst3> [--timeout 120] [--settle 3] [--show] [--no-process]`.
- stdin, UTF-8: строка на задание `<путь к .nki>\t<куда записать состояние>` (в путях Windows не бывает табуляций).
- stdout, строки JSON: `{"event":"ready","plugin","version"}`, `{"event":"start","nki"}`,
  `{"event":"result","nki","status","bytes","seconds","error"}`, `{"event":"done","ok","failed"}`,
  при ошибке запуска `{"event":"fatal","error"}`. `status`: `ok`, `no_drop_target`, `rejected`,
  `unchanged`, `timeout`, `error`. Диагностика — в stderr.
- Коды выхода: 0 — все задания `ok`; 1 — есть ошибки; 2 — неверные аргументы; 3 — плагин не загрузился.

Опции `warm`/`refresh`: `--plugin` (по умолчанию найденный Kontakt), `--loader` (рядом с программой или
`native/build/bin/Release`; переменная `KONTAKT_FXCHAINS_LOADER`), `--timeout 120`, `--settle 3`, `--batch 20`.
Поиск Kontakt: версии 8, затем 7; `%LOCALAPPDATA%\Native Instruments\Kontakt <N>\komplete.db3` и
`Kontakt <N>.vst3` в `%COMMONPROGRAMFILES%\VST3` или `%LOCALAPPDATA%\Programs\Common\VST3`.

Сборка: `cmake -S native -B native/build -G "Visual Studio 18 2026" -A x64` и
`cmake --build native/build --config Release`; SDK — в `native/third_party/vst3sdk`
(`git clone --depth 1 https://github.com/steinbergmedia/vst3sdk` + подмодули base, pluginterfaces, public.sdk, cmake).

## Граничные случаи и ошибки
- Нет файла NKI — `error` «NKI file not found», остальные задания продолжаются.
- Редактор не дал приёмник за 20 секунд — `no_drop_target`; приёмник отказал — `rejected`.
- Состояние не изменилось или вернулось к исходному — `unchanged`; менялось до таймаута — `timeout`.
- Kontakt не запустился (нет класса, нет модуля) — `fatal`, `LoaderError` в Python, код 2.
- Падение Kontakt при запуске (до первого задания) — `LoaderError` со ссылкой на `loader.log`.
- Ctrl+C — процесс загрузчика убивается, уже записанные состояния остаются.

## Проверка
Вручную: `kontakt-fxchains warm --only "Orchestral Percussion X3M/Melodic/Marimba" -v` → «готово»; в кэше
появился файл `1_8_…kontaktblob`; `build` → цепочка открывается в REAPER с Marimba.
Проверено 2026-12-13/14 на Kontakt 8.8.0: CSW Solo Piccolo, CSS 1st Violins, Nucleus Timpani Hit и Sustained
Roll, Strezov Marimba и Percussion Essentials Cymbals — все `ok`, REAPER открывает собранные цепочки.
Полный прогон 2026-12-14: 272 NKI из 5 библиотек — все `ok`, около 9 секунд на инструмент, 14 запусков
загрузчика по 20 NKI.

Автотесты: `loader_tests.cpp` — разбор заданий, JSON-вывод и экранирование, проверка формата состояния,
решение «осело» (рывок, шум, второй рывок, таймаут без изменений, таймаут в изменениях, откат);
`test_loader.py` — поиск Kontakt 8/7, порции, ошибки по-русски, падение, зависание, отказ запуска, отмена.

## История изменений
- 2026-12-14 — первая версия: проба на CSW Piccolo, затем пакетный режим и замена Eclectic.
- 2026-12-14 — события по инструменту и пауза для окна; ограничение `loader.log`.
