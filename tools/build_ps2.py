"""Build a modded PS2 Madden NFL 09 disc image (NTSC-U, SLUS_217.70) from the stock one.

Usage:
  python tools/build_ps2.py --iso <stock.iso> --out <modded.iso> [options]
  --iso ISO          the untouched disc image (its SLUS_217.70 is checked against the stock SHA-1)
  --out ISO          the modded image to write (a new file; the stock image is only read)
  --work DIR         scratch folder for the files taken off the disc and the built ones
                     (default: next to --out, "<name> files"; kept, so the files can be checked)
  --no-awareness     leave out the awareness fix (SLUS_217.70; docs/findings.md section 1)
  --roster JSON      EA ratings from roster/fetch_ea_ratings.py: today's rosters, team names and
                     coaching staffs (no photos on the PS2 yet); also points the executable's four
                     "Redskins" lookups at "Commanders" (patches/team_name_keys.py)
  --free-agents JSON extra free agents from roster/pick_free_agents.py (with --roster)
  --classic-names CSV real names for the classic teams' players: a CSV from
                     roster/classic_names.py made from the PS2's own DB_TEAMS.DAT
  --player-stats DIR real stats for the roster's players from nflverse files (with --roster)
  --progression M    stock | 2005 | half | performance (default stock; anything else needs
                     --madden2005: Madden 2005's STREAMEDDATA.DB, from the Xbox game's data folder)
  --madden2005 FILE  Madden 2005's STREAMEDDATA.DB
  --no-career-room   keep the stock career stat tables (by default they grow, as on the Xbox)
  --demo-delay MS    idle time on Press START before the demo (default 86400000 = 24 h; 0 = stock)
  --kickoff-lineup   the modern kickoff's hybrid lineup and stacked returners (GAMEDATA.DAT).
                     The ball stays on the 30 and touchbacks at the 25: those are executable
                     patches not yet ported to the PS2. Needs --xbe: the playbooks are repacked
                     with the LZH1 codec run from the Xbox Madden 09's default.xbe.
  --xbe FILE         the stock Xbox Madden 09 default.xbe (only for --kickoff-lineup)

What the Xbox build has that the PS2 doesn't yet: player and coach photos, the 17-game season,
7-team playoffs, the modern kickoff's ball spot, modern tries, any jersey number, the year base,
the real schedule, music, the radio show, commentary, logos and screens (docs/findings.md
section 16). Scripts that do run here are the Xbox build's own, on the PS2's files.

Steps: take the needed files off the disc, run the same scripts as tools/build_all.py, re-sync
FE.QKL and GAME.QKL, patch SLUS_217.70, then tools/ps2_iso.py writes the new image with both of
its directory trees and checks every file. The output plays in PCSX2 or on a PS2 that loads
images (OPL); a patched SLUS_217.70 changes PCSX2's CRC, so pnach files for 33FDAEC0 won't load.
"""
import argparse
import filecmp
import hashlib
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import ps2_iso  # noqa: E402

PY = sys.executable
STOCK_SLUS_SHA1 = '335e2cc0613dd9521e70ec157d3176c592a4e033'
SLUS = 'SLUS_217.70'
# disc name -> the name the Xbox scripts open (they read <game>/data/<name>; Windows ignores case)
FILES = {'TEMPLATE.DAT': 'template.dat', 'DB_TEAMS.DAT': 'DB_TEAMS.dat', 'STRMDATA.DB': 'strmdata.db',
         'UIS_ALL.DAT': 'uis_all.dat', 'GAMEDATA.DAT': 'GAMEDATA.dat', 'FE.QKL': 'fe.qkl', 'GAME.QKL': 'game.qkl'}


def run(*args, env=None):
    print('>', ' '.join(os.path.basename(a) if os.path.isabs(a) else a for a in args[:2]), *args[2:3], '...',
          flush=True)
    subprocess.run([PY, *args], check=True, env=env)


