#!/bin/sh
# paws installer, any linux. no root, nothing outside ur home.
#
#   git clone https://github.com/one-eyed-queen/paws && cd paws && ./scripts/install.sh
#
# makes a private python env in ~/.local/share/paws/venv, installs paws in it and links
# `paws` into ~/.local/bin. same on arch, debian, ubuntu, mint, pop, kali, parrot, fedora, opensuse,
# void, gentoo, steamos and friends (steamos / bazzite keep / read-only, this never touches it).
# keep the folder u cloned, `paws update` pulls new versions from it.
#
# options: --dry-run  --no-desktop  --no-alias  --no-font  --no-download-plugin  --riced  --minimal  --prefix DIR  --bin DIR  --python PATH  --help
# the look: --riced is the full thing, --minimal is plain text and leaves out the pictures, art, mini games and pillow. it asks if you skip both.
set -eu

SRC=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
PREFIX="${XDG_DATA_HOME:-$HOME/.local/share}/paws"
BIN="$HOME/.local/bin"
PYTHON=""
DRY=0
DESKTOP=1
ALIAS=1
FONT=1
PLUGIN=1
TYPE="${PAWS_TYPE:-}"

say() { printf '%s\n' "$*"; }
die() { printf '\n  %sx%s paws installer: %s\n' "$RED" "$RESET" "$*" >&2; exit 1; }
run() { if [ "$DRY" = 1 ]; then say "  would run: $*"; else "$@"; fi; }

# ---- how the installer looks ------------------------------------------------------------------
if [ -t 1 ] && [ -z "${NO_COLOR:-}" ]; then
    BOLD=$(printf '\033[1m')
    DIM=$(printf '\033[2m')
    CYAN=$(printf '\033[36m')
    GREEN=$(printf '\033[32m')
    RED=$(printf '\033[31m')
    YELLOW=$(printf '\033[33m')
    RESET=$(printf '\033[0m')
else
    BOLD=""; DIM=""; CYAN=""; GREEN=""; RED=""; YELLOW=""; RESET=""
fi
case "${LC_ALL:-${LC_CTYPE:-${LANG:-}}}" in
    *[Uu][Tt][Ff]-8* | *[Uu][Tt][Ff]8*) OK="✓"; POINT="›"; BULLET="·"; RULE="─" ;;
    *) OK="ok"; POINT=">"; BULLET="·"; RULE="-" ;;
esac

rule() {
    n="${1:-50}"
    out=""
    while [ "$n" -gt 0 ]; do out="$out$RULE"; n=$((n - 1)); done
    printf '  %s%s%s\n' "$DIM" "$out" "$RESET"
}
kv() { printf '  %s%-12s%s %s\n' "$DIM" "$1" "$RESET" "$2"; }
step_begin() {
    if [ "$DRY" = 1 ]; then
        printf '  %s[%s/%s]%s %s\n' "$CYAN" "$1" "$2" "$RESET" "$3"
    else
        printf '  %s[%s/%s]%s %-14s ' "$CYAN" "$1" "$2" "$RESET" "$3"
    fi
}
step_ok() { printf '%s%s%s%s\n' "$GREEN" "$OK" "$RESET" "${1:+ $1}"; }
step_note() { printf '%s!%s %s\n' "$YELLOW" "$RESET" "$*"; }

while [ $# -gt 0 ]; do
    case "$1" in
        --dry-run) DRY=1 ;;
        --no-desktop) DESKTOP=0 ;;
        --no-alias) ALIAS=0 ;;
        --no-font) FONT=0 ;;
        --no-download-plugin) PLUGIN=0 ;;
        --riced) TYPE=riced ;;
        --minimal) TYPE=minimal ;;
        --prefix) shift; [ $# -gt 0 ] || die "--prefix needs a folder"; PREFIX="$1" ;;
        --bin) shift; [ $# -gt 0 ] || die "--bin needs a folder"; BIN="$1" ;;
        --python) shift; [ $# -gt 0 ] || die "--python needs a path"; PYTHON="$1" ;;
        -h|--help) sed -n '2,12p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) die "unknown option: $1 (try --help)" ;;
    esac
    shift
done

[ -f "$SRC/pyproject.toml" ] || die "run this from a paws checkout ($SRC has no pyproject.toml)"
[ "$(id -u)" -ne 0 ] || die "run it as your normal user, not root (paws lives in your home)"

# ---- a python that's new enough (3.9+) ----------------------------------------------------------
py_ok() { "$1" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' >/dev/null 2>&1; }

if [ -z "$PYTHON" ]; then
    for cand in python3.14 python3.13 python3.12 python3.11 python3.10 python3.9 python3 python; do
        if command -v "$cand" >/dev/null 2>&1 && py_ok "$cand"; then PYTHON=$(command -v "$cand"); break; fi
    done
fi
[ -n "$PYTHON" ] || die "need python 3.9 or newer. install one with your package manager (python3, or python3.11 on older distros)"
py_ok "$PYTHON" || die "$PYTHON is older than 3.9"

# ---- header + what's about to happen ------------------------------------------------------------
printf '\n  %s%spaws%s %s%s%s SLSsteam manager installer\n' "$BOLD" "$CYAN" "$RESET" "$DIM" "$BULLET" "$RESET"
rule 50
say "  no root needed $BULLET everything stays in your home"

if [ -z "$TYPE" ] && [ "$DRY" = 0 ] && ( : </dev/tty ) 2>/dev/null; then
    printf '\n  %sLook%s\n' "$BOLD" "$RESET"
    say "    1  riced    pictures, banner, ascii art"
    say "    2  minimal  plain text, your own colours"
    printf '  pick [1]: '
    read -r answer </dev/tty || answer=""
    case "$answer" in 2* | m* | M*) TYPE=minimal ;; esac
