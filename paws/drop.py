from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
import tempfile
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote, urlparse

from . import textdrop

ACCEPTED = (".manifest", ".lua", ".key")
TICKET_NAME = re.compile(r"^(?:encryptedTicket|ticket)_(\d+)\.yaml$")
MAX_TICKET_BYTES = 64 * 1024
BUILD_HINT = re.compile(r"(?i)slssteam|headcrab|ticketforge|paws")
# what a *built* release actually contains. github's auto-generated "source code" archive for
# SLSsteam is named SLSsteam-<tag>.zip too, so matching on the name alone called a pile of
# .cpp files an installable build - it has to be the compiled artefacts that count
BUILD_ARTIFACTS = (".so", ".dll", ".dylib")
BUILD_DIRS = ("bin/", "tools/", "res/")
SOURCE_MARKERS = (".cpp", ".c", ".h", ".hpp", "cmakelists.txt", "makefile", ".gitignore", ".github/")


def _listed_by_tool(p: Path) -> list[str]:
    """python can't read a .rar without another dependency, but 7z and bsdtar both can"""
    seven = shutil.which("7z") or shutil.which("7zz")
    command = [seven, "l", "-slt", str(p)] if seven else ["bsdtar", "-tf", str(p)]
    if not seven and not shutil.which("bsdtar"):
        return []
    try:
        output = subprocess.run(command, capture_output=True, text=True, errors="replace", timeout=60).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    if seven:
        return [line[7:] for line in output.splitlines() if line.startswith("Path = ")]
    return output.splitlines()


def _member_names(p: Path) -> list[str]:
    """every path inside an archive, whatever kind it is. returns [] if it can't be read"""
    from .sls.archive import is_archive, is_tar_name

    lowered = p.name.lower()
    if lowered.endswith(".rar"):
        return _listed_by_tool(p)
    if lowered.endswith(".zip"):
        try:
            with zipfile.ZipFile(p) as z:
                return [info.filename for info in z.infolist()]
        except Exception:
            return []
    if lowered.endswith((".7z", ".7zip")):
        try:
            import py7zr

            with py7zr.SevenZipFile(p) as z:
                return list(z.getnames())
        except Exception:
            return []
    if is_archive(p) or is_tar_name(lowered):
        try:
            import tarfile

            with tarfile.open(p) as t:
                return [m.name for m in t.getmembers()]
        except Exception:
            return []
    return []


def _is_game_bundle(p: Path) -> bool:
    return any(name.lower().endswith(ACCEPTED) for name in _member_names(p))


def _looks_like_build(p: Path) -> bool:
    """only a real build: compiled artefacts or a release layout. never a source tarball, and
    never a bundle of .lua/.key/.manifest (those are game data, not a program)"""
    names = _member_names(p)
    if not names:
        return False
    if any(name.lower().endswith(ACCEPTED) for name in names):
        return False
    if any(name.lower().endswith(SOURCE_MARKERS) for name in names):
        return False
    lowered = [name.lower().lstrip("./") for name in names]
    if any(name.endswith(BUILD_ARTIFACTS) for name in lowered):
        return True
    # a release is often wrapped in one top folder, which stage_inner unwraps on install
    return any(name.startswith(BUILD_DIRS) or name.partition("/")[2].startswith(BUILD_DIRS) for name in lowered)


def is_ticket_file(p: Path) -> bool:
    return bool(TICKET_NAME.match(p.name))


def _ticket_zip(p: Path) -> dict | None:
    """a zip of ticket data: configs.user.ini (GSE / GBE, optionally under steam_settings) and/or
    SLSsteam's cache yamls. -> {"appid": str|None, "ini": str|None, "yaml": [(name, text)]} or None"""
    if p.suffix.lower() != ".zip":
        return None
    try:
        with zipfile.ZipFile(p) as archive:
            names = [n for n in archive.namelist() if not n.endswith("/")]
            ini = next((n for n in names if Path(n).name.lower() == "configs.user.ini"), None)
            yamls = [n for n in names if TICKET_NAME.match(Path(n).name)]
            if ini is None and not yamls:
                return None
            appid = None
            appid_txt = next((n for n in names if Path(n).name.lower() == "steam_appid.txt"), None)
            if appid_txt is not None:
                appid = archive.read(appid_txt).decode(errors="replace").strip() or None
            if not appid and p.stem.isdigit():
                appid = p.stem
            rows = [(Path(n).name, archive.read(n).decode(errors="replace")) for n in yamls]
            if not appid:
                for name, _text in rows:
                    found = TICKET_NAME.match(name)
                    if found:
                        appid = found.group(1)
                        break
            return {
                "appid": appid,
                "ini": archive.read(ini).decode(errors="replace") if ini else None,
                "yaml": rows,
            }
    except (OSError, zipfile.BadZipFile):
        return None


