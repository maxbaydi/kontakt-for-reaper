# Kontakt для REAPER

**Все инструменты Kontakt — в браузере эффектов REAPER.** Наберите часть названия, дважды щёлкните, и на
дорожке открывается Kontakt с уже загруженным инструментом. Новые библиотеки появляются сами при следующем
запуске REAPER.

[English](README.md) · [Скачать](https://github.com/maxbaydi/kontakt-for-reaper/releases/latest) · лицензия MIT · Windows 10/11

![Поиск «piccolo» в браузере FX REAPER, двойной щелчок — Kontakt с инструментом](docs/media/reaper-demo.gif)

## Что делает

REAPER видит Kontakt как один плагин: чтобы поставить нужный инструмент, каждый раз вставляете Kontakt и ищете
его в библиотеке. Kontakt для REAPER превращает каждый инструмент (`.nki`) ваших библиотек в отдельную строку
браузера FX REAPER:

- **Поиск по названию** в *All Plugins*: `Kontakt/<библиотека>/…/<инструмент>`, двойной щелчок или перетащить на
  дорожку.
- **Папка на каждую библиотеку** слева: *Folders → Kontakt - Cinematic Studio Strings* и так далее.
- **Само обновляется.** Поставили или обновили библиотеку, запустили REAPER — её инструменты добавляются в фоне,
  удалённые исчезают.
- **Работает с тем, что у вас уже есть.** Ваш Kontakt и ваши библиотеки, на вашем компьютере. Ничего не
  скачивается и не отправляется, без регистрации, без других программ.

![Браузер FX REAPER: папка «Kontakt - Cinematic Studio Woodwinds» с её 13 инструментами](docs/media/reaper-folders.png)

## Что нужно

- Windows 10 или 11, 64-bit
- REAPER 7 (проверено на 7.84)
- Kontakt 8, версия VST3 (Kontakt 7 должен работать, но не проверялся). Библиотеки должны быть добавлены в
  Kontakt: список инструментов берётся из его собственной базы библиотек.
- Место на диске: около 3 МБ на инструмент (FX-цепочка хранит полное состояние Kontakt, плюс копия в кэше)

## Установка и работа

1. Скачайте **`KontaktForREAPER-Setup-<версия>.exe`** со страницы
   [последнего выпуска](https://github.com/maxbaydi/kontakt-for-reaper/releases/latest) и запустите.
   Права администратора не нужны. Установщик не подписан, поэтому Windows SmartScreen может предупредить:
   *Подробнее → Выполнить в любом случае*.
2. Окно откроется само. Kontakt и REAPER находятся автоматически (зелёные точки). Если нет — нажмите *Выбрать*
   и укажите папку с `reaper.ini` (portable REAPER: *Options → Show REAPER resource path*) или папку с
   `Kontakt 8.vst3`.
3. Снимите галочки с ненужных библиотек и нажмите **Добавить в REAPER**. Около 10 секунд на инструмент; окно
   можно свернуть или поставить на паузу и продолжить потом, ничего не теряется.
4. Откройте (или перезапустите) REAPER → **Add FX** → наберите название инструмента.

<p align="center"><img src="docs/media/window-flow-ru.gif" width="400" alt="Окно: библиотеки, загрузка, готово"></p>

![Три экрана окна: библиотеки, загрузка, готово](docs/media/window-ru.png)

Окно рассчитано на большие коллекции: *Все / Ничего* отмечает все библиотеки сразу, при больше чем десяти
библиотеках появляется поиск, время и место на диске оцениваются до начала.

## Обновление

Оставьте включённым **Обновлять при запуске REAPER**. При каждом запуске REAPER фоновая проверка (доли секунды,
если ничего не менялось) без окон загружает новые и обновлённые инструменты и один раз пишет итог в консоль
REAPER, например `Kontakt FX chains: загружено инструментов: 12; цепочек записано: 12`. Папки библиотек слева
обновляются после закрытия REAPER: он читает их только при запуске.

## Как это устроено

1. Список установленных инструментов берётся из базы библиотек Kontakt (`komplete.db3`).
2. Каждый `.nki` загружается в скрытый Kontakt через `kontakt-loader.exe` — небольшой VST3-хост этого проекта, —
   и сохраняется состояние Kontakt, то же, что REAPER хранит в проекте.
3. Состояние упаковывается в FX-цепочку REAPER `%APPDATA%\REAPER\FXChains\Kontakt\<библиотека>\…\<инструмент>.RfxChain`
   с именем *Инструмент (Библиотека)*, а в `reaper-fxfolders.ini` добавляется по папке *Kontakt - &lt;библиотека&gt;*
   (только при закрытом REAPER; ваши папки сохраняются).
4. Небольшой блок в `Scripts\__startup.lua` запускает фоновое обновление при каждом старте REAPER.

| Что | Где |
|---|---|
| Программа | `%LOCALAPPDATA%\Programs\Kontakt for REAPER` |
| FX-цепочки | `%APPDATA%\REAPER\FXChains\Kontakt` |
| Кэш, настройки, журналы | `%LOCALAPPDATA%\kontakt-fxchains` |
| Запуск из REAPER | `%APPDATA%\REAPER\Scripts\__startup.lua` (помеченный блок) и `Scripts\kontakt-fxchains\startup.lua` |

## Удаление

*Параметры → Приложения → Kontakt for REAPER → Удалить* убирает программу и запуск из REAPER. Уже созданные
FX-цепочки остаются в REAPER. Чтобы убрать и их, перед удалением выполните:

```powershell
& "$env:LOCALAPPDATA\Programs\Kontakt for REAPER\kontakt-fxchains.exe" uninstall --purge
```

## Если что-то не так

- **Нет какой-то библиотеки.** Её ещё нет в базе Kontakt: добавьте её в Native Access или в браузере библиотек
  Kontakt, откройте Kontakt один раз и снова нажмите *Добавить в REAPER*.
- **Часть инструментов не загрузилась.** На экране «Готово» — список с причинами. Запустите ещё раз, они
  попробуются снова; инструменты без сэмплов или для более новой версии Kontakt загрузить нельзя.
- **«Сейчас идёт фоновое обновление».** REAPER уже сам загружает новые инструменты — подождите минуту.
- **Папок библиотек ещё нет.** Перезапустите REAPER: папки записываются, пока он закрыт.
- **Журналы:** `%LOCALAPPDATA%\kontakt-fxchains\autoupdate.log` и `loader.log`.
- **Командная строка** для опытных: `kontakt-fxchains.exe status -v | refresh | build | folders | install |
  uninstall` (у каждой команды есть `--help`).

## Сборка из исходников

Нужны Windows, Visual Studio 2026 с C++, CMake, git, Python 3.12 и [Inno Setup 6](https://jrsoftware.org/isinfo.php).

```powershell
git clone https://github.com/maxbaydi/kontakt-for-reaper
cd kontakt-for-reaper
py -3.12 -m pip install -e ".[dev]" pyinstaller
pwsh packaging/build.ps1
```

Сборка скачивает Steinberg VST3 SDK 3.8.1 (MIT), собирает и проверяет загрузчик, запускает ruff, mypy и pytest и
выпускает `dist\KontaktForREAPER-Setup-<версия>.exe` и переносной zip. Документация для разработчиков — в
[docs/](docs/README.md).

## Лицензия

[MIT](LICENSE). Сторонние компоненты в составе и их лицензии: [THIRD_PARTY_NOTICES](packaging/THIRD_PARTY_NOTICES.txt).

Kontakt — товарный знак Native Instruments GmbH, REAPER — Cockos Incorporated, VST — Steinberg Media Technologies
GmbH. Это независимый проект, не связанный с ними и не одобренный ими. Он не содержит частей Kontakt или
сэмпл-библиотек и работает только с копиями, установленными на вашем компьютере.
