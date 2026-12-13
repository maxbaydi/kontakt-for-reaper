# Сборка и выпуск

**Статус:** active
**Модули:** packaging/build.ps1, packaging/kontakt-fxchains.spec, packaging/installer.iss, packaging/make_icon.py, packaging/collect_licenses.py, packaging/gui_entry.py, packaging/cli_entry.py, packaging/auto_entry.py, packaging/README.txt, packaging/THIRD_PARTY_NOTICES.txt, LICENSE
**Тесты:** проверки внутри `packaging/build.ps1` (ctest, ruff, mypy, pytest, пробный запуск собранного exe); `pwsh packaging/build.ps1`

## Назначение
Готовый установщик для пользователей без Python и инструментов разработки: запустил
`KontaktForREAPER-Setup-<версия>.exe`, нажал «Далее» — открылось окно, «Добавить в REAPER». Для тех, кто
предпочитает без установки, — zip с той же программой.

## Для пользователя
- Установщик: ставит программу в профиль пользователя (`%LOCALAPPDATA%\Programs\Kontakt for REAPER`) без прав
  администратора, создаёт ярлык в меню «Пуск» (и по желанию на рабочем столе), в конце открывает окно
  ([app-window.md](app-window.md)). Если в системе нет WebView2, предлагает страницу загрузки Microsoft.
- Обновление программы: запустить установщик новой версии поверх; при открытии окно само перепропишет
  автообновление в REAPER на новую копию.
- Удаление: «Параметры → Приложения → Kontakt for REAPER → Удалить». Автообновление убирается из REAPER,
  уже созданные цепочки и кэш остаются (полностью стереть — `kontakt-fxchains.exe uninstall --purge` до удаления).
- Zip: распаковать, запустить `KontaktForREAPER.exe`.
- Где взять: страница выпусков GitHub `maxbaydi/kontakt-for-reaper` (установщик и zip); описание для людей —
  `README.md` (английский) и `README.ru.md` с GIF и скриншотами из `docs/media/`.

## Как это работает
`packaging/build.ps1` (из любой папки, PowerShell 7):
0. Если VST3 SDK ещё нет, клонирует `steinbergmedia/vst3sdk` (тег `v3.8.1_build_84`, подмодули base,
   pluginterfaces, public.sdk, cmake) в `native/third_party/vst3sdk` (нужен git).
1. CMake собирает `native/` (Visual Studio 2026, x64, Release) и запускает `loader_tests` через ctest.
2. ruff, mypy (strict) и pytest по всему проекту; любая ошибка останавливает сборку.
3. Иконка `build\icon.ico` (`make_icon.py`, без сторонних библиотек), затем PyInstaller по
   `kontakt-fxchains.spec`: три exe в одной папке с общей средой выполнения — `KontaktForREAPER.exe`
   (окно), `kontakt-fxchains.exe` (консоль) и `kontakt-fxchains-auto.exe` (без окна, его запускает REAPER).
   Шаблоны, `lua/startup.lua` и страница окна (`gui/web`) встраиваются как данные пакета.
4. Рядом кладутся `kontakt-loader.exe`, `LICENSE`, `README.txt` и `THIRD_PARTY_NOTICES.txt`: вводная часть
   (что вложено, товарные знаки), полный текст лицензии VST3 SDK и тексты лицензий вложенных пакетов окна
   (pywebview, pythonnet, clr_loader, cffi, pycparser, bottle, proxy_tools, typing_extensions) и самого
   Python — их добавляет `collect_licenses.py` из метаданных установленных пакетов.
5. Пробный запуск: `--help`, наличие окна и его страницы, `install` во временную папку `build\smoke-reaper`.
6. Архив `dist\kontakt-fxchains-<версия>-win64.zip`; версия — `kontakt_fxchains.__version__`.
7. Inno Setup 6 (`C:\InnoSetup6` или Program Files) собирает `dist\KontaktForREAPER-Setup-<версия>.exe` по
   `installer.iss`: русский и английский мастер, установка без прав администратора, запуск окна в конце,
   при удалении — `kontakt-fxchains.exe uninstall`.

Почему onedir, а не один exe: фоновая проверка запускается при каждом старте REAPER, а однофайловый
exe каждый раз распаковывает среду во временную папку (лишние 1–2 секунды и запись на диск).
В собранной версии программа ищет загрузчик рядом с собой (`sys.frozen`), а `install` прописывает в
скрипт запуска путь к `kontakt-fxchains-auto.exe`.

## Контракт
- Вход: исходники, `native/third_party/vst3sdk` (VST3 SDK 3.8.1 с подмодулями base, pluginterfaces,
  public.sdk, cmake), Python 3.12 с pywebview 6, pytest, ruff, mypy, pyinstaller 6; Inno Setup 6.
- Выход: `dist\KontaktForREAPER-Setup-<версия>.exe` (около 15 МБ), `dist\kontakt-fxchains\` и
  `dist\kontakt-fxchains-<версия>-win64.zip`; служебное — в `build\`.
- Код выхода: 0 — пакет собран; иначе — исключение с названием упавшего шага.
- Лицензии: код проекта — MIT (`LICENSE`); VST3 SDK — MIT; Kontakt не входит в пакет.

## Граничные случаи и ошибки
- Нет SDK и нет git или сети — шаг «get VST3 SDK» падает; положить SDK вручную по [kontakt-loader.md](kontakt-loader.md).
- У вложенного пакета нет файла лицензии и в метаданных не MIT — `collect_licenses.py` останавливает сборку.
- Падает любая проверка — сборка останавливается до PyInstaller, старый `dist` не меняется.
- Антивирус и SmartScreen могут задержать первый запуск: exe и установщик не подписаны (подпись — решение
  владельца, нужен сертификат).
- Нет Inno Setup — установщик не собирается, остальное собирается, в выводе предупреждение.
- Только Windows x64; macOS требует другого загрузчика.

## Проверка
Вручную: `pwsh packaging/build.ps1` → «== done: …zip»; в `dist\kontakt-fxchains` есть три exe, лицензии,
README и `_internal\kontakt_fxchains\{templates,lua}`; `kontakt-fxchains.exe install --reaper-dir <тест>`
пишет в `startup.lua` команду с `kontakt-fxchains-auto.exe`.
Проверено 2026-12-14: сборка прошла все шаги, архив 10,6 МБ; 1.1 — установщик 15 МБ, `THIRD_PARTY_NOTICES.txt`
68 КБ с 10 лицензиями; установка поверх прежней копии без вопросов (`/VERYSILENT`).

## История изменений
- 2026-12-14 — первая версия: PyInstaller onedir, два exe, загрузчик и лицензии в архиве.
- 2026-12-14 — 1.1: окно `KontaktForREAPER.exe`, иконка, установщик Inno Setup без прав администратора.
- 2026-12-14 — публикация на GitHub: README с GIF, полные тексты лицензий в пакете, SDK скачивается сборкой.