def _plugin_zip_lua(p: Path) -> bytes | None:
    """the single .lua in a shared plugin export, or None when this isn't one"""
    try:
        with zipfile.ZipFile(p) as archive:
            luas = [n for n in archive.namelist() if n.lower().endswith(".lua") and not n.endswith("/")]
            if len(luas) != 1:
                return None
            return archive.read(luas[0])
    except (OSError, zipfile.BadZipFile):
        return None


def is_plugin_file(p: Path) -> bool:
    """a SLSsteam plugin (including a .zip export), never a game's depot-key .lua"""
    from .sls import plugins

    try:
        if p.suffix.lower() == ".lua":
            return plugins.is_plugin_lua(p)
        if p.suffix.lower() == ".zip":
            data = _plugin_zip_lua(p)
            return data is not None and plugins.is_plugin_bytes(data)
    except OSError:
        pass
    return False


def _token_to_path(tok):
    tok = tok.strip()
    if len(tok) > 1 and tok[0] == tok[-1] and tok[0] in "\"'":  # a quoted path that reached us whole
        tok = tok[1:-1]
    if tok.startswith("file://"):  # file managers hand over percent encoded uris
        tok = unquote(urlparse(tok).path)
        if os.name == "nt" and re.match(r"/[A-Za-z]:", tok):  # file:///C:/x -> /C:/x -> C:/x
            tok = tok[1:]
    return Path(tok).expanduser()


def _zip_looks_like_build(p):
    return _looks_like_build(p)


def build_zip_from_text(text: str) -> Path | None:
    paths = paths_in(text)
    if len(paths) != 1:
        return None
    p = paths[0]
    if p.suffix.lower() != ".zip" or not p.is_file():
        return None
    return p if _zip_looks_like_build(p) else None


REPO_LINK = re.compile(r"^https?://[^/\s]*(github|gitlab|codeberg|gitea|forgejo)[^/\s]*/[^/\s]+/[^/\s]+")
ARCHIVE_LINK = re.compile(r"^https?://\S+\.(zip|7z)(\?\S*)?$", re.I)
LIST_SUFFIXES = (".txt", ".csv", ".list")
MAX_LIST_BYTES = 1024 * 1024


def _sevenzip_looks_like_build(p):
    try:
        import py7zr

        with py7zr.SevenZipFile(p) as archive:
            names = archive.getnames()
    except Exception:
        return bool(BUILD_HINT.search(p.name))
    return any(n.lower().endswith(".so") or BUILD_HINT.search(n) for n in names)


def build_source_from_text(text):
    """another build of sls or headcrab: a .zip/.7z that looks like one, or a link to its repo or archive"""
    one = text.strip()
    if "\n" in one.replace("\r", "\n"):
        return None
    if re.match(r"^(https?://|git@)\S+$", one):
        if ARCHIVE_LINK.match(one) or REPO_LINK.match(one) or one.startswith("git@") or one.endswith(".git"):
            return one
        return None
    zipped = build_zip_from_text(text)
    if zipped is not None:
        return str(zipped)
    paths = paths_in(text)
    if len(paths) == 1 and paths[0].suffix.lower() == ".7z" and paths[0].is_file():
        return str(paths[0]) if _sevenzip_looks_like_build(paths[0]) else None
    return None


def list_file_text(text):
    """a .txt of app ids or a saved dlc page dropped on the window, as the text inside"""
    paths = paths_in(text)
    if not paths:
        return None
    parts = []
    for p in paths:
        try:
            if p.suffix.lower() not in LIST_SUFFIXES or not p.is_file() or p.stat().st_size > MAX_LIST_BYTES:
                return None
            parts.append(p.read_text(errors="replace"))
        except OSError:
            return None
    return "\n".join(parts)


def is_bare_id(text: str) -> bool:
    return bool(re.fullmatch(r"\s*\d+\s*", text))


def _split(line):
    """windows hands a dropped file over as text - quoted by cmd, single or double quoted by powershell,
    several of them on one line - and its paths are full of backslashes posix shlex would eat as escapes"""
    if os.name != "nt":
        return shlex.split(line)
    from .windows.args import split_paths

    return split_paths(line)


