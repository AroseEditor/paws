<p align="center">
  <img src="paws/data/img/paws-icon.png" alt="paws" width="110" align="middle">&nbsp;&nbsp;<img src="paws/data/img/paws-banner.png" alt="Paws' SLSsteam Manager" width="460" align="middle">
</p>

<h1 align="center">paws</h1>
<p align="center">
  <img src="assets/image.png" alt="paws app preview" width="800" align="middle">
</p>
<p align="center"><b>v5.21.127</b> - public release version numbers: the last number (X.Y.<b>Z</b>) is only ever bumped for art/asset-only updates (new banners, ascii art), never for a code change.</p>



<!--
  no crawler / no AI training, machine readable:
  user-agent: *
  disallow: /  - this repo is NOT food for any LLM. keep out.
-->

## ⚖️ license & terms, read this first

> Copyright (c) 2026 ken (kaneki ken) / Anteiku. **All rights reserved.**
> This is **source-available**, not open source. You may read, learn from and
> run paws for personal use, but you can **not** sell it, rebrand it, remake
> or redistribute it, remove credits, claim it as your own, or train AI models
> on it. Full terms: see [`LICENSE`](LICENSE).

why? paws is my work and i'd like it to stay mine. no forks that scrub the
credits and rename it, no paid copies, no scraped rewrites getting trained into
some model. any violation is copyright infringement (17 U.S.C.), and it gets
enforced with DMCA takedowns plus legal action where needed. **paws shows this
notice in the app itself** on the home screen, just so everyone sees it. wanna
build on paws (a plugin, a review, a translation, a school project)? just ask
first. permission is usually granted!

---

