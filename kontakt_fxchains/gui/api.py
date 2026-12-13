"""The logic behind the window (see gui/web): what was found, what is left to do, the run, pause, closing.

The page calls these methods through pywebview's js_api; each returns plain JSON-able data. Nothing here
needs a window, so it is tested directly. A run holds the same lock as the background update and the
command line, so they never load the same instruments twice.
"""

from __future__ import annotations

import math
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .. import fxfolders
from ..autoupdate import AutoPaths, exclusive_lock, resolve_template
from ..blobcache import BlobCache
from ..builder import build_all
from ..catalog import CatalogError, Instrument, exclude_libraries, load_catalog
from ..i18n import TEXTS, duration, size, t
from ..install import default_command, install, uninstall
from ..loader import KontaktInstall, LoadReport, default_loader, load_instruments
from ..paths import BUNDLED_TEMPLATES, DATA_DIR, cache_dir, find_template
from ..rfxchain import Template
from ..settings import (
    Environment,
    Settings,
    _system_ui_language,
    estimate,
    find_environment,
    interface_language,
    is_reaper_dir,
    kontakt_from_plugin,
)

Choose = Callable[[str, str], str | None]  # (kind, title) -> chosen path or None when cancelled


def _no_dialog(kind: str, title: str) -> str | None:
    return None


