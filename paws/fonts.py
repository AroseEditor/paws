"""the symbols (nerd) font the menu icons come from, on every platform.

linux installs it into ~/.local/share/fonts/paws and refreshes the font cache; windows copies
it into the per-user fonts folder and registers it, so it shows up in terminals and editors
without admin. the archive is downloaded once into paws' own cache and reused after that, and
a machine that is offline or not allowed to write the font gets plain symbols instead - the
app always starts, it just says why the icons are plain.
"""

from __future__ import annotations

import lzma
import os
import shutil
import subprocess
import tarfile
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from .paths import paws_home
from .windows import IS_WINDOWS

FONT_URL = "https://github.com/ryanoasis/nerd-fonts/releases/latest/download/NerdFontsSymbolsOnly.tar.xz"
FONT_NAME = "SymbolsNerdFontMono-Regular.ttf"
FAMILY = "Symbols Nerd Font Mono"
ARCHIVE_NAME = "NerdFontsSymbolsOnly.tar.xz"


def url() -> str:
    return os.environ.get("PAWS_FONT_URL") or FONT_URL


@dataclass
class Result:
    ok: bool
    path: Path | None = None
    note: str = ""


def cache_dir() -> Path:
    """where the downloaded archive and the unpacked font live: <paws config>/fonts"""
    return paws_home() / "fonts"


def cached_font() -> Path | None:
    path = cache_dir() / FONT_NAME
    return path if path.exists() else None


def download(progress=None, timeout: float = 60.0) -> Path:
    """fetch the font archive into paws' cache (or reuse the copy already there) and return it"""
    target = cache_dir() / ARCHIVE_NAME
    if target.exists() and target.stat().st_size > 0:
        return target
    cache_dir().mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(url(), headers={"User-Agent": "paws"})
    partial = target.with_suffix(target.suffix + ".part")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response, open(partial, "wb") as out:
            total = int(response.headers.get("Content-Length") or 0)
            done = 0
            while True:
                chunk = response.read(1024 * 128)
                if not chunk:
                    break
                out.write(chunk)
                done += len(chunk)
                if progress is not None and total:
                    progress(done / total)
        partial.replace(target)
    except BaseException:
        partial.unlink(missing_ok=True)
        raise
    return target


def extract(archive: Path, dest: Path | None = None) -> Path:
    """the mono symbols font (and its license) out of the archive, flattened into dest.
    Returns the font's path"""
    dest = dest or cache_dir()
    dest.mkdir(parents=True, exist_ok=True)
    wanted: dict[str, Path] = {}
    with tarfile.open(archive, "r:xz") as tar:
        for member in tar.getmembers():
            if not member.isfile():
                continue
            name = Path(member.name).name
            keep = name == FONT_NAME or name.upper().startswith(("LICENSE", "OFL"))
            if not keep:
                continue
            source = tar.extractfile(member)
            if source is None:
                continue
            out = dest / name
            with source, open(out, "wb") as f:
                shutil.copyfileobj(source, f)
            wanted[name] = out
    font = wanted.get(FONT_NAME)
    if font is None:
        raise OSError(f"{archive.name} has no {FONT_NAME} in it")
    return font


def ensure_cached(progress=None) -> Path:
    """the font file, downloaded and unpacked if this machine doesn't have it yet"""
    font = cached_font()
    if font is not None:
        return font
    return extract(download(progress))


def available() -> bool:
    """whether a nerd font is installed (which is not the same as the terminal using it)"""
    if IS_WINDOWS:
        from .windows import fonts

        try:
            return fonts.installed()
        except OSError:
            return False
    fc = shutil.which("fc-list")
    if not fc:
        return False
    try:
        out = subprocess.run([fc, "family"], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return False
    return out.returncode == 0 and "nerd font" in out.stdout.lower()


def install(progress=None, force: bool = False) -> Result:
    """put the symbols font in place for this user. Never raises for 'no internet' or 'no
    permission': the caller gets ok=False and a line to show, and the app keeps its plain icons"""
    if not force and available():
        return Result(True, None, "a nerd font is already installed")
    try:
        font = ensure_cached(progress)
    except (OSError, ValueError, EOFError, tarfile.TarError, lzma.LZMAError) as error:
        return Result(False, None, f"couldn't fetch the icon font ({error}) - paws uses plain symbols instead")
    try:
        if IS_WINDOWS:
            from .windows import fonts

            ok, note = fonts.install(font)
            return Result(ok, font, note)
        return _install_linux(font)
    except OSError as error:
        return Result(False, font, f"couldn't install the icon font ({error}) - paws uses plain symbols instead")


def _install_linux(font: Path) -> Result:
    directory = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "fonts" / "paws"
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / font.name
    shutil.copy2(font, target)
    for license_file in font.parent.glob("LICENSE*"):
        shutil.copy2(license_file, directory / license_file.name)
    fc_cache = shutil.which("fc-cache")
    if fc_cache:
        try:
            subprocess.run([fc_cache, "-f", str(directory)], capture_output=True, timeout=30)
        except (OSError, subprocess.SubprocessError):
            pass
    return Result(True, target, f"installed the symbols font in {directory} (restart your terminal to see the icons)")
