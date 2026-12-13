"""Command line: status, warm, build, refresh, folders, capture-template, autoupdate, install, uninstall."""

from __future__ import annotations

import argparse
import re
import sys
import time
from pathlib import Path

from . import fxfolders
from .autoupdate import AutoPaths, exclusive_lock, run_autoupdate
from .blobcache import BlobCache, Status
from .builder import DEFAULT_OUT, BuildReport, build_all
from .catalog import CatalogError, Instrument, exclude_libraries, load_catalog, matches
from .i18n import t
from .install import default_command, install, uninstall
from .loader import LoaderError, LoadReport, default_loader, find_kontakt, load_instruments
from .paths import BUNDLED_TEMPLATES, DATA_DIR, REAPER_CHUNK, REAPER_DIR, cache_dir, find_template, template_name
from .rfxchain import Template, TemplateError
from .settings import Settings, find_environment, interface_language, is_reaper_dir, rotate_log


def _parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--db", type=Path, help="база библиотек Kontakt (komplete.db3); по умолчанию — найденного Kontakt"
    )
    common.add_argument(
        "--cache", type=Path, help="кэш состояний Kontakt; по умолчанию %%LOCALAPPDATA%%\\kontakt-fxchains"
    )
    common.add_argument("--out", type=Path, default=DEFAULT_OUT, help="папка цепочек (FXChains\\Kontakt)")
    common.add_argument("--template", type=Path, help="шаблон блока Kontakt (JSON); по умолчанию — для версии Kontakt")
    common.add_argument(
        "--only",
        action="append",
        default=[],
        help="маска по пути цепочки, например 'Nucleus/*Timpani*' (можно повторять)",
    )
    common.add_argument(
        "--fxfolders", type=Path, default=fxfolders.DEFAULT_INI, help="папки браузера FX REAPER (reaper-fxfolders.ini)"
    )
    common.add_argument("-v", "--verbose", action="store_true", help="перечислять инструменты в отчёте")
    build_opts = argparse.ArgumentParser(add_help=False)
    build_opts.add_argument("--dry-run", action="store_true", help="только показать, что изменится")
    build_opts.add_argument("--force", action="store_true", help="переписать все цепочки, и чужие файлы тоже")
    build_opts.add_argument("--no-folders", action="store_true", help="не обновлять папки браузера FX")
    warm_opts = argparse.ArgumentParser(add_help=False)
    warm_opts.add_argument("--plugin", type=Path, help="Kontakt .vst3; по умолчанию — найденный")
    warm_opts.add_argument("--loader", type=Path, help="kontakt-loader.exe; по умолчанию — рядом с программой")
    warm_opts.add_argument("--timeout", type=float, default=120.0, help="секунд на один инструмент")
    warm_opts.add_argument("--settle", type=float, default=3.0, help="секунд без изменений состояния = загружен")
    warm_opts.add_argument("--batch", type=int, default=20, help="инструментов на один запуск загрузчика")

    parser = argparse.ArgumentParser(
        prog="kontakt-fxchains", description="Инструменты Kontakt (.nki) как FX-цепочки REAPER (.RfxChain)."
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status", parents=[common], help="что загружено и какие цепочки актуальны")
    sub.add_parser("build", parents=[common, build_opts], help="собрать цепочки из уже загруженных состояний")
    sub.add_parser("warm", parents=[common, warm_opts], help="загрузить недостающие инструменты в Kontakt")
    sub.add_parser("refresh", parents=[common, build_opts, warm_opts], help="warm + build: после обновления библиотек")
    sub.add_parser("folders", parents=[common], help="обновить папки браузера FX (REAPER должен быть закрыт)")
    capture = sub.add_parser("capture-template", help="шаблон из чанка дорожки REAPER с пустым Kontakt")
    capture.add_argument("--chunk", type=Path, default=REAPER_CHUNK, help="файл от lua/dump_kontakt_template.lua")
    capture.add_argument("--output", type=Path, help="куда записать шаблон; по умолчанию — в данные программы")
    auto = sub.add_parser("autoupdate", help="фоновое обновление (запускается REAPER при старте)")
    auto.add_argument("--reaper-dir", type=Path, help="папка ресурсов REAPER (её передаёт скрипт запуска REAPER)")
    setup = sub.add_parser("install", help="обновлять инструменты автоматически при каждом запуске REAPER")
    setup.add_argument(
        "--reaper-dir", type=Path, help="папка ресурсов REAPER; по умолчанию — найденная или выбранная в окне"
    )
    setup.add_argument(
        "--command", dest="command_line", help="команда фонового обновления (по умолчанию — эта программа)"
    )
    remove = sub.add_parser("uninstall", help="убрать автообновление из REAPER")
    remove.add_argument(
        "--reaper-dir", type=Path, help="папка ресурсов REAPER; по умолчанию — найденная или выбранная в окне"
    )
    remove.add_argument("--purge", action="store_true", help="удалить и цепочки, папки браузера, кэш")
    return parser


def _resolve(args: argparse.Namespace) -> None:
    """Fill paths the user did not give from the installed Kontakt."""
    needs_plugin = args.command in ("warm", "refresh") and args.plugin is None
    if args.db is None or args.cache is None or args.template is None or needs_plugin:
        kontakt = find_environment(Settings.load(DATA_DIR)).kontakt
        if kontakt is None:
            raise LoaderError("не найден Kontakt 8 или 7: нужны плагин VST3 и база библиотек komplete.db3")
        args.db = args.db or kontakt.database
        args.cache = args.cache or cache_dir(kontakt.version)
        args.template = args.template or find_template(kontakt.version) or BUNDLED_TEMPLATES / template_name(8)
        if args.command in ("warm", "refresh"):
            args.plugin = args.plugin or kontakt.plugin
    if args.command in ("warm", "refresh"):
        match = re.search(r"(\d+)", args.plugin.stem)
        args.tag = match.group(1) if match else "0"
        args.loader = args.loader or default_loader()
    if not args.template.is_file():
        raise TemplateError(
            f"нет шаблона {args.template.name}: запустите в REAPER lua/dump_kontakt_template.lua и capture-template"
        )


def _list(title: str, items: list[str] | list[tuple[str, str]], verbose: bool) -> None:
    if not items:
        return
    print(f"{title}: {len(items)}")
    if verbose or title.startswith("Ошиб"):
        for item in items:
            print("   ", item if isinstance(item, str) else f"{item[0]} — {item[1]}")


def _print_build(report: BuildReport, verbose: bool, dry_run: bool) -> None:
    verb = "будет записано" if dry_run else "записано"
    print(f"Цепочек {verb}: {len(report.written)}, без изменений: {len(report.unchanged)}")
    _list("Инструмент ещё не загружен (нужен warm)", report.missing, verbose)
    _list("Инструмент обновился, цепочка старая (нужен refresh)", report.stale, verbose)
    removed = "Удалено лишних цепочек (NKI удалён или сменилась раскладка)" if not dry_run else "Будет удалено"
    _list(removed, report.removed, verbose)
    _list("Ошибки", report.errors, verbose)


def _print_load(report: LoadReport, verbose: bool) -> None:
    print(f"Загружено инструментов: {len(report.loaded)}")
    _list("Ошибки загрузки", report.failed, verbose)


def _plural(count: int, one: str, few: str, many: str) -> str:
    tail = count % 100
    if 11 <= tail <= 14:
        return f"{count} {many}"
    return f"{count} {one if tail % 10 == 1 else few if 2 <= tail % 10 <= 4 else many}"


def _print_folders(result: fxfolders.FolderSync) -> None:
    folders = _plural(result.folders, "папка", "папки", "папок")
    size = f"{folders}, {_plural(result.items, 'цепочка', 'цепочки', 'цепочек')}"
    if result.status == "updated":
        print(f"Папки браузера FX обновлены: {size}")
    elif result.status == "unchanged":
        print(f"Папки браузера FX: актуальны ({size})")
    elif result.status == "reaper-running":
        print("Папки браузера FX не обновлены: REAPER запущен. Закройте REAPER и выполните команду folders.")
    else:
        print(f"Папки браузера FX: нужно обновить ({size}); выполните folders при закрытом REAPER")


def _sync_folders(args: argparse.Namespace, instruments: list[Instrument], dry_run: bool = False) -> int:
    result = fxfolders.sync_folders(
        instruments, args.out, args.fxfolders, reaper_running=fxfolders.reaper_running, dry_run=dry_run
    )
    _print_folders(result)
    return 1 if result.status == "reaper-running" else 0


def _status(args: argparse.Namespace, instruments: list[Instrument], cache: BlobCache) -> int:
    chosen = [inst for inst in instruments if matches(inst, args.only)]
    counts = dict.fromkeys(Status, 0)
    for inst in chosen:
        counts[cache.lookup(inst.nki_path).status] += 1
    report = build_all(instruments, cache, Template.load(args.template), args.out, only=args.only, dry_run=True)
    print(f"Инструментов в Kontakt: {len(chosen)}")
    print(
        f"Загружено: {counts[Status.FRESH]} актуальных, {counts[Status.STALE]} устаревших, "
        f"{counts[Status.MISSING]} ещё нет"
    )
    print(f"Цепочек актуальных: {len(report.unchanged)} (папка {args.out})")
    _list("Можно собрать сейчас (build)", report.written, args.verbose)
    _list("Инструмент ещё не загружен (нужен warm)", report.missing, args.verbose)
    _list("Инструмент обновился, цепочка старая (нужен refresh)", report.stale, args.verbose)
    _list("Лишние цепочки (будут удалены при build)", report.removed, args.verbose)
    _list("Ошибки", report.errors, args.verbose)
    _sync_folders(args, instruments, dry_run=True)
    return 0


def _run(args: argparse.Namespace) -> int:
    if args.command == "capture-template":
        template = Template.from_track_chunk(args.chunk.read_text(encoding="utf-8"))
        output = args.output or DATA_DIR / "templates" / template_name(find_kontakt().version)
        template.dump(output, source=f"REAPER track chunk {args.chunk.name}")
        print(f"Шаблон записан: {output}")
        return 0
    if args.command == "autoupdate":
        return _autoupdate(args)
    if args.command in ("install", "uninstall") and args.reaper_dir is None:
        args.reaper_dir = find_environment(Settings.load(DATA_DIR)).reaper_dir or REAPER_DIR  # portable too
    if args.command == "install":
        script = install(args.reaper_dir, args.command_line or default_command())
        print(f"Автообновление установлено: {script}. Перезапустите REAPER.")
        return 0
    if args.command == "uninstall":
        notes = uninstall(
            args.reaper_dir, DATA_DIR, purge=args.purge, out=args.reaper_dir / "FXChains" / "Kontakt",
            fxfolders_ini=args.reaper_dir / "reaper-fxfolders.ini",
        )  # fmt: skip
        for note in notes:
            print(note)
        print("Автообновление убрано." + (" Цепочки и данные удалены." if args.purge else ""))
        return 0

    _resolve(args)
    instruments = exclude_libraries(load_catalog(args.db), Settings.load(DATA_DIR).excluded_libraries)
    cache = BlobCache(args.cache)
    if args.command == "status":
        return _status(args, instruments, cache)
    with exclusive_lock(DATA_DIR / "autoupdate.lock") as locked:
        if not locked:
            print(
                "Ошибка: идёт фоновое обновление, запущенное REAPER; повторите позже (ход — в status)",
                file=sys.stderr,
            )
            return 3
        return _change(args, instruments, cache)


def _change(args: argparse.Namespace, instruments: list[Instrument], cache: BlobCache) -> int:
    """warm, build, refresh, folders: run under the same lock as the background update."""
    if args.command == "folders":
        return _sync_folders(args, instruments)

    code = 0
    if args.command in ("warm", "refresh"):
        loaded = load_instruments(
            [inst for inst in instruments if matches(inst, args.only)],
            cache,
            loader=args.loader,
            plugin=args.plugin,
            tag=args.tag,
            batch=args.batch,
            timeout=args.timeout,
            settle=args.settle,
            progress=print,
        )
        _print_load(loaded, args.verbose)
        code = 1 if loaded.failed else 0
    if args.command in ("build", "refresh"):
        cache.rescan()
        report = build_all(
            instruments, cache, Template.load(args.template), args.out, only=args.only, dry_run=args.dry_run,
            force=args.force,
        )  # fmt: skip
        _print_build(report, args.verbose, args.dry_run)
        code = max(code, 1 if report.errors else 0)
        if not args.no_folders:
            code = max(code, _sync_folders(args, instruments, dry_run=args.dry_run))
    return code


def _utf8_streams() -> None:
    """Pipes and files get UTF-8, line by line; a real console already gets Unicode from Python."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None and not stream.isatty():
            reconfigure(encoding="utf-8", errors="replace", line_buffering=True)


def main(argv: list[str] | None = None) -> int:
    _utf8_streams()
    args = _parser().parse_args(argv)
    try:
        return _run(args)
    except (CatalogError, LoaderError, TemplateError, OSError) as exc:
        print(f"Ошибка: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("Прервано.", file=sys.stderr)
        return 130


def _autoupdate(args: argparse.Namespace) -> int:
    """Runs from REAPER without a console: every outcome goes to the log and the status file."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    log = DATA_DIR / "autoupdate.log"
    rotate_log(log, 1_000_000)
    settings = Settings.load(DATA_DIR)
    lang = interface_language(settings)
    reaper_dir = args.reaper_dir if is_reaper_dir(args.reaper_dir) else find_environment(settings).reaper_dir
    if reaper_dir is not None and is_reaper_dir(args.reaper_dir) and settings.reaper_dir != reaper_dir:
        settings.reaper_dir = reaper_dir  # remember the REAPER that runs us (portable installs too)
        settings.save(DATA_DIR)
    status = DATA_DIR / "status.txt"
    try:
        kontakt = find_environment(settings).kontakt
        if kontakt is None:
            raise LoaderError(t(lang, "kontakt_missing"))
        if reaper_dir is None:
            raise LoaderError(t(lang, "reaper_missing"))
        if not settings.autoupdate:
            line, failures, code = "disabled", [], 0
        else:
            loader_exe = default_loader()

            def load(instruments: list[Instrument], cache: BlobCache, plugin: Path, tag: str) -> LoadReport:
                return load_instruments(instruments, cache, loader=loader_exe, plugin=plugin, tag=tag)

            paths = AutoPaths(
                DATA_DIR, reaper_dir / "FXChains" / "Kontakt", reaper_dir / "reaper-fxfolders.ini",
                reaper_dir / "kontakt-fxchains-track.chunk", BUNDLED_TEMPLATES,
            )  # fmt: skip
            summary = run_autoupdate(paths, kontakt, load=load, exclude=settings.excluded_libraries, lang=lang)
            line = f"{summary.state}: {summary.message or '-'}"
            failures = [f"  {key} — {reason}" for key, reason in summary.failed]
            code = 0
    except Exception as exc:  # the user only sees the status line in REAPER's console
        line, failures, code = f"error: {exc}", [], 2
        status.write_text(f"{int(time.time())}\t{t(lang, 'status_error', message=exc)}\n", encoding="utf-8")
    with open(log, "a", encoding="utf-8") as handle:
        handle.write(time.strftime("%Y-%m-%d %H:%M:%S ") + line + "\n" + "".join(f + "\n" for f in failures))
    print(line)
    return code