def read_disc_file(iso_path, name):
    with open(iso_path, 'rb') as f:
        tree = ps2_iso.iso_tree(f)
        if name not in tree:
            raise SystemExit(f'{iso_path}: no {name} on this disc. Is it PS2 Madden NFL 09 (USA)?')
        _, lba, size = tree[name]
        f.seek(lba * ps2_iso.SECTOR)
        return f.read(size)


def check_iso(iso_path):
    """None if the image is the stock US PS2 Madden 09, else what's wrong."""
    try:
        with open(iso_path, 'rb') as f:
            tree = ps2_iso.iso_tree(f)
    except (OSError, AssertionError) as e:
        return f'not a disc image ({e})'
    if SLUS not in tree:
        return 'not PS2 Madden NFL 09 (USA): no SLUS_217.70 on it'
    if hashlib.sha1(read_disc_file(iso_path, SLUS)).hexdigest() != STOCK_SLUS_SHA1:
        return 'its SLUS_217.70 is not the original (modded already, or another version)'
    missing = [n for n in FILES if 'DATA/' + n not in tree]
    return f'files missing from DATA: {", ".join(missing)}' if missing else None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--iso', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--work')
    ap.add_argument('--no-awareness', dest='awareness', action='store_false')
    ap.add_argument('--roster')
    ap.add_argument('--free-agents')
    ap.add_argument('--classic-names')
    ap.add_argument('--player-stats')
    ap.add_argument('--progression', default='stock', choices=('stock', '2005', 'half', 'performance'))
    ap.add_argument('--madden2005')
    ap.add_argument('--no-career-room', dest='career_room', action='store_false')
    ap.add_argument('--demo-delay', type=int, default=86400000)
    ap.add_argument('--kickoff-lineup', action='store_true')
    ap.add_argument('--xbe')
    a = ap.parse_args(argv)
    for k in ('iso', 'out', 'work', 'roster', 'free_agents', 'classic_names', 'player_stats', 'madden2005', 'xbe'):
        if getattr(a, k):
            setattr(a, k, os.path.abspath(getattr(a, k)))
    if (a.free_agents or a.player_stats) and not a.roster:
        raise SystemExit('--free-agents and --player-stats need --roster')
    if a.progression != 'stock' and not (a.madden2005 and os.path.isfile(a.madden2005)):
        raise SystemExit('--progression needs --madden2005 (Madden 2005\'s STREAMEDDATA.DB)')
    if a.kickoff_lineup and not (a.xbe and os.path.isfile(a.xbe)):
        raise SystemExit('--kickoff-lineup needs --xbe (the stock Xbox Madden 09 default.xbe, for the LZH1 codec)')
    if os.path.normcase(a.iso) == os.path.normcase(a.out):
        raise SystemExit('--out must be a new file, not the stock image')
    bad = check_iso(a.iso)
    if bad:
        raise SystemExit(f'{a.iso}: {bad}')

    work = a.work or os.path.splitext(a.out)[0] + ' files'
    game = os.path.join(work, 'stock')            # laid out as the Xbox scripts expect: <game>/data/<file>
    stock = os.path.join(game, 'data')
    out = os.path.join(work, 'DATA')
    for d in (stock, out):
        if os.path.isdir(d):
            shutil.rmtree(d)
        os.makedirs(d)
    print('> taking the stock files off the disc ...', flush=True)
    for disc, name in FILES.items():
        open(os.path.join(stock, name), 'wb').write(read_disc_file(a.iso, 'DATA/' + disc))
    slus_stock = os.path.join(work, SLUS + '.stock')
    open(slus_stock, 'wb').write(read_disc_file(a.iso, SLUS))
    P, R = os.path.join(ROOT, 'patches'), os.path.join(ROOT, 'roster')

    def current(name):
        f = os.path.join(out, name)
        return f if os.path.exists(f) else os.path.join(stock, name)

    # 1. the executable: team-name lookups (with the roster), then the awareness fix
    slus = os.path.join(work, SLUS)
    shutil.copyfile(slus_stock, slus)
    if a.roster:
        run(os.path.join(P, 'team_name_keys.py'), slus, slus)
    if a.awareness:
        run(os.path.join(P, 'madden_awareness_fix.py'), slus, slus)

    # 2. roster (TEMPLATE.DAT, DB_TEAMS.DAT); no photos: the PS2's texture format isn't written yet
    tpl, teams = os.path.join(out, 'template.dat'), os.path.join(out, 'DB_TEAMS.dat')
    if a.roster:
        r_out = os.path.join(work, 'roster')
        args = [os.path.join(R, 'build_roster.py'), a.roster, game, r_out]
        if a.free_agents:
            args += ['--free-agents', a.free_agents]
        run(*args)
        for name in ('template.dat', 'DB_TEAMS.dat'):
            shutil.copyfile(os.path.join(r_out, 'data', name), os.path.join(out, name))
        shutil.copyfile(os.path.join(r_out, 'roster_report.csv'), os.path.join(work, 'roster_report.csv'))
    if a.classic_names:
        run(os.path.join(R, 'classic_names.py'), '--apply', current('DB_TEAMS.dat'), a.classic_names, teams)
    if a.player_stats:
        run(os.path.join(R, 'player_stats.py'), tpl, a.player_stats, tpl, '--teams', teams, teams,
            '--report', os.path.join(work, 'stats_report.csv'))
    if a.career_room:
        run(os.path.join(P, 'career_room.py'), current('template.dat'), tpl)
    if a.roster:                          # no year base on the PS2 yet: the old coach history rows are cleared
        run(os.path.join(R, 'coach_history.py'), tpl, teams, '--clear')

    # 3. progression (STRMDATA.DB)
    if a.progression != 'stock':
        mode = {'2005': '1', 'half': '0.5', 'performance': 'performance'}[a.progression]
        run(os.path.join(P, 'progression_2005.py'), a.madden2005, os.path.join(stock, 'strmdata.db'),
            os.path.join(out, 'strmdata.db'), mode)

    # 4. attract-mode demo delay (UIS_ALL.DAT)
    if a.demo_delay:
        run(os.path.join(P, 'press_start_timer.py'), os.path.join(stock, 'uis_all.dat'),
            os.path.join(out, 'uis_all.dat'), str(a.demo_delay))

    # 5. kickoff lineup in the playbooks (GAMEDATA.DAT; the ball's spot is the executable's, still 30)
    if a.kickoff_lineup:
        run(os.path.join(P, 'kickoff_setup.py'), os.path.join(stock, 'GAMEDATA.dat'),
            os.path.join(out, 'GAMEDATA.dat'), '--hold', '255', '--lineup', '--ball', '30',
            env=dict(os.environ, MADDEN09_XBE=a.xbe))
        run(os.path.join(ROOT, 'tools', 'terf_compare.py'), '--layout', os.path.join(stock, 'GAMEDATA.dat'),
            os.path.join(out, 'GAMEDATA.dat'))

    # 6. quick-load bundles
    for qkl in ('fe.qkl', 'game.qkl'):
        dst = os.path.join(out, qkl)
        run(os.path.join(P, 'qkl_sync.py'), os.path.join(stock, qkl), stock, out, dst)
        if filecmp.cmp(dst, os.path.join(stock, qkl), shallow=False):
            os.remove(dst)

    # 7. the disc image
    for name in os.listdir(out):          # files no step changed stay as they are on the disc
        if filecmp.cmp(os.path.join(out, name), os.path.join(stock, name), shallow=False):
            os.remove(os.path.join(out, name))
    puts = [] if filecmp.cmp(slus, slus_stock, shallow=False) else [f'{SLUS}={slus}']
    print('> writing the disc image ...', flush=True)
    ps2_iso.cmd_build(a.iso, a.out, [out], puts)
    print(f'\nmodded disc image: {a.out} ({os.path.getsize(a.out):,} bytes)')
    if puts:
        print(f'  {SLUS:20} {os.path.getsize(slus):>12,} bytes')
    for f in sorted(os.listdir(out)):
        print(f'  DATA/{f.upper():15} {os.path.getsize(os.path.join(out, f)):>12,} bytes')


if __name__ == '__main__':
    main()