def paths_in(text: str) -> list[Path]:
    out = []
    for line in text.replace("\r", "\n").split("\n"):
        line = line.strip().strip("\x00")
        if not line:
            continue
        try:
            toks = _split(line)
        except ValueError:
            toks = [line]
        out.extend(_token_to_path(t) for t in toks)
    return out


def dropped_files(text: str) -> list[Path] | None:
    from .sls.archive import is_archive

    paths = paths_in(text)
    if not paths:
        return None
    from .manifest.bundle import bundle_files

    for p in paths:
        try:
            if p.is_dir() and bundle_files(p):  # a game's folder of .lua/.manifest files, dropped whole
                continue
            if not p.is_file():
                return None
            if p.suffix.lower() in ACCEPTED or is_ticket_file(p):
                continue
            # .zip/.7z/.tar.* all carry bundles in the wild - read the contents rather than
            # trusting the extension, or a .pkg.tar.zst would look like an accepted drop and
            # then quietly do nothing
            if is_archive(p) and (_is_game_bundle(p) or is_plugin_file(p) or _ticket_zip(p) is not None):
                continue
            return None
        except OSError:
            return None
    if any(is_ticket_file(p) for p in paths) and not all(is_ticket_file(p) for p in paths):
        return None
    seen = []
    for p in paths:
        if p not in seen:
            seen.append(p)
    return seen


@dataclass
class DropResult:
    ok: bool
    title: str
    lines: list[str] = field(default_factory=list)


def import_any(paths: list[Path]) -> DropResult:
    if paths and all(is_ticket_file(p) for p in paths):
        return import_tickets(paths)
    if paths and all(_ticket_zip(p) is not None for p in paths):
        return import_ticket_zips(paths)
    if paths:
        looks_like_plugin = [is_plugin_file(p) for p in paths]
        if all(looks_like_plugin):
            return import_plugins(paths)
        if any(looks_like_plugin):
            return DropResult(False, "mixed drop", ["a plugin .lua and game data can't be added in one drop"])
    return import_files(paths)


def import_plugins(paths: list[Path]) -> DropResult:
    """plugin-style .lua (a dropped download.lua included) goes to SLSsteam's plugins, not the game config"""
    from .sls import SlsError, plugins

    saved = []
    problems = []
    for p in paths:
        try:
            got = plugins.import_plugin(p, enabled=True)
            saved.append(got.name)
        except (SlsError, OSError, ValueError) as error:
            problems.append(f"{p.name}: {error}")
    if not saved:
        return DropResult(False, "no plugin installed", problems or ["nothing there looked like a plugin"])
    lines = [", ".join(saved), "SLSsteam loads them the next time steam starts", *problems]
    return DropResult(not problems, f"installed {', '.join(saved)}", lines)


def import_tickets(paths: list[Path]) -> DropResult:
    from .sls import tickets

    saved = []
    problems = []
    for p in paths:
        appid = TICKET_NAME.match(p.name).group(1)
        try:
            if p.stat().st_size > MAX_TICKET_BYTES:
                problems.append(f"{p.name}: too big to be a ticket")
                continue
            tk = tickets.save_ticket(appid, p.read_text())
            saved.append(tk.filename)
        except (OSError, ValueError, UnicodeDecodeError) as error:
            problems.append(f"{p.name}: {error}")
    if not saved:
        return DropResult(False, "no tickets added", problems or ["nothing there looked like a ticket"])
    title = f"added {len(saved)} ticket{'s' if len(saved) != 1 else ''}"
    return DropResult(not problems, title, [", ".join(saved), *problems])


def import_ticket_zips(paths: list[Path]) -> DropResult:
    """a zip with configs.user.ini and/or cache yamls goes straight into the ticket cache, overwriting
    what's there (the old copy is backed up first)"""
    from .sls import tickets

    saved, problems = [], []
    for p in paths:
        got = _ticket_zip(p)
        if got is None:
            problems.append(f"{p.name}: not a ticket zip")
            continue
        if got["ini"]:
            parsed = tickets.parse_ticket_text(got["ini"])
            if parsed is None:
                problems.append(f"{p.name}: configs.user.ini has no steam id and ticket in it")
            elif not got["appid"]:
                problems.append(
                    f"{p.name}: read configs.user.ini, but which game? add steam_appid.txt to the zip or name it <appid>.zip"
                )
            else:
                steam_id, payload, encrypted = parsed
                try:
                    saved.append(tickets.make_ticket_file(got["appid"], steam_id, payload, encrypted).filename)
                except ValueError as error:
                    problems.append(f"{p.name}: {error}")
        for name, text in got["yaml"]:
            found = TICKET_NAME.match(name)
            if not found:
                continue
            try:
                saved.append(tickets.save_ticket(found.group(1), text).filename)
            except ValueError as error:
                problems.append(f"{name}: {error}")
    if not saved:
        return DropResult(False, "no tickets added", problems or ["nothing there looked like ticket data"])
    title = f"added {len(saved)} ticket{'s' if len(saved) != 1 else ''}"
    return DropResult(not problems, title, [", ".join(saved), *problems])


