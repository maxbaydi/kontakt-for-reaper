"""Append the license texts of the bundled Python packages and of Python itself to THIRD_PARTY_NOTICES.txt.

MIT and BSD licenses ask that their text travels with every copy, so build.ps1 runs this on the packaged notices.
Run it with the same Python that PyInstaller used, without -I: pywebview may live in the user site-packages.
usage: python collect_licenses.py <THIRD_PARTY_NOTICES.txt>
"""

from __future__ import annotations

import sys
from importlib import metadata
from pathlib import Path

# The window's runtime (pywebview on Windows and what it pulls in), in the order a reader meets them.
PACKAGES = ["pywebview", "pythonnet", "clr_loader", "cffi", "pycparser", "bottle", "proxy_tools", "typing_extensions"]
LICENSE_NAMES = ("license", "licence", "copying", "notice", "authors")


MIT = """Declared license: MIT ({home}). Copyright (c) {author}.

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated
documentation files (the "Software"), to deal in the Software without restriction, including without limitation
the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and
to permit persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions of
the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO
THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF
CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS
IN THE SOFTWARE."""


def license_files(dist: metadata.Distribution) -> list[Path]:
    found = []
    for file in dist.files or []:
        name = Path(str(file)).name.lower()
        if name.startswith(LICENSE_NAMES) and ".dist-info" in str(file):
            found.append(Path(str(dist.locate_file(file))))
    return sorted(found)


def section(title: str, body: str) -> str:
    return f"\n\n--- {title} ---\n\n{body.strip()}\n"


def collect() -> str:
    parts = []
    for name in PACKAGES:
        dist = metadata.distribution(name)
        files = license_files(dist)
        if files:
            text = "\n\n".join(path.read_text(encoding="utf-8", errors="replace").strip() for path in files)
        elif dist.metadata.get("License") == "MIT":  # e.g. proxy_tools ships no license file, only the field
            text = MIT.format(author=dist.metadata["Author"], home=dist.metadata.get("Home-page", ""))
        else:
            raise SystemExit(f"no license text for {name}")
        parts.append(section(f"{dist.metadata['Name']} {dist.version}", text))
    python_license = Path(sys.base_prefix) / "LICENSE.txt"
    if python_license.is_file():
        version = ".".join(map(str, sys.version_info[:3]))
        parts.append(
            section(
                f"Python {version} (with its bundled OpenSSL, libffi, SQLite, bzip2, xz)",
                python_license.read_text(encoding="utf-8", errors="replace"),
            )
        )
    return "".join(parts)


if __name__ == "__main__":
    target = Path(sys.argv[1])
    target.write_text(target.read_text(encoding="utf-8").rstrip() + collect(), encoding="utf-8")
    print(f"licenses appended to {target}")