fi
[ -n "$TYPE" ] || TYPE=riced

printf '\n'
kv python "$PYTHON ($("$PYTHON" -c 'import sys; print("%d.%d.%d" % sys.version_info[:3])'))"
kv source "$SRC"
kv environment "$PREFIX/venv"
kv command "$BIN/paws"
kv look "$TYPE"
command -v git >/dev/null 2>&1 || kv note "git isn't installed, \`paws update\` won't work until it is"

VENV="$PREFIX/venv"
printf '\n'

# ---- 1. the private environment ------------------------------------------------------------------
step_begin 1 5 environment
if [ "$DRY" = 1 ]; then
    run mkdir -p "$PREFIX" "$BIN"
    run "$PYTHON" -m venv "$VENV"
else
    mkdir -p "$PREFIX" "$BIN"
    if ! "$PYTHON" -m venv "$VENV" >/dev/null 2>&1; then
        rm -rf "$VENV"
        hint="install the venv module for your python"
        if command -v apt >/dev/null 2>&1; then hint="sudo apt install python3-venv (debian, ubuntu, mint, pop, kali, parrot)"; fi
        die "couldn't create a python environment. $hint, then run this again"
    fi
    step_ok
fi

# ---- 2. paws itself ------------------------------------------------------------------------------
step_begin 2 5 install
if [ "$TYPE" = riced ]; then SPEC="$SRC[riced]"; else SPEC="$SRC"; fi
if [ "$DRY" = 1 ]; then
    run "$VENV/bin/python" -m pip install --quiet --disable-pip-version-check "$SPEC"
else
    if ! "$VENV/bin/python" -m pip install --quiet --disable-pip-version-check "$SPEC"; then
        step_note "pip couldn't install it"
        say "  -> check your internet connection and try again"
        say "     a build error usually names a missing system package (python headers, a C library)"
        say "     an old python can be the cause too: try --python python3.11"
        exit 1
    fi
    if [ "$TYPE" = minimal ]; then (cd / && "$VENV/bin/python" -m paws.riced prune >/dev/null 2>&1 || true); fi
    step_ok
fi

# ---- 3. the command + the desktop bits -------------------------------------------------------------
step_begin 3 5 command
if [ "$DRY" = 1 ]; then
    run ln -sf "$VENV/bin/paws" "$BIN/paws"
else
    ln -sf "$VENV/bin/paws" "$BIN/paws"
    step_ok "$BIN/paws"
fi
if [ "$DESKTOP" = 1 ]; then run "$BIN/paws" desktop; fi
if [ "$ALIAS" = 1 ]; then run "$BIN/paws" alias --install; fi

# ---- 4. the download plugin ---------------------------------------------------------------------
# it runs inside steam, so it can't affect this session. if steam is up and Plugins is already on, or we're offline
# on a 64-bit client, the command says why; the install still succeeds and `paws plugins download` retries later.
step_begin 4 5 downloader
if [ "$PLUGIN" = 0 ]; then
    step_note "skipped (--no-download-plugin)"
elif [ "$DRY" = 1 ]; then
    run "$BIN/paws" plugins download
else
    if "$BIN/paws" plugins download >/dev/null 2>&1; then
        step_ok "owl.lua"
    else
        step_note "not added now, run \`paws plugins download\` later (steam may need closing)"
    fi
fi

# ---- 5. the look --------------------------------------------------------------------------------
step_begin 5 5 look
if [ "$DRY" = 1 ]; then
    run "$BIN/paws" settings type "$TYPE"
else
    CONFIG="${PAWS_CONFIG_DIR:-$HOME/.config/paws}"
    if [ ! -e "$CONFIG/settings.json" ]; then
        mkdir -p "$CONFIG"
        printf '{\n  "type": "%s"\n}\n' "$TYPE" >"$CONFIG/settings.json"
    else
        "$BIN/paws" settings type "$TYPE" >/dev/null
    fi
    step_ok "$TYPE"
fi

if [ "$FONT" = 1 ]; then
    if [ "$DRY" = 1 ]; then sh "$SRC/scripts/install-font.sh" --dry-run; else sh "$SRC/scripts/install-font.sh" || true; fi
fi

# ---- done ----------------------------------------------------------------------------------------
printf '\n'
rule 50
if [ "$DRY" = 1 ]; then
    say "  dry run: nothing was changed"
else
    printf '  %sdone%s %s·%s run: %spaws%s\n' "$GREEN" "$RESET" "$DIM" "$RESET" "$BOLD" "$RESET"
fi
case ":$PATH:" in
    *":$BIN:"*) ;;
    *) say "  note: $BIN isn't on this shell's PATH yet. open a new terminal (or run: $BIN/paws alias --install)" ;;
esac