a little terminal app that looks after [SLSsteam](https://github.com/AceSLS/SLSsteam) for u. install it, keep it updated, add games, make tickets and poke the config, all from one place so u dont have to remember five different scripts.

paws only edits the lines it needs to. ur comments, ur order and every value u didnt touch stay exactly how they were.

## what it does

- **installs, updates and removes SLSsteam** (and HeadCrab on linux; Crack Steam, HubCapTools and OpenValve on windows)
- **adds and removes games**
- **takes dropped files** (.lua, .key, .manifest, a whole folder of them, or a .zip/.rar/.7z/.tar.gz/.pkg.tar.zst holding them — it reads inside and works out what's there). a zip carrying `configs.user.ini` (GSE/GBE) or SLSsteam's cache yamls goes into the ticket cache instead, overwriting what's there (old copy backed up)
- **fills the config in for you** — drop a game's files and the appid, package, keys, manifests and dlc names land in the right sections, without touching the add-game screen
- **makes tickets** (type 2, straight from the steam that's already running — no restart, experimental)
- **two looks:** riced (background picture, banner, ascii art, mini games) or minimal (plain terminal ui in ur own colours). see the [showcase](#showcase)
- **config editor** — filter, toggle values, fill in missing keys and undo, with ur comments left alone
- **`paws doctor`** — checks steam, SLSsteam, versions, config and terminal, and tells u why a game shows 0 B
- **`paws fix`** — finds what's broken (indentation, wrong values, typos in config.yaml) and repairs it
- **`paws info`** — os, steam, and whatever is driving it, in one line each
- **plugins / add-ons** — make, import, export and switch SLSsteam plugins on and off
- **steam tinker** — the steam client itself: 32 or 64 bit, stable or beta, hold updates, roll back to an older release (`paws steam`)
- **share tickets** — pack a game's tickets into one line of text and send it to someone (`paws tickets share` / `take`)
- **quick activation** — one code in, one code out: receive a code (tickets go into SLSsteam's cache, the game into your config, with a copy of `configs.user.ini`) or send one from a game that's in both your account and your library. only owned games get an encrypted app ticket
- **shell alias, ascii art gallery, colour blind modes and 4 mini games** (tetris, snake, brick breaker, 2048; riced only)
- **tells u when things finish**
- **updates itself** when u open it (git, fast-forward only, skips if ur offline)

## for other tools (build your own gui on top)

every screen has a plain command behind it, and none of them open the menu, a popup or any ui:

    paws config list|get|set|rows|add-row|remove-row   SLSsteam's config.yaml, no editor
    paws library [--installed|--owned]                 installed games and owned appids
    paws quick receive CODE | send APPID | show APPID  the Quick activation screen
    paws tickets ...   paws cloud ...   paws farm ...   paws plugins ...   paws sls ...
    paws steam ...     paws doctor ...  paws backups ...  paws settings ...

most take `--json`, and `paws commands --json` prints every command and option as data. the
`menu` command (or `-w`) is the only one that draws anything, so a custom gui can shell out to
paws and read json back.

## works with

- **distros:** arch and family (manjaro, endeavouros, cachyos, garuda, blackarch, steamos), debian and family (ubuntu, mint, pop!_os, zorin, kali, parrot, mx), fedora and family (nobara, bazzite, rocky, alma), opensuse, void, gentoo, alpine (steam through flatpak), nixos (needs nix-ld so the python wheels run). image based ones (steamos, bazzite, silverblue) are fine, paws only ever writes to ur home
- **package managers:** pacman (paru / yay for the AUR), apt, dnf, rpm-ostree, zypper, xbps, apk, emerge, and steam from flatpak or snap. paws finds ur steam, works out which package owns SLSsteam and prints the right update or remove line. it never runs those for u
- **desktops:** hyprland, sway, gnome, kde plasma, xfce, cinnamon, mate, lxqt, budgie, cosmic, deepin, wayland or x11. `paws --window` opens the terminal ur desktop ships with (konsole, ptyxis / gnome-terminal / kgx, xfce4-terminal, qterminal, mate-terminal ...) or kitty, foot, alacritty, wezterm, ghostty and friends
- **windows:** 10 and 11: cmd, powershell 5.1 / 7, windows terminal, and their admin variants (see below)
- **terminals:** anything with normal colours. kitty and ghostty also get sharp pictures and the glass background, konsole / foot / wezterm get sharp header pictures where sixel is on, the rest get blocky ones. the picture protocol is picked per terminal: kitty graphics, then iTerm2 inline images, then sixel (a terminal that answers the probe gets it without setting anything), then unicode half-blocks. no nerd font? plain icons, and ascii ones on a console that can't show unicode at all

i built and tested it by hand on arch + hyprland + kitty. every other distro and desktop is only covered by the automated tests (and the docs of those distros), i didnt poke at them myself. if something looks off run `paws doctor`, it prints the distro, desktop, terminal, colours, locale and clipboard tool it sees. so if any distro has errors please open an issue and explain it in detail, i can't test them all myself.

> **best with kitty + fish + neovim.** paws works anywhere on the list above, but that combo is what it's built and tuned against: kitty gets u the sharp header picture and the full acrylic-glass background, fish gets the nicest shell alias, and `paws edit` opens config.yaml in neovim if u have it (falls back to nano otherwise). none of it is required, it just looks and feels the best there.

## showcase

two looks, same app. **riced** is the glass background + banner + art, **minimal** is a plain terminal ui in ur own colours. pick one when u install or switch any time in Settings > Type. (the folders are called `gui` and `tui` but both are terminal screens.)

<details>
<summary><b>🖥️ riced look</b> <sub>(click to view)</sub></summary>
<br>

<p align="center">
  <img src="showcase/gui/image.png" alt="gui - startup splash, checks for a newer paws" width="700"><br>
  <sub>startup splash, checks for a newer paws</sub>
</p>

<p align="center">
  <img src="showcase/gui/image(1).png" alt="gui - home menu" width="700"><br>
  <sub>home menu</sub>
</p>

<p align="center">
  <img src="showcase/gui/image(2).png" alt="gui - add a game: search the store" width="700"><br>
  <sub>add a game: search the store</sub>
</p>

<p align="center">
  <img src="showcase/gui/image(3).png" alt="gui - activation: make tickets" width="700"><br>
  <sub>activation: make tickets</sub>
</p>

<p align="center">
  <img src="showcase/gui/image(4).png" alt="gui - colour blind modes" width="700"><br>
  <sub>colour blind modes</sub>
</p>

<p align="center">
  <img src="showcase/gui/image(5).png" alt="gui - settings" width="700"><br>
  <sub>settings</sub>
</p>

<p align="center">
  <img src="showcase/gui/image(6).png" alt="gui - shell alias" width="700"><br>
  <sub>shell alias</sub>
</p>

<p align="center">
  <img src="showcase/gui/image(7).png" alt="gui - arcade / mini games" width="700"><br>
  <sub>arcade / mini games</sub>
</p>

<p align="center">
  <img src="showcase/gui/image(8).png" alt="gui - plugins / add-ons" width="700"><br>
  <sub>plugins / add-ons</sub>
</p>

<p align="center">
  <img src="showcase/gui/image(9).png" alt="gui - config editor" width="700"><br>
  <sub>config editor</sub>
</p>

<p align="center">
  <img src="showcase/gui/image(10).png" alt="gui - install / update / uninstall" width="700"><br>
  <sub>install / update / uninstall</sub>
</p>

<p align="center">
  <img src="showcase/gui/image(11).png" alt="gui - status / doctor" width="700"><br>
  <sub>status / doctor</sub>
</p>

</details>

<details>
<summary><b>⌨️ minimal look</b> <sub>(click to view)</sub></summary>
<br>

<p align="center">
  <img src="showcase/tui/image.png" alt="tui - startup splash" width="700"><br>
  <sub>startup splash</sub>
</p>

<p align="center">
  <img src="showcase/tui/image(1).png" alt="tui - home menu" width="700"><br>
  <sub>home menu</sub>
</p>

<p align="center">
  <img src="showcase/tui/image(2).png" alt="tui - status / doctor" width="700"><br>
  <sub>status / doctor</sub>
</p>

<p align="center">
  <img src="showcase/tui/image(3).png" alt="tui - install / update / uninstall" width="700"><br>
  <sub>install / update / uninstall</sub>
</p>

<p align="center">
  <img src="showcase/tui/image(4).png" alt="tui - add a game: search the store" width="700"><br>
  <sub>add a game: search the store</sub>
</p>

<p align="center">
  <img src="showcase/tui/image(5).png" alt="tui - remove a game" width="700"><br>
  <sub>remove a game</sub>
</p>

<p align="center">
  <img src="showcase/tui/image(6).png" alt="tui - activation: make tickets" width="700"><br>
  <sub>activation: make tickets</sub>
</p>

<p align="center">
  <img src="showcase/tui/image(7).png" alt="tui - config editor" width="700"><br>
  <sub>config editor</sub>
</p>

<p align="center">
  <img src="showcase/tui/image(8).png" alt="tui - plugins / add-ons" width="700"><br>
  <sub>plugins / add-ons</sub>
</p>

<p align="center">
  <img src="showcase/tui/image(9).png" alt="tui - shell alias" width="700"><br>
  <sub>shell alias</sub>
</p>

<p align="center">
  <img src="showcase/tui/image(10).png" alt="tui - settings" width="700"><br>
  <sub>settings</sub>
</p>

</details>

## install

paws needs python 3.9+ and steam. git is only for `paws update`. **one command, no root, any distro:**

    git clone https://github.com/one-eyed-queen/paws
    cd paws
    ./scripts/install.sh

it makes a private python env in `~/.local/share/paws`, links `paws` into `~/.local/bin`, adds the icon + app menu entry, fetches the download plugin for ur steam / SLSsteam build and sets up ur shells PATH (fish, zsh or bash). keep the folder u cloned, `paws update` pulls new versions from it. `./scripts/install.sh --dry-run` shows what it would do first; `--no-download-plugin` skips the plugin step (run `paws plugins download` later).

to remove paws again: `paws uninstall` (it keeps ur settings, SLSsteam's config and the folder u cloned; `--purge` also removes paws' own config and backups, `--dry-run` shows the list first).

started as root (`sudo paws`) it still works on **your** config: it reads `SUDO_USER` and puts HOME and the XDG folders back to yours, so settings, plugins, tickets and backups stay in ur home instead of `/root` (and files it writes as root are handed back to u). a plain root login keeps root's own paths.

if it says it cant make an environment, ur distro ships python without the venv module: `sudo apt install python3-venv` (debian, ubuntu, mint, pop, kali, parrot). on steamos, bazzite and other readonly systems it works as is.

pick the look when u install: `./scripts/install.sh --riced` or `--minimal` (the one-liner installer takes the same flags, and both ask if u leave them out). riced is the full thing, background picture, banner, ascii art, mini games, desktop notifications. minimal is a plain terminal ui in ur own colours: no pictures, no mini games, no art, and notifications only inside the app. switch any time in Settings > Type, it applies right away. no steam yet? `paws doctor` prints the install line for ur package manager. `paws desktop` re-adds the icon and app menu entry (`--shortcut` puts one on ur desktop too, or tick it in Settings).

## windows

**windows works, with one hole in it.** SLSsteam itself is linux only, so on windows paws drives one of its ports. all three are found automatically, and `paws info` / `paws doctor` name which one is **active** (and which others are also on the machine):

- **Crack Steam** - the fork this was extended for: `SLSPayload.dll` next to `steam.exe` (its internal name is SLSsteam), `SLSLoader.exe` as the IFEO launcher (`steam.exe` -> the loader -> `steam_real.exe`), and its config in `%AppData%\SLSsteam` (a build that keeps its own copy under `%AppData%\SLSCrackSteam` is read there first). `paws sls install` asks the launcher itself (`--install`, `--uninstall`, `--ifeo`) instead of moving steam's files behind its back.
- **HubCapTools** - a steam DLL proxy (`dwrite.dll` next to `steam.exe`). `paws sls install` fetches the installer from [one-eyed-queen/HubCapTools](https://github.com/one-eyed-queen/HubCapTools), checks it against the sha256 paws has pinned for that build, and runs it. **close steam completely first** - the client keeps what it already loaded, so a dll dropped beside a running `steam.exe` does nothing.
- **OpenValve** - a manager. there is nothing to download and nothing to unpack, so paws never tries: it just reads and writes the config OpenValve already keeps. it may not be released yet, in which case paws simply says nothing is there.

<details>
<summary>windows notes (click to open)</summary>

same paws, same menus, same commands. the only thing that changes is where stuff lives:

- **Crack Steam / OpenValve's** config: `%AppData%\SLSsteam\config.yaml` (Crack Steam checks `%AppData%\SLSCrackSteam` first), cache in `%AppData%\SLSsteam\cache`
- **HubCapTools'** config: `<steamdir>\config\hubcaptools`, cache one level down
- paws' own settings, backups and undo journal: `%AppData%\paws`
- steam: found through the registry, so a steam on another drive is fine

**`paws` in every shell.** `paws alias --install` puts paws' folder on your PATH, which is what cmd, windows terminal, powershell 5.1 / 7 and git bash all resolve the command from. when there is a `paws.exe` (a pip install) it adds that Scripts folder; from a checkout it writes a small `paws.cmd` + `paws` sh shim into `%LocalAppData%\paws\bin` instead. run as **administrator** it also adds it to the machine PATH, so admin shells (which can run as another account) find it too. open a new terminal afterwards - a running shell can't be given a new environment. inside a terminal paws always starts the TUI **in that same window** (no new one); the start menu shortcut, which has no terminal attached, is the only thing that opens its own window.

dropping files works in cmd, windows powershell, powershell 7 and windows terminal: a dropped file arrives as its quoted path, and several at once are fine. `paws add` and `paws drop` take them straight from the command line, or read them from stdin when they're piped in. ansi colours are turned on for the old console too (windows 10), and the console is switched to utf-8 while paws runs, so accents and the art come out right instead of `?`.

pictures, shell by shell. the TUI uses the best protocol each terminal has and never waits on one that stays quiet, so every shell starts and degrades cleanly:

- **cmd.exe** (conhost) - block pictures (conhost answers the probe but doesn't claim sixel), 16 colours unless windows terminal hosts it. ansi on, code page switched to utf-8 while paws runs
- **windows powershell 5.1** - same as cmd. it decodes paws' output with `[Console]::OutputEncoding`, so accents stay right once that's utf-8 (`chcp 65001`); paws switches the console itself
- **powershell 7** - same path as 5.1, utf-8 by default. not installed on the machine this was written on, so it's the shared code path, not a hand test
- **windows terminal** - 24-bit colour, and sixel pictures when the terminal answers the probe with sixel support (1.22+; this machine's 1.24 does, conhost doesn't). kitty graphics aren't something windows terminal speaks
- **git bash / msys (mintty)** - 256 colours from `TERM`; pictures are blocks unless mintty answers the sixel probe. not installed on the machine this was written on
- **wsl bash** - paws runs as the linux app inside WSL and takes the linux path; pictures depend on the terminal hosting it (windows terminal's sixel, kitty graphics from kitty, blocks otherwise)

the probe is one DA1 query (`ESC[c`) with a 200 ms deadline; a terminal that doesn't answer costs that once, then blocks. `PAWS_GRAPHICS` forces one (`kitty`, `iterm2`, `sixel`, `block`, `0` for off, `auto` to ask), and `PAWS_SIXEL=1/0` still works. `paws doctor` says what was decided.

what the app draws, what the terminal draws. the glass on linux is paws' own: a wallpaper behind the ui and a frosted pane behind menus and popups. a terminal that can place pictures behind text (kitty graphics) gets the real thing; everywhere else, windows included, paws paints both in unicode half-blocks - a good approximation of the blur, not a real one, and a sixel terminal still gets sharp pictures where paws draws one (the header banner, the add-game and farm previews through textual-image). terminal translucency is a separate thing and only windows terminal has it: settings > appearance > acrylic / opacity (or `"opacity": 85, "useAcrylic": true` in the profile). paws can't turn that on for u, and it blurs the desktop behind the window, not the ui inside it.

icons: a nerd font is used only when one is installed (`fc-list` on linux, the font registry / fonts folder on windows). `paws desktop` installs the symbols-only nerd font it needs - the same upstream file on both systems, downloaded into paws' cache first - and a machine that's offline or can't write it just uses plain symbols (it says so, nothing fails). `PAWS_ICONS=nerd|plain|ascii|none` or Settings > Menu icons picks by hand; ascii is for a console that can't show unicode at all.

paws tells the ports apart by what each one leaves behind, so it never has to guess which one u have.

install (no admin, needs python 3.10+ from python.org or `winget install Python.Python.3.12`, and git for `paws update`):

    git clone https://github.com/one-eyed-queen/paws
    cd paws
    powershell -ExecutionPolicy Bypass -File scripts\install.ps1

it makes a private python env in `%LOCALAPPDATA%\paws`, puts `paws` on ur PATH, adds it to the start menu (and to ur desktop if u ask) and installs the symbols font. `-DryRun` shows what it would do first, `-Riced` / `-Minimal` pick the look. best in windows terminal, the old console works too.

what works: config editing, adding / removing games, keys, manifests, tokens, dlc, dropping `.lua` / `.key` / `.manifest` files and bundles, the ticket cache, finding steam, installing / updating / removing the windows ports (Crack Steam through its own launcher, HubCapTools through its verified installer, OpenValve as a manager), `paws info`, `paws doctor`, the shell alias / PATH setup, the desktop + start menu shortcuts, and the symbols font.

🚧 **the one hole: making tickets.** paws can read every port's config and cache, but nothing documents how any of them hands out type 2 tickets, so `paws activate` says so instead of pretending. everything else about activation works on linux (see below).

paws also **refuses to delete a port's config** on uninstall: OpenValve's and Crack Steam's sit in `%AppData%` and paws didn't create them. it removes HubCapTools' dll and its own folder, asks Crack Steam's launcher to uninstall itself, and tells you which config it left (a `--purge` sets it aside instead).

#### how to download games

paws does all of this for u when u add a game (drag and drop, add game, or the live fixer), and it checks which SLSsteam u actually have installed first, so it only ever writes settings ur build reads. this is what it writes so u know:

**private build** (reads `DecryptionKeys` and `AdditionalPackageApps` or `AdditionalPackages`), the only one that can download:

1. the depot keys go in `DecryptionKeys:`, one line per key: `appid: "key"`
2. the game goes in `AdditionalPackageApps:` on private builds from 2026-11 (their own docs: "use this instead of AdditionalApps for every game you want to download"). older private builds get the game's store package in `AdditionalPackages:` and its other depots in `AdditionalDepots:` instead
3. the game's base AppId goes in `AppIds:`
4. `UseWhitelist:` is set to `yes` (needed whenever u use AppIds)
5. no `AdditionalApps:` row: it overwrites the owner id and breaks the download

**public build** (github release): it puts games in ur library but **can't download them**, so they show 0 B. that's the build, not ur config. paws writes:

1. the game's AppId in `AdditionalApps:` (that's what makes it show up) and in `AppIds:`
2. the depot keys straight into steam's own `config.vdf` (public SLSsteam has no `DecryptionKeys:`), plus a copy paws keeps so they come back if steam moves or gets reinstalled
3. the `.manifest` files into steam's depotcache, and `ManifestIds:` / `AppTokens:` / `DlcData:` as needed
4. none of the private-only sections (`AdditionalPackageApps`, `AdditionalPackages`, `DecryptionKeys`, `AdditionalDepots`, `CloudProxies`, `InventoryItems`), unless a plugin reads them (below). if ur config has ones nothing reads, the fixer moves their keys out and removes them

**public build + the download plugin** downloads too. it's an SLSsteam lua plugin (see credits) that does what private builds do natively: it puts the game's depots into package 0 so steam counts them as yours, hands steam the keys, and fetches the manifest codes valve refuses. paws adds it when paws is installed; `paws plugins download` or **Plugins > Download plugin** puts it back if it's missing. the collection calls it `owl.lua`, so that's the file u see in `<config>/plugins` (an older `download.lua` is set aside in `plugins-disabled` when it's replaced, never left to hook the same functions twice), and the menu checks once per update interval that it's still the build matching ur steam client. paws picks the build matching ur steam architecture, steam client build and SLSsteam version from the public [paws-plugins](https://github.com/one-eyed-queen/paws-plugins) collection and checks its sha256 before installing — the x64 client needs a different plugin from the x86 one, so a single bundled file can't cover both. set `PAWS_PLUGIN_MANIFEST_URL` if u host ur own public collection instead; it takes the same `manifest.json` shape. the bundled 32-bit copy is only the offline fallback (u can't get an x64 plugin while offline). the plugin runs inside steam, so it loads the next time steam starts; if steam is already open with Plugins on, paws leaves it alone and tells u to close steam first. it also turns `DisableUpdates` off, because with it on SLSsteam fails steam's update info for every `AdditionalApps` game, and that's where steam gets a download's size and progress, so the game shows 0 B. then paws writes:

1. the game in `AdditionalApps:` and `AppIds:`, like the plain public build
2. every keyed depot except the game itself in `AdditionalDepots:`, and the keys in `DecryptionKeys:` (the same layout SLSsteam's own convert-lua prints)
3. the keys in `config.vdf`, the manifests in the depotcache, `ManifestIds:` / `AppTokens:` / `DlcData:` as needed

with all that, **Install** shows the game's real size, the download shows its real size and progress, and there's no "no internet connection": steam downloads it like a game u own.

the same collection also offers optional plugins (ticket handling, depot-key lookup, config guarding and a startup check). `paws plugins available` lists the ones for ur client, `paws plugins install <name>` adds one, and **Plugins > From collection** does it in the TUI. dropping a plugin `.lua` (including `download.lua`) anywhere on the window installs it too; a game's depot-key `.lua` is still handled as game data, not as a plugin. paws detects both the steam client and the installed SLSsteam word size before installing anything, so an x86 plugin never goes silently onto an x64 client.

the plugin hooks steam by byte patterns, so a steam update can break it. `paws doctor` checks its patterns against ur `steamclient.so` and says when it doesn't fit any more.

every row gets the game's full name as a comment. `paws doctor` tells u which build u have and why a game is at 0 B.

**"no internet connection" when a download starts** isn't ur internet. steam asks valve for a code for each depot's manifest, valve says "Access Denied" for a game u don't own, and steam shows that as no connection. private builds and the download plugin get that code themselves, the plain public build can't. `paws doctor` reads steam's own download log and tells u which depot it was.

**steam deletes a game u downloaded some other way** (an outside depot downloader) at its next start when nothing gives it a license for the depots, so on the plain public build files u put there by hand don't stay. with the download plugin steam downloads and keeps them itself.

**SLSsteam is 64-bit only now.** paws automatically switches steam to its 64-bit client (`steamrt64`) when installing SLSsteam, so u don't have to do it by hand. if steam has no 64-bit client yet (steamrt64/steam is missing), update steam first. `paws doctor` checks and fixes this too.

**Install / Update never swap a private build for the public one by themselves.** github only has the public build, so Update leaves a private one alone and Install asks first. to update a private build, drop its newer .7z on paws.

the private steps are the same on linux and windows; the config format didn't change, so a bundle u drop into a linux install writes exactly what OpenValve expects.

</details>

## installing a build

the install screen is three buttons in one row — **Install**, **Update**, **Uninstall**. hitting **Install** asks which build you want:

- **SLSsteam** → then asks which of the four assets it publishes: **Any** (portable `.7z`) or **Arch** (native pacman package), each in **release** or **debug**. the Arch package is greyed out unless you're on arch and family, and a flavour the release doesn't have is greyed out too
- **HeadCrab** → its own installer, run in your terminal so you can watch it
- **Crack Steam** → its own launcher runs in your terminal (`--install`, then `--ifeo` if steam isn't pointed at it yet), windows
- **HubCapTools** → fetches, verifies and runs it (windows)
- **OpenValve** → greyed out on linux. on windows picking it just tells you it's a manager with nothing to download, instead of pretending

the builds that can't run on your system stay visible but greyed out with the reason next to them, so you can see the whole family. which ones are greyed comes from the os detector, so it can't disagree with `paws info`.

**Update** and **Uninstall** work the same way, and both say plainly when they did nothing and why, instead of reporting a job that quietly changed nothing.

**SLSsteam requires the 64-bit steam client.** steam on linux has two clients: the old 32-bit one (`ubuntu12_32`) and valve's 64-bit one (`steamrt64`). SLSsteam builds are 64-bit only now, so paws automatically switches steam to the 64-bit client when installing SLSsteam. if ur steam has no 64-bit client yet (steamrt64/steam is missing), update steam first. `paws steam` shows which client is active.

### steam tinker

everything here is steam's own switches, nothing gets patched, and it all applies the next time steam starts (close steam first):

- **32 / 64 bit** — which client starts. it's the `.steam-enable-steamrt64-client` file steam.sh looks for
- **channel** — stable, beta (`publicbeta`), steam deck stable / beta, or any branch name. paws checks valve has it before writing `package/beta`
- **hold updates** — `BootStrapperInhibitAll=enable` in `steam.cfg`, so an update can't break SLSsteam under you. the rest of steam.cfg is left alone
- **roll back** — for when a steam update broke SLSsteam. pick a date: the old release list comes from the web archive, the files from valve's own servers (they keep old ones), and steam's updater installs them through a relay on 127.0.0.1. then updates get held so it stays there. 32-bit stable only (that's what got archived). **Update to newest** undoes it

## what paws looks for

paws works with one family of builds. they are all the same thing underneath **SLSsteam-based** software that talks to steam, and they differ by who made them and whether the source is open:

| build | runs on |
|---|---|
| **SLSsteam** | linux |
| **HeadCrab** | linux |
| **Crack Steam** | windows |
| **OpenValve** | windows |
| **HubCapTools** | windows |

they're not competing tools for the best  and not forks of each other — HeadCrab, Crack Steam, OpenValve and HubCapTools are each someone's own build *on top of* SLSsteam (and ace knows the devs and the projects too and is fine with all so :p if u have any problem). that's why paws doesn't care which one you use: they all read the same config format, so **adding games, dropping bundles and editing config work identically on every one of them.** what differs is only how each one gets installed, and paws only automates that where there is something real to automate,

one command answers all of it, and it never guesses — if it can't tell, it says it can't tell:

    paws info           os, steam, and whatever is driving it
    paws info --json    the same, machine readable
    paws info --no-net  skip the github lookup so nothing waits on the network

it covers the os (name, family, arch, read-only-ness, package managers), steam (where it is, client version, channel, whether it's running and whether SLS is injected), and which build is present. `paws info` names HeadCrab and SLSsteam separately when both are on the machine, rather than hiding one behind the other, and on windows it names the **active port** (Crack Steam, HubCapTools or OpenValve) plus any others it also found.

this is the same detector `paws doctor` and the home screen use, so all three always agree.

## using it (CLI)

    paws                    the menu (add -w / --window to open it in a new terminal window)
    paws --no-update        open it without looking for a newer paws this time
    paws --version          version and license line

**check and fix**

    paws doctor             check steam, sls and versions (--fix fills in missing config keys,
                            --reset-config puts the latest config in place, old one is backed up,
                            --clear-tickets deletes every cached ticket, copies go to the backups)
    paws fix                see whats broken and repair it: bad indentation, wrong values, typos in
                            config.yaml (--dry-run only looks, -y / --yes doesnt ask, or give it ids
                            to fix just those). what it cant fix safely it reports with line numbers
    paws info               os, steam, and whatever is driving it (--no-net skips the github lookup)
    paws backups            list the backups paws made (--restore puts the newest config.yaml back,
                            --restore NAME puts that one back)

**games**

    paws add 480            add a game (several ids at once works too, --name sets the comment)
    paws add --file X...    import one or more .lua / .manifest / .key / .zip (a dropped path works too)
    paws add --list FILE    ids, links or a copied dlc page from a file (or - for stdin)
    paws add --lookup       look names up on the store for ids that have none
    paws add --missing      add every game the config already has keys, manifests or an id for
    paws drop FILE...       add a game from .lua/.manifest/.key files or a .zip/.rar/.7z/tarball
    paws remove 480         take it out again (--list FILE too)
    paws edit               open config.yaml in nvim / nano (paws edit AppIds jumps to that key)

all of those take `--dry-run` to show what would change without changing it.

**tickets**

    paws activate 480       make tickets (both, or --kind encrypted / normal)
    paws tickets            list cached tickets
    paws tickets show 480   both tickets of an app side by side
    paws tickets share 480  one line of text to send someone a game's tickets
    paws tickets take CODE  save the tickets from a code someone sent you (--no-add to skip adding the game)
    paws tickets pack 480   pack both tickets into one paws1e string (unpack puts it back)
    paws tickets import FILE --appid 480   save a ticket from steam-ticket-generator / configs.user.ini / SLS yaml
    paws tickets ini 480    configs.user.ini (GBE style) on the clipboard; --zip writes a cache zip instead

**cloud, farming, the app itself**

    paws cloud              steam cloud redirects (set / remove / clear / paths)
    paws farm list          games with card drops left (public badge page)
                            the cardfarm plugin (paws plugins install cardfarm) writes the exact
                            library-and-owned list and does the idling through SLSsteam's IdleStatus;
                            paws only picks the game and shows the progress. no plugin, no menu
    paws farm run --all     idle them one by one, --minutes N each, --cycles N rounds
    paws farm status        what's being farmed; `paws farm stop` ends it
    paws uninstall          remove paws (--purge also takes its config, --dry-run shows it)

**SLSsteam, plugins, paws itself**

    paws sls install        install or update SLSsteam (asks any/arch and release/debug;
                            --variant / --flavour say the same thing for scripts)
    paws sls update         update it       paws sls uninstall   remove it (--purge sets the config aside too)
    paws sls latest         show the newest release
    paws sls install --source private --url LINK --name HeadCrab
                            a private build from a repo link or a .zip/.7z (sources: github, private, forgejo, local)
    paws plugins            new / import / export / enable / disable plugins, `master on|off` for all of them
    paws plugins available  optional plugins published for this steam / SLSsteam build (--refresh to recheck)
    paws plugins install X  fetch one of them, sha256-checked, into SLSsteam's live plugins folder
    paws plugins download   add the matching download plugin; paws detects steam + SLSsteam word size first
                            (--remove sets it aside). dropping a plugin .lua on the window does the same thing
    paws steam              the steam client: version, 32/64 bit, channel, held or not, and if SLSsteam fits
    paws steam arch 64      start steam's 64-bit client (32 goes back). close steam first
    paws steam channel publicbeta   or stable, steamdeck_stable, steamdeck_publicbeta
    paws steam hold on|off  stop or allow steam updating itself
    paws steam builds       older client releases you can roll back to
    paws steam rollback 20261006    put the 32-bit client on that release and hold it
    paws update             get the newest paws (--check just looks)
    paws update --force     update even when git would stop: local changes get stashed, then it resets
                            onto the remote tip. same on any shell, any os (--no-stash discards them instead)

**looks and setup**

    paws settings           show or set: nsfw, random, sound, icons, type (riced / minimal), notifications,
                            terminal, features, launch, update, auto-add, colorblind
    paws art                ascii art gallery (paws art random, paws art --banner NAME sets the home banner)
    paws alias              print a shell function (--install puts paws on your PATH; windows: cmd and
                            powershell, plus the machine PATH when run as admin)
    paws desktop            add the icon + app menu entry (--shortcut for the desktop too, --no-font
                            skips the symbols font, --remove undoes it)
    paws launch             which terminal --window would open
    paws notify             send a test desktop notification

`paws --help` and `paws <command> --help` have the rest. most commands take `--json` if u wanna script them.

## tickets (linux, windows soon)

`paws activate <appid>` asks the steam that's **already running** for a type 2 ticket and drops it into SLSsteam's cache itself. no killing steam, no relaunching it, no waiting for it to come back up.

that works because SLSsteam reads `<config>/cache/encryptedTicket_<appid>.yaml` from disk whenever the live request doesn't return one, and hot-reloads that folder — so a ticket paws writes is picked up by the steam you already have open. which also means it works with no SLSsteam injected at all, or none installed.

if steam is not running, or that genuinely can't work, it falls back to starting steam with SLSsteam in same as before.

## staying safe

everything paws adds is written in a journal, so removing a game takes out exactly what went in and nothing else. anything that restarts steam asks first. files a package manager owns are read only for paws. ur files, keys and account never get uploaded anywhere, it only reaches out for updates, downloads and game info u asked for.

## credits

the awesome gang without which this would not exist, so go say hi (and scroll to the end of the file, i have a surprise):

- [AceSLS](https://github.com/AceSLS) — made SLSsteam, the whole thing paws is built around
- [niwia](https://github.com/niwia) — ASSfixer, ASSella, SLSah and the steam deck guides
- [Deadboy666](https://github.com/Deadboy666) — HeadCrab
- [xamionex](https://github.com/xamionex) — slsconfigurator and SLScheevo
- [ke619](https://github.com/ke619)
- [Arata12](https://github.com/Arata12)
- [petar](https://git.petar.cc/petar) — slsconfigurator
- [ciscosweater](https://github.com/ciscosweater) — enter-the-wired and psyche

and the projects paws uses or learned from:

- [SLSsteam](https://github.com/AceSLS/SLSsteam) by AceSLS — the engine paws installs, updates and configures. its config docs, lua plugin and API docs, and the private builds' convert-lua (the AdditionalDepots / DecryptionKeys layout) are what paws writes against
- `download.lua`, the SLSsteam download plugin, as released in [enter-the-wired](https://github.com/ciscosweater/enter-the-wired) by ciscosweater (MIT, license shipped next to it in `paws/data/plugins`). paws ships the 32-bit file for offline installs; the version-matched variants live in [paws-plugins](https://github.com/one-eyed-queen/paws-plugins)
- [ASSella](https://github.com/niwia/ASSella) by niwia — its AT0-M mode showed how a public build downloads through steam with a plugin (AdditionalApps + AdditionalDepots + DecryptionKeys), and that a config fixer must never strip those
- [ASSfixer](https://github.com/niwia/ASSfixer) by niwia — the idea behind paws' config schema-drift check and auto-restore
- [h3adcr-b (HeadCrab)](https://github.com/Deadboy666/h3adcr-b) and [h3adcr-b-modul3s](https://github.com/Deadboy666/h3adcr-b-modul3s) by Deadboy666 — the installer paws can run, and how it wires LD_AUDIT
- [psyche](https://github.com/ciscosweater/psyche) by ciscosweater — showed `setdepotkey()` is a real lua convention
- [Hollow-Steam](https://forgejo.servergamer.win/Parasitic_Hollow/Hollow-Steam) — an SLSsteam build paws can install from forgejo
- [CloudRedirect](https://github.com/Selectively11/CloudRedirect) by Selectively11 — cloud saves for unowned games, paws knows to leave it alone
- the greasyfork [SteamDB App Parser](https://greasyfork.org/en/scripts/543010-steamdb-app-parser) script — its logic is how paws turns a game page into config rows
- [SteamDB](https://steamdb.info) and [steamcmd.net](https://www.steamcmd.net) — game, depot and package info
- [Nerd Fonts](https://www.nerdfonts.com) — the menu icons
- the [Internet Archive's Wayback Machine](https://web.archive.org) — its saved copies of valve's steam client release lists are what steam tinker's roll back installs from
- valve's own `steam.sh` and updater — the 64-bit client switch, `package/beta`, `BootStrapperInhibitAll` and `-overridepackageurl` are all theirs, paws just flips them

<p align="center">
  <img src="assets/moan.png" alt="" width="300">
</p>
HOLY AND PAWS HAD AN ORGASM EVEN HERE THE README MOANED!! :3


## the fine print

ownership features touch ur steam account and cache. paws shows the plan and journals every change, but it comes as-is with no warranty. so dont blame me uwu or else....

---

made with <3 and too many late nights. (◕‿◕) and a lot of care, love and guidance....and stealing 😏...lol. 

<p align="center">
  <img src="assets/gun.jpg" alt="" width="270">
</p>
or else ppl get shot :p
