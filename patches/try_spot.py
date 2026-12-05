"""Modern try spots for Madden 09 (default.xbe): a kick from the 15, a two-point try from the 2.

    python try_spot.py <in default.xbe> <out default.xbe>

Stock (the 2008 rule) puts every try on the 2: after a touchdown the play-result rules
(0x268dfa) set down 6, the "try" situation ([0x803504]+0x40 = 6), with the ball at
(0, 48.0), yards from midfield in the offense's direction. Since 2015 the NFL snaps a kick
from the 15 (a 33-yard kick) and a two-point try from the 2.

The ball can only move once the offense has picked its play. 0x258f70 loads a team's called
play into its play state ([0x7f07bc] + team * 0x12044) for the CPU and for the play-call
screen alike (traced in xemu), and then, for the offense's team only, runs the offense's
setup (0x2590b3: the team, its byte argument at [esp+0x28], against [0x803504]+0x48). Just
before that, at 0x2590a4, ebp holds the loaded play's formation set (SETL, returned by
0x1d84a0: 38 for Field Goal, 40 for FG Block, read in xemu). The play state's own copy of it
(+0x3028) is written later, so the hook reads ebp. There, for the offense's play on a try:

- a field-goal formation (SETL 38: Field Goal, Field Goal 2 and the fakes in every
  playbook) with the ball on the 2 (48.0) moves it to the 15 (35.0);
- any other play with the ball on the 15 moves it back to the 2;
- a spot a penalty moved (anything else) stays where it is.

So the last play the offense loads before the snap decides. It moves the ball with the
game's own setter, 0x294180(x, y), keeping the ball's x (the hash), before the players line
up (moving the spot at the play call put the formation on the new spot in xemu). A fake
field goal runs from the 15, as in the NFL.

The cave sits in free space after .XTLID's data (0x819a00, below the header-page caves that
patches/xbox360.py moves to 0x819b40), and the section grows to 0x819b40, writable, preloaded
and executable, as radio_show.py and xbox360.py grow it. Run it before radio_show.py and
xbox360.py. Like the other code patches, it doesn't recompute the section digest
(xbox360.py does).
"""
import struct
import sys

HOOK = 0x2590a4                                     # in 0x258f70, before the offense-only setup
HOOK_STOCK = bytes.fromhex('8b0d04358000')         # mov ecx, [0x803504]
SETTER = 0x294180
STATE = 0x803504
KICK_SET = 38                                       # SETL of the field-goal formation
TWO, FIFTEEN = 48.0, 35.0                           # the 2 and the 15, yards from midfield
CAVE_VA = 0x819a00
SECTION_END = 0x819b40                              # xbox360.py's DEST: keep clear


def f32(v):
    return struct.pack('<f', v)


def rel(at, target):
    return struct.pack('<i', target - (at + 5))


