# CLAUDE.md: guide for AI agents working on this project

## What this is
Reverse-engineered fixes and mods for original-Xbox **Madden NFL 2005–09**, mainly **09**. The user plays on a real softmodded Xbox (UnleashX dashboard) and copies files over FTP. Every change is proven on the console by the user, so treat a hardware test as the source of truth and make each test cheap and decisive.

Start with [docs/outstanding.md](docs/outstanding.md) (what's open right now) and keep it current. Open the rest only when the task needs them, and search them for the relevant part rather than reading them whole: [README.md](README.md), [docs/workflow.md](docs/workflow.md) (rules that bite, and the prompt for starting a new chat), [docs/formats.md](docs/formats.md) (file formats and table fields), [docs/findings.md](docs/findings.md) (what was learned, with addresses) and [docs/roadmap.md](docs/roadmap.md) (full list of work).

## Ground rules
- **Never modify the stock game folders** (`Madden NFL 0x (USA)/`). Scripts take stock inputs and write to new paths (`patched/…`, scratch dirs).
- **Never commit game data, saves, build output, EA downloads or personal images.** `.gitignore` is an allow-list; CI fails if `.xbe/.dat/.db/.qkl/.json/.png/.jpg` files are tracked; the one exception is `docs/screenshots/` (photos of the game running, metadata stripped).
- **Prove writers byte for byte.** Rebuilding with no changes must reproduce the stock file exactly: `tdb.DB.resized({})`, `qkl_sync.py` with stock inputs, and the awareness patcher's 09 output SHA-1 `3814c23eb76a390936fbb5562291e70486ea2e0b`. After a refactor, rebuild existing outputs and `cmp` them.
- **Recompute every checksum.** Every TDB edit ends with `db.fix()`; verify with `db.verify()`.
- **Keep file sets consistent:**
  - roster: `template.dat` + `DB_TEAMS.dat` + `uis_plyr.dat` + `uis_coac.dat`
  - music: `BGM.dat` + `strmdata.db`
  - and `fe.qkl` re-synced whenever a file it preloads changes. `tools/build_all.py` handles all of this.
- **When a hardware result contradicts the code reading,** don't guess repeatedly. Build a small diagnostic variant that splits the hypotheses: one file, one or two marked test entries, a table of outcomes for the user.
- **Give the user exact file lists and byte sizes** for every install. They upload with FTP and have hit partial uploads and overwrite problems.
- **Never delete the Xbox `data` folder.** Overlays contain only changed files.

## Map
| Task | Where |
|---|---|
| Read or edit any EA database | `roster/tdb.py` (`DB`, `Table.get/set/rows/raw/set_raw`, `fix`, `verify`, `resized`) |
| TERF archives / MMAP textures / LZH1 | `roster/headshots.py:terf_entries`, `patches/loadscreen/{terf,eammap,lzh1emu}.py` |
| Disassemble the XBE, find strings and callers | `tools/xdis.py` (DB query tags are byte-reversed: `'YALP'` = PLAY) |
| Recompute overalls with the game's formula | `tools/overall.py` (docs/findings.md §13) |
| Compare franchise saves | `tools/franchise_report.py` (ratings across seasons), `tools/save_diff.py` (what changed, table by table), `tools/table_growth.py` (table counts against capacity) |
| Jump a franchise to a later week | `tools/save_jump.py` (needs `--save-unlock`; docs/workflow.md) |
| Move saves on an xemu drive | `tools/xbox_hdd.py` (qcow2 + FATX) |
| List every table and field in a data file | `tools/db_survey.py` (results: docs/findings.md §7) |
| Build everything | `tools/build_all.py` |
| Pick what goes in a build from a window | `tools/build_gui.py` (runs `build_all.py`; `--check` prints each preset's command) |
| Step-by-step installer for newcomers (Xbox FTP in and out, plain-English mods, downloads, build, upload) | `tools/installer.py`, launched by `Install Madden 09 Mods.bat` (`--selftest` checks it without a window or Xbox; works in `installer_files/`) |
| Fix quick-load bundles | `patches/qkl_sync.py` |
| Coaching staffs and coach photos | `roster/coaches.py`, `roster/fetch_coach_photos.py` (photo = `uis_coac.dat` entry `CSXP`+1), `roster/coach_ratings.py` (ratings by rank), `roster/coach_history.py` (real histories and team records) |
| Classic teams' real names | `roster/classic_names.py` (nflverse rosters in `nflverse_rosters/`; review CSV, then `--apply`) |
| Real stats for the roster's players (last 5 seasons, career totals) | `roster/player_stats.py` (`build_all.py --player-stats nflverse_stats`; nflverse files in `nflverse_stats/`) |
| More room in a franchise's career stat tables | `patches/career_room.py` (on by default in `build_all.py`; also grows a save, for tests) |
| The year the game counts from (stock 2008) | `patches/year_base.py` (`build_all.py --year 2026`) |
| One-off custom players (name, size, photo) | `roster/custom_players.py` with a personal spec in `custom/` (never committed) |
| Test a build in xemu | `tools/make_xiso.py`, `tools/xemu.py` (boot, keys, screenshots, QMP, gdb) and docs/workflow.md ("Testing in xemu") |
| Where a try is snapped (extra point from the 15, two-point try from the 2) | `patches/try_spot.py` (`build_all.py --modern-try`; docs/findings.md §8) |
| A team's menu logo and helmet | `patches/team_logo.py`, `patches/team_helmet.py` (`build_all.py --commanders-logo`, art in `custom/`) |
| What the announcers call a team | `patches/commentary_team.py` (`build_all.py --commanders-commentary`; docs/findings.md §10) |
| Playbooks: formations, player spots, assignment scripts | `patches/kickoff_setup.py` (unpack, edit and repack `GAMEDATA.dat`), `tools/play_scripts.py` (docs/findings.md §7) |
| What happened during a play (event list: snap, catch, tackle) | `tools/play_events.py` over xemu's gdb stub (docs/findings.md §7) |
| Listen to or measure commentary clips | `tools/speech_clips.py` (decodes `SPCHDATA.dat` to WAV) |
| The Tony Bruno radio show from 07 | `build_all.py --radio-show`: `patches/radio_show.py --show --controls`, `patches/radio_screen.py` (07's radio screen in `uis_all.dat`) and `patches/radio_transplant.py` (07's show code copied into 09's XBE; 07's `SPCHFEDT.dat` becomes `data/spchfe07.dat`; docs/findings.md §12) |
| Find the same function or global in another year's XBE | `tools/xmatch.py`, `tools/xglobal.py`, `tools/xcallers.py`, `tools/xrefs.py`, `tools/xqueries.py` |
| Online play without Xbox Live (work in progress) | `patches/online.py` (XBE: syslink, server address, XNet filters, roster check), `tools/aries_server.py` (EA lobby and messenger server), `tools/online_test.py` (server + two xemu boxes in one command; skill `online-test`), `tools/xkeys.py` (protocol tags, keys a parser reads; skill `xbe-protocol-recon`), `tools/online_state.py` (game link, heaps, bugcheck over gdb), `tools/npcap_capture.py` (packets between LAN boxes), docs/findings.md §14 |
| Run a build on an Xbox 360 (backward compatibility) | `patches/xbox360.py` (on by default, `build_all.py --no-xbox360` opts out; the 360 won't run header-page code, docs/findings.md §15) |
| Build a modded PS2 disc image (the PS2-capable mods; the installer's PS2 path runs it) | `tools/build_ps2.py` (`--iso` stock, `--out`; same scripts as `build_all.py`, then `ps2_iso.py`) |
| PS2 Madden 09 (stock disc in `PS2 Data/Madden NFL '09 PS2/`; a PS2 modder's `SLUS_217.70` in `PS2 Data/`) | `tools/ps2dis.py` (MIPS disassembly, callers, float constants, `$gp`; docs/findings.md §8), `tools/terf_compare.py` (a PS2 file against its Xbox twin), `tools/ps2_iso.py` (rebuild the disc image with changed files, for PCSX2), `tools/pcsx2.py` (boot, press buttons, screenshots, in a private PCSX2 data folder), `tools/pine.py` (read PS2 RAM over PCSX2's PINE socket); which scripts carry over: docs/findings.md §16 |
| Watch or drive a running game in xemu | `tools/xemu_call.py` (make it call a function), `tools/xemu_watch.py` (log when addresses are reached; `--stack` for a rough backtrace), `tools/spch_trace.py` (speech events) |

## Environment notes
- Windows. Bash (Git Bash) and PowerShell are both available, and paths contain spaces: quote them.
- Python 3.14 from the user's install. `pip install -r requirements.txt` (Pillow, capstone, unicorn).
- Don't run the repo's scripts with `python -I`: they import sibling modules (`tdb`, `headshots`, `xbe`).
- Set `PYTHONIOENCODING=utf8` when printing non-ASCII (the console is cp1252).
- `lzh1emu.py` runs the game's codec from the stock 09 XBE. Set `MADDEN09_XBE` if the game isn't at `../../Madden NFL 09 (USA)/default.xbe`.
- Large files: `BGM.dat` is 756 MB when built, `uis_plyr.dat` 59 MB. Long builds should run in the background.

## Current state (2026-11-04)
- **Working on hardware:**
  - the 09 awareness fix, verified over two franchise seasons
  - the Madden 27 roster with headshots and matched skin tones, modern team names (classic teams keep theirs), and the 2026 coaching staffs with photos
  - all 154 music tracks
  - "performance" progression v2 (two seasons: production drives progression, 99s 5 → 11 vs stock 31); the default build
  - custom screens and the dashboard rename
  - the Commanders' W in menus and on the white and burgundy helmets, with classic Redskins teams keeping their logo (`--commanders-logo`, including the training camp uniforms; alternates still have the old helmet)
  - the 17-game, 18-week season with a 3-week preseason, through year 4, with no preseason picker (the default build; `--no-season17` opts out); `--schedule` makes year 1 a real NFL season (2026)
  - loading and re-saving an edited franchise save (`--save-unlock`, off by default; tested with a jersey-only edit)
  - jumping a franchise to a later week (`tools/save_jump.py`; year 2, week 1 to 18, through the postseason into the offseason)
- **Checked 2026-11-04:** the full `build_all.py` command in docs/workflow.md reproduces the hardware-tested files byte for byte, and its output boots in xemu.
- **Working on hardware, now the default:** 7-team playoffs (`--no-playoffs7` opts out), simmed through years 1 and 2 to the year 2 offseason prompt. Not tried: playing a playoff game by hand. Since 2026-11-08 a franchise created before keeps 6 teams instead of sticking at the end of the regular season (xemu only, `playoffs_guard_test`), and from its next season it has 7 (xemu, 2026-11-12). The bracket works on hardware (the user, 2026-11-12).
- **Working on hardware, off by default:** a team with no fullback (`--optional-fullback`). Releasing one and playing a game work (a tight end fills in), and the XBE's divide-by-zero fix got a franchise through a simmed season and offseason, after which some CPU teams still carry fullbacks.
- **Working on hardware, off by default:** Al Michaels says "Washington" for the Commanders while classic Redskins teams keep "Redskins" (`--commanders-commentary`).
- **Working on hardware, off by default:** the modern kickoff (`--modern-kickoff`). The ball is on the 35, kickoff touchbacks come out to the 35, and a kickoff out of bounds goes to the receiving 40 (`patches/kickoff_spot.py`, default.xbe). The hybrid lineup holds until the ball is touched, kickers included, with stacked returners (`patches/kickoff_setup.py --hold 255 --lineup --ball 35`, `GAMEDATA.dat`). A landing-short-of-the-20 rule was dropped: 09's kickoffs never land short.
- **Working on hardware, off by default:** any jersey number at any position in the edit screen (`--any-number`); rookies and signings keep traditional numbers. The free agents are no longer capped at 80 overall, and CPU teams sign them.
- **Working on hardware, off by default:** the Tony Bruno radio show from Madden 07 in the franchise menus (`--radio-show`, which needs the Madden 07 game folder). A week's show plays once, with the right week and surnames, then the music returns; nothing plays on the load screens, in a fantasy draft or during a sim. Since 2026-12-21 the flag also adds 07's EA SPORTS Radio screen under Stats/Info (`patches/radio_screen.py`, `radio_show.py --controls`), working on the Xbox too (the user, 2026-12-22): the row, the four buttons, volume, the settings prompt, Newspaper and a new show after a simmed week.
- **Working on hardware, off by default:** real player stats for the last 5 seasons and career totals (`--player-stats`), which add up with a simmed season. Offensive linemen have none.
- **Working on hardware, off by default:** years counted from 2026 instead of 2008 (`--year 2026`, `patches/year_base.py`), so stats rows read 2024 and 2025 and the schedule uses 2026's dates.
- **Working on hardware, now the default:** more room for career stats (`PCDE` and `PCNG` to 2,400; `--no-career-room` opts out). On the Xbox a new franchise saved and reloaded through week 1, the Pro Bowl and the next season with career totals adding up (2026-11-20); in xemu it went past the old `PCDE` limit to year 6 (docs/findings.md §11).
- **Working on hardware, the default with `--roster`:** players' overalls are the game's own formula (`roster/game_overall.py`, docs/findings.md §13), so they don't jump at week 1 (2026-11-20).
- **Working on hardware, the default with `--roster`:** coach ratings handed out by rank (`roster/coach_ratings.py`), and real coaching histories and 1999-2025 team records (`roster/coach_history.py`, with `--year 2026 --schedule`; otherwise the old rows are cleared) (2026-11-20).
- **Working on a hacked Xbox 360 and the original Xbox, now the default:** the patches' code moved out of the XBE's header page (`patches/xbox360.py`; `--no-xbox360` opts out). v1.0 moved boots on the 360 and simmed a franchise into the offseason (2026-11-22); online against the original Xbox on the LAN works. The same XBE (`a46fad7d…`, which the release command now produces) works on the original Xbox (the user, 2026-12-01).
- **Built, not tested:** the 07/08 awareness XBEs.
- **Working on PS2 09 (PCSX2):** the awareness fix (`madden_awareness_fix.py` on `SLUS_217.70`; docs/findings.md §1). The user simmed a franchise and played a game on test 3 (2026-12-05).
- **Tested in xemu only, off by default:** modern tries (`--modern-try`, `patches/try_spot.py`): an extra point is kicked from the 15, a two-point try from the 2, decided by the offense's called play (CPU too). Test XBE: `patched/try_test/default.xbe`.
- **Tested in xemu only:** a franchise reaches year 10 with no stuck week. `PLAY` stays flat, and full stat tables drop the oldest season (docs/findings.md §11).

## Things that cost time before (avoid repeating)
- **New data ignored on the console?** Check `fe.qkl`/`game.qkl` first (`qkl_sync.py`). That's what silenced the new music and hid the start screen.
- **Wrong roster or photos?** Check for a roster save on the hard drive or memory card (`Rost-` folders override `template.dat`; xemu's test drive has none, so xemu won't show this) and for mismatched roster files from different builds.
- **Comparing players across a franchise's creation:** PGIDs are renumbered at creation. Match by name and position, or compare totals.
- **The demo-exit freeze** happens on the stock game too. It isn't a mod bug. The build now delays the demo by 24 h (`patches/press_start_timer.py`, which needs `fe.qkl` re-synced).
- **Never change a TERF entry's directory size in place.** The game adds up rounded sizes from the last multiple of 20 to find an entry (docs/formats.md), so a shorter entry breaks later, untouched ones. Keep the size and pad with zeros. The rounding differs by archive and platform (PS2 `GAMEDATA.DAT` 0x40, Xbox 0x80): a repack with the Xbox's rounding made the PS2 read a playbook from the wrong place and crash at kickoff. Check rebuilt archives with `tools/terf_compare.py --layout`.
- **Base test overlays on the current build.** Helmet tests used a pre-17-game `template.dat`, which replaced the 17-game one on the Xbox. Compare sizes against a full `build_all.py` output.
- **Sync a test `fe.qkl` against everything on the Xbox.** A build without custom screens or commentary files (once `radio_build`) gave an `fe.qkl` that brought back the stock start screen. The full set on the Xbox is v1.0, `patched/release_v1/data` (rebuild it with the command in docs/release.md), plus later test files; check that syncing it unchanged reproduces its own `fe.qkl` first.
- **Reading thresholds by stack offset is error-prone.** The PLLO slot order was settled by the logic of the grading comparisons (`0x413666`), not by the fetch call's stack layout.
- **Analysis scripts:** write them as `tools/` files rather than long one-off heredocs once they're reused.
