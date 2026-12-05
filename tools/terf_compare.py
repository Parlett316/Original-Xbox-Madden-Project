"""Compare two TERF archives entry by entry, and their TDBs table by table.

    python terf_compare.py <a.dat> <b.dat>
    python terf_compare.py --layout <stock.dat> <new.dat> [...]   # pairs: stock, new, stock, new

--layout checks that a rebuilt archive keeps the entry layout the game relies on: it
finds an entry by adding the sizes since the last multiple-of-20 entry, each rounded
up to the archive's alignment (0x80 for the Xbox's GAMEDATA.dat, 0x40 for the PS2's
and for DB_TEAMS.dat on both), not by its directory offset alone. An archive whose
stock layout follows no rounding (template.dat) is reported as such and passes.

Made to compare the PS2 and Xbox copies of a data file (or the output of a
script run on each). Prints every entry whose bytes differ, its magic and size
on each side and, for TDB entries, the tables whose rows differ (row counts in
brackets). "none (layout only)" means the rows match and only their order or
packing differs.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'roster'))
import tdb  # noqa: E402
from headshots import terf_entries  # noqa: E402

DB_MAGIC = b'DB\x00\x08'


def entries(buf):
    data, ents = terf_entries(buf)
    return [(data + o, s) for o, s in ents]


def summed_misses(buf, align, comp=None):
    """Entries whose directory offset differs from the one the game works out: the last
    multiple-of-20 entry's offset plus the following sizes rounded up to `align`."""
    _, ents = terf_entries(buf)
    misses = []
    for n in range(1, len(ents)):
        base = n // 20 * 20
        pos = ents[base][0] + sum(-(-ents[m][1] // align) * align for m in range(base, n))
        if pos != ents[n][0]:
            misses.append(n)
    return misses


def layout_check(stock, new):
    """The rounding the stock archive follows, and the entries the new one breaks it at
    (ones stock already breaks are left out: the game must find those another way)."""
    best = min((0x20, 0x40, 0x80, 0x800), key=lambda a: len(summed_misses(stock, a)))
    known = set(summed_misses(stock, best))
    if len(known) * 4 > len(terf_entries(stock)[1]):
        return None, []                   # stock follows no rounding (template.dat): found by directory
    return best, [n for n in summed_misses(new, best) if n not in known]


def rows(db):
    return {name: list(t.rows()) for name, t in db.tables.items()}


def main(a, b):
    A, B = bytearray(open(a, 'rb').read()), bytearray(open(b, 'rb').read())
    ea, eb = entries(A), entries(B)
    print(f'entries: {len(ea)} vs {len(eb)}')
    for i in range(max(len(ea), len(eb))):
        x = ea[i] if i < len(ea) else None
        y = eb[i] if i < len(eb) else None
        bx = bytes(A[x[0]:x[0] + x[1]]) if x else b''
        by = bytes(B[y[0]:y[0] + y[1]]) if y else b''
        if x and y and bx == by:
            continue
        line = f'  [{i}] {bx[:4]} {len(bx)} vs {by[:4]} {len(by)}'
        if bx[:4] == DB_MAGIC and by[:4] == DB_MAGIC:
            ra, rb = rows(tdb.DB(A, x[0])), rows(tdb.DB(B, y[0]))
            diff = [f'{n}({len(ra.get(n, []))}/{len(rb.get(n, []))})' for n in sorted(set(ra) | set(rb))
                    if ra.get(n) != rb.get(n)]
            same_rows = [n for n in sorted(set(ra) & set(rb)) if ra[n] != rb[n]
                         and sorted(map(repr, ra[n])) == sorted(map(repr, rb[n]))]
            line += ' tables differing: ' + (', '.join(diff) if diff else 'none (layout only)')
            if same_rows:
                line += f'; same rows, other order: {", ".join(same_rows)}'
        print(line)


if __name__ == '__main__':
    if sys.argv[1:2] == ['--layout'] and len(sys.argv) >= 4 and len(sys.argv) % 2 == 0:
        bad = False
        for stock, new in zip(sys.argv[2::2], sys.argv[3::2]):
            align, broken = layout_check(open(stock, 'rb').read(), open(new, 'rb').read())
            bad |= bool(broken)
            what = f'align {align:#x}, ' if align else 'no rounding rule (directory offsets), '
            print(f'{os.path.basename(new)}: ' + what + (f'entries found wrongly: {broken}' if broken else 'layout ok'))
        sys.exit(1 if bad else 0)
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    main(*sys.argv[1:])