def import_files(paths: list[Path]) -> DropResult:
    from .games import apply_plan, plan_from_bundle
    from .games.background import name_rows
    from .manifest.bundle import ManifestBundle

    gone = [p for p in paths if not p.exists()]
    if gone:
        return DropResult(False, "file not found", [str(p) for p in gone])
    bundle = ManifestBundle()
    problems = []
    warnings = []
    tmp = None
    from .sls.archive import is_archive

    for p in paths:
        try:
            if p.is_dir():
                bundle.add_folder(p)
            elif is_archive(p):
                if tmp is None:
                    tmp = Path(tempfile.gettempdir()) / f"paws-unz-{os.getpid()}-{p.stem}"
                bundle.add_archive(p, tmp)
            else:
                bundle.add_file(p)
        except Exception as error:
            problems.append(f"{p.name}: couldn't read it ({error})")
    try:
        plan = plan_from_bundle(bundle)
        # a .key we couldn't pin to one depot is a warning, not a failure: everything else in
        # the drop is still fine, and the key simply doesn't get written
        for _ in bundle.unpaired_keys():
            warnings.append("a .key didn't name its depot and nothing in the drop said which one it was for: drop its .lua with it")
        changes = plan.changes()
        if not changes:
            return DropResult(False, "nothing to add", problems or warnings or ["those files didn't have anything paws can use"])
        result = apply_plan(plan)
        name_rows()
    except Exception as error:
        return DropResult(False, "couldn't add it", [str(error), *problems])
    finally:
        if tmp is not None:
            shutil.rmtree(tmp, ignore_errors=True)
    counts = plan.counts()
    what = ", ".join(f"{n} to {target}" for target, n in sorted(counts.items()))
    via = " from " + paths[0].name if len(paths) == 1 and (paths[0].is_dir() or is_archive(paths[0])) else ""
    title = f"added {plan.name or plan.appid}{via}" if plan.appid else "added"
    # a missing config.vdf / depotcache is the user's steam not being installed (or SLSsteam
    # not being there), not a failure of this drop - the config.yaml rows really were written.
    # showing that as a red cross made every drop look broken
    soft = [e for e in result["errors"] if e.startswith(("config.vdf:", "depotcache:"))]
    hard = [e for e in result["errors"] if e not in soft]
    lines = [what, *hard, *soft, *problems, *warnings]
    return DropResult(not hard, title, lines)


def wants_text(parsed, focus_is_input: bool = False, focus_is_textarea: bool = False, text: str = "") -> bool:
    if focus_is_textarea:
        return False
    if parsed.kind == "depots":
        return True
    if parsed.kind == "dlc" and parsed.items:
        return True
    if is_bare_id(text) and parsed.items and not focus_is_input:
        return True
    if not textdrop.is_multiline(text):
        return False
    return len(parsed.items) >= 2 and not focus_is_input


def import_text(parsed, lookup: bool = False) -> DropResult:
    from .games import apply_bulk, lookup_names, plans_from

    if parsed.kind == "depots":
        return DropResult(False, "that's a depot list", ["those ids are depots, not apps: nothing added"])
    if not parsed.items:
        return DropResult(False, "no app ids found", ["nothing in that text looked like an app id"])
    names = lookup_names([i.id for i in parsed.items if not i.name]) if lookup else {}
    plans = plans_from(parsed, names)
    try:
        result = apply_bulk(plans)
    except Exception as error:
        return DropResult(False, "couldn't add them", [str(error)])
    from .games.background import name_rows

    name_rows()
    n = len(parsed.items)
    new = result.get("added", 0)
    if parsed.kind == "dlc" and parsed.base_id:
        base = parsed.base_name or parsed.base_id
        title = f"added {n} DLC to {base}" if new else f"{base}: nothing new"
        lines = [f"base game {parsed.base_id}", f"{new} new entr{'y' if new == 1 else 'ies'} written"]
    else:
        title = f"added {n} app(s)" if new else "nothing new"
        lines = [f"{new} new entr{'y' if new == 1 else 'ies'} written"]
    if not new:
        lines.append("everything in that text was already in your config")
    lines += result["errors"]
    return DropResult(not result["errors"], title, lines)