def cave(at):
    """Called from HOOK; does the replaced load last. Every other register is preserved."""
    parts = [
        ('60', None),                                   # pushad
        ('a1' + struct.pack('<I', STATE).hex(), None),  # mov eax, [0x803504]
        ('85c0', None),                                 # test eax, eax
        ('74', 'out'),                                  # je out
        ('83784006', None),                             # cmp dword ptr [eax+0x40], 6 (a try)
        ('75', 'out'),                                  # jne out
        ('8a4848', None),                               # mov cl, [eax+0x48] (the offense)
        ('3a4c244c', None),                             # cmp cl, [esp+0x4c] (the loaded team: [esp+0x28] at the hook)
        ('75', 'out'),                                  # jne out
        ('ba' + f32(TWO).hex(), None),                  # mov edx, 48.0 (to)
        ('be' + f32(FIFTEEN).hex(), None),              # mov esi, 35.0 (from)
        ('83fd%02x' % KICK_SET, None),                  # cmp ebp, 38 (the loaded play's SETL)
        ('75', 'other'),                                # jne other
        ('87f2', None),                                 # xchg edx, esi: a kick goes from 48.0 to 35.0
        ('other', None),
        ('397010', None),                               # cmp [eax+0x10], esi (the line of scrimmage)
        ('75', 'out'),                                  # jne out
        ('52', None),                                   # push edx (y)
        ('ff700c', None),                               # push dword ptr [eax+0xc] (x, unchanged)
        ('call', SETTER),                               # call 0x294180
        ('83c408', None),                               # add esp, 8
        ('out', None),
        ('61', None),                                   # popad
        ('8b0d' + struct.pack('<I', STATE).hex(), None),   # mov ecx, [0x803504] (the replaced load)
        ('c3', None),                                   # ret
    ]
    labels, pos = {}, at
    for code, arg in parts:                             # pass 1: label addresses
        if code in ('other', 'out'):
            labels[code] = pos
        else:
            pos += 5 if code == 'call' else len(bytes.fromhex(code)) + (1 if isinstance(arg, str) else 0)
    out = bytearray()
    for code, arg in parts:
        here = at + len(out)
        if code in ('other', 'out'):
            continue
        if code == 'call':
            out += bytes([0xe8]) + rel(here, arg)
        elif isinstance(arg, str):                      # short jump
            d = labels[arg] - (here + 2)
            assert -128 <= d < 128
            out += bytes.fromhex(code) + struct.pack('<b', d)
        else:
            out += bytes.fromhex(code)
    return bytes(out)


def sections(b):
    base = struct.unpack_from('<I', b, 0x104)[0]
    head = struct.unpack_from('<I', b, 0x120)[0] - base
    return base, head, [struct.unpack_from('<5I', b, head + 56 * k) for k in range(struct.unpack_from('<I', b, 0x11c)[0])]


def file_offset(b, va):
    _, _, secs = sections(b)
    for _, sva, vs, raw, rs in secs:
        if sva <= va < sva + min(vs, rs):
            return va - sva + raw
    raise SystemExit(f'no section holds {va:#x}')


def grow_last(b):
    """Make the last section (.XTLID) reach SECTION_END, writable, preloaded and executable."""
    base, head, secs = sections(b)
    k = len(secs) - 1
    fl, va, vs, raw, rs = secs[k]
    if va + min(vs, rs) >= SECTION_END:
        assert fl & 0x07 == 0x07, 'last section is not executable'
        return
    assert va < CAVE_VA and raw + rs <= len(b) and len(b) - raw <= 0x2000, 'last section is not .XTLID at the end'
    assert struct.unpack_from('<I', b, 0x10c)[0] == va + vs - base, 'image size'
    assert not any(b[raw + rs:]), 'data after the last section'
    del b[raw + rs:]
    size = SECTION_END - va
    b.extend(bytes(raw + size - len(b)))
    b.extend(bytes(-len(b) % 0x1000))
    struct.pack_into('<5I', b, head + 56 * k, 0x07, va, size, raw, size)   # as radio_show.py and xbox360.py
    struct.pack_into('<I', b, 0x10c, va + size - base)


def patch(b):
    o = file_offset(b, HOOK)
    assert bytes(b[o:o + 6]) == HOOK_STOCK, f'unexpected code at {HOOK:#x}'
    grow_last(b)
    code = cave(CAVE_VA)
    c = file_offset(b, CAVE_VA)
    assert CAVE_VA + len(code) <= SECTION_END and not any(b[c:c + len(code)]), 'cave space in use'
    b[c:c + len(code)] = code
    b[o:o + 6] = bytes([0xe8]) + rel(HOOK, CAVE_VA) + bytes([0x90])
    print(f'tries: a kick from the 15, two points from the 2 (hook {HOOK:#x}, cave {CAVE_VA:#x}-{CAVE_VA + len(code):#x})')


if __name__ == '__main__':
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    buf = bytearray(open(sys.argv[1], 'rb').read())
    patch(buf)
    with open(sys.argv[2], 'wb') as f:
        f.write(buf)