class Api:
    def __init__(
        self,
        *,
        data_dir: Path = DATA_DIR,
        find: Callable[[Settings], Environment] = find_environment,
        load: Callable[..., LoadReport] = load_instruments,
        loader: Callable[[], Path] = default_loader,
        reaper_running: Callable[[], bool] = fxfolders.reaper_running,
        installer: Callable[[Path, str], object] = install,
        uninstaller: Callable[[Path], object] | None = None,
        command: Callable[[], str] = default_command,
        bundled: Path = BUNDLED_TEMPLATES,
        choose: Choose = _no_dialog,
        system_language: Callable[[], int] = _system_ui_language,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._data = data_dir
        self._find = find
        self._load = load
        self._loader = loader
        self._reaper_running = reaper_running
        self._installer = installer
        self._uninstaller = uninstaller or (lambda reaper: uninstall(reaper, data_dir))
        self._command = command
        self._bundled = bundled
        self._choose = choose
        self._system_language = system_language
        self._clock = clock
        self._guard = threading.Lock()
        self._cancel = threading.Event()
        self._thread: threading.Thread | None = None
        self._window: Any = None
        self._job = self._idle_job()
        # (library, chain is current) per instrument; reading thousands of NKIs takes about a second,
        # so it is kept until a run, or another Kontakt or REAPER, can change it
        self._readiness: tuple[tuple[str, ...], list[tuple[str, bool]]] | None = None
        self._hook_checked = False

    # ----------------------------------------------------------------- what the page shows

    def state(self, error: str | None = None) -> dict[str, Any]:
        settings = Settings.load(self._data)
        lang = interface_language(settings, self._system_language)
        found = self._find(settings)
        kontakt, reaper = found.kontakt, found.reaper_dir
        if not self._hook_checked and reaper is not None:
            self._hook_checked = True
            if settings.autoupdate:  # point REAPER's startup script at this installed copy
                self._installer(reaper, self._command())
        libraries: list[dict[str, Any]] = []
        todo = 0
        if kontakt is not None:
            try:
                libraries, todo = self._libraries(kontakt, reaper, settings)
            except CatalogError as exc:
                error = error or t(lang, "error", message=exc)
        return {
            "lang": lang,
            "texts": TEXTS[lang],
            "kontakt": {
                "found": kontakt is not None,
                "label": t(lang, "kontakt", version=kontakt.version) if kontakt else t(lang, "kontakt_missing"),
                "path": str(kontakt.plugin) if kontakt else None,
            },
            "reaper": {
                "found": reaper is not None,
                "path": str(reaper) if reaper else None,
                "running": bool(reaper) and self._reaper_running(),
            },
            "libraries": libraries,
            "todo": todo,
            "estimate": self._estimate(lang, todo),
            "autoupdate": settings.autoupdate,
            "error": error,
            "job": self.progress(),
        }

    def _instruments(self, kontakt: KontaktInstall, reaper: Path | None) -> list[tuple[str, bool]]:
        template_file = find_template(kontakt.version, self._data, self._bundled)
        key = (str(kontakt.database), str(reaper), str(template_file))
        if self._readiness is not None and self._readiness[0] == key:
            return self._readiness[1]
        instruments = load_catalog(kontakt.database)
        ready: set[str] = set()
        if reaper is not None and template_file is not None:
            cache = BlobCache(cache_dir(kontakt.version, self._data))
            plan = build_all(instruments, cache, Template.load(template_file), self._out(reaper), dry_run=True)
            ready = set(plan.unchanged)
        view = [(inst.library, inst.key in ready) for inst in instruments]
        self._readiness = (key, view)
        return view

    def _libraries(
        self, kontakt: KontaktInstall, reaper: Path | None, settings: Settings
    ) -> tuple[list[dict[str, Any]], int]:
        excluded = {name.lower() for name in settings.excluded_libraries}
        groups: dict[str, dict[str, Any]] = {}
        todo = 0
        for library, ready in self._instruments(kontakt, reaper):
            selected = library.lower() not in excluded
            group = groups.setdefault(library, {"name": library, "count": 0, "ready": 0, "selected": selected})
            group["count"] += 1
            if ready:
                group["ready"] += 1
            elif selected:
                todo += 1
        return sorted(groups.values(), key=lambda group: str(group["name"]).lower()), todo

    def _estimate(self, lang: str, todo: int) -> str | None:
        if not todo:
            return None
        guess = estimate(todo)
        return t(lang, "estimate", count=todo, time=duration(lang, guess.minutes), size=size(lang, guess.megabytes))

    @staticmethod
    def _out(reaper: Path) -> Path:
        return reaper / "FXChains" / "Kontakt"

    # ----------------------------------------------------------------- choices

    def set_library(self, name: str, selected: bool) -> dict[str, Any]:
        settings = Settings.load(self._data)
        others = [lib for lib in settings.excluded_libraries if lib.lower() != name.lower()]
        settings.excluded_libraries = others if selected else [*others, name]
        settings.save(self._data)
        return self.state()

    def set_all_libraries(self, selected: bool) -> dict[str, Any]:
        settings = Settings.load(self._data)
        kontakt = self._find(settings).kontakt
        names: set[str] = set()
        if not selected and kontakt is not None:
            names = {library for library, _ in self._instruments(kontakt, self._find(settings).reaper_dir)}
        settings.excluded_libraries = sorted(names, key=str.lower)
        settings.save(self._data)
        return self.state()

    def set_autoupdate(self, enabled: bool) -> dict[str, Any]:
        settings = Settings.load(self._data)
        settings.autoupdate = bool(enabled)
        settings.save(self._data)
        reaper = self._find(settings).reaper_dir
        if reaper is not None:
            if settings.autoupdate:
                self._installer(reaper, self._command())
            else:
                self._uninstaller(reaper)
        return self.state()

    def choose_reaper(self) -> dict[str, Any]:
        settings = Settings.load(self._data)
        lang = interface_language(settings, self._system_language)
        chosen = self._choose("folder", t(lang, "choose_reaper_title"))
        if not chosen:
            return self.state()
        if not is_reaper_dir(Path(chosen)):
            return self.state(error=t(lang, "invalid_reaper"))
        settings.reaper_dir = Path(chosen)
        settings.save(self._data)
        return self.state()

    def choose_kontakt(self) -> dict[str, Any]:
        settings = Settings.load(self._data)
        lang = interface_language(settings, self._system_language)
        chosen = self._choose("folder", t(lang, "choose_kontakt_title"))
        if not chosen:
            return self.state()
        for version in (8, 7):
            plugin = Path(chosen) / f"Kontakt {version}.vst3"
            if kontakt_from_plugin(plugin) is not None:
                settings.kontakt_plugin, settings.kontakt_db = plugin, None
                settings.save(self._data)
                return self.state()
        return self.state(error=t(lang, "invalid_kontakt"))

    # ----------------------------------------------------------------- the run

    @staticmethod
    def _idle_job() -> dict[str, Any]:
        return {
            "phase": "idle", "done": 0, "total": 0, "current": None, "libraries": [], "loaded": 0,
            "failed": [], "folders": None, "reaper_running": False, "message": None, "close_requested": False,
            "started": 0.0,
        }  # fmt: skip

    def progress(self) -> dict[str, Any]:
        with self._guard:
            job = dict(self._job)
            job["libraries"] = [dict(lib) for lib in self._job["libraries"]]
            job["failed"] = [list(item) for item in self._job["failed"]]
        job["eta_minutes"] = self._eta(job)
        lang = interface_language(Settings.load(self._data), self._system_language)
        eta = job["eta_minutes"]
        job["eta_text"] = t(lang, "remaining", time=duration(lang, max(1, eta))) if eta is not None else None
        del job["started"]
        return job

    def _eta(self, job: dict[str, Any]) -> int | None:
        if job["phase"] != "running" or not job["total"]:
            return None
        done, left = int(job["done"]), int(job["total"]) - int(job["done"])
        if not done:
            return estimate(left).minutes
        per_instrument = (self._clock() - float(job["started"])) / done
        return math.ceil(per_instrument * left / 60)

    def _update(self, **values: Any) -> None:
        with self._guard:
            self._job.update(values)

    def start(self) -> dict[str, Any]:
        if self._thread is not None and self._thread.is_alive():
            return self.progress()
        self._cancel.clear()
        with self._guard:
            self._job = self._idle_job()
            self._job.update(phase="running", started=self._clock())
        self._thread = threading.Thread(target=self._run, name="kontakt-fxchains run", daemon=True)
        self._thread.start()
        return self.progress()

    def pause(self) -> dict[str, Any]:
        self._cancel.set()
        return self.progress()

    def wait(self, timeout: float | None = None) -> None:
        if self._thread is not None:
            self._thread.join(timeout)

    def _run(self) -> None:
        settings = Settings.load(self._data)
        lang = interface_language(settings, self._system_language)
        try:
            with exclusive_lock(self._data / "autoupdate.lock") as locked:
                if not locked:
                    self._update(phase="error", message=t(lang, "busy"))
                    return
                self._work(settings, lang)
        except Exception as exc:  # shown in the window instead of a traceback
            self._update(phase="error", message=t(lang, "error", message=exc))
        finally:
            self._readiness = None  # chains may have changed

    def _work(self, settings: Settings, lang: str) -> None:
        found = self._find(settings)
        kontakt, reaper = found.kontakt, found.reaper_dir
        if kontakt is None or reaper is None:
            self._update(phase="error", message=t(lang, "kontakt_missing" if kontakt is None else "reaper_missing"))
            return
        out, ini = self._out(reaper), reaper / "reaper-fxfolders.ini"
        paths = AutoPaths(self._data, out, ini, reaper / "kontakt-fxchains-track.chunk", self._bundled)
        template_file = resolve_template(paths, kontakt.version)
        if template_file is None:
            self._update(phase="error", message=t(lang, "need_template"))
            return
        template = Template.load(template_file)
        instruments = exclude_libraries(load_catalog(kontakt.database), settings.excluded_libraries)
        cache = BlobCache(cache_dir(kontakt.version, self._data))
        plan = build_all(instruments, cache, template, out, dry_run=True)
        wanted = set(plan.missing) | set(plan.stale)
        todo = [inst for inst in instruments if inst.key in wanted]
        totals: dict[str, int] = {}
        for inst in todo:
            totals[inst.library] = totals.get(inst.library, 0) + 1
        self._update(
            total=len(todo),
            libraries=[{"name": name, "done": 0, "total": count} for name, count in totals.items()],
        )
        report = LoadReport()
        if todo:
            report = self._load(
                todo, cache, loader=self._loader(), plugin=kontakt.plugin, tag=str(kontakt.version),
                on_start=self._started, on_result=self._finished, cancel=self._cancel,
            )  # fmt: skip
        cache.rescan()
        build_all(instruments, cache, template, out)
        folders = fxfolders.sync_folders(instruments, out, ini, reaper_running=self._reaper_running)
        self._update(
            phase="paused" if report.cancelled else "done",
            loaded=len(report.loaded),
            folders=folders.status,
            reaper_running=self._reaper_running(),
            current=None,
        )

    def _started(self, inst: Instrument) -> None:
        self._update(current=inst.display_name)

    def _finished(self, inst: Instrument, reason: str | None) -> None:
        with self._guard:
            self._job["done"] += 1
            for lib in self._job["libraries"]:
                if lib["name"] == inst.library:
                    lib["done"] += 1
            if reason is not None:
                self._job["failed"].append([inst.key, reason])

    # ----------------------------------------------------------------- window

    def closing(self) -> bool:
        """The window's close button: True closes; while running, ask the page to confirm first."""
        if self._thread is not None and self._thread.is_alive():
            self._update(close_requested=True)
            return False
        return True

    def close(self, force: bool = False) -> bool:
        if force:
            self._cancel.set()
            if self._window is not None:
                threading.Thread(target=self._window.destroy, daemon=True).start()
            return True
        self._update(close_requested=False)
        return False

    def minimize(self) -> None:
        if self._window is not None:
            self._window.minimize()
