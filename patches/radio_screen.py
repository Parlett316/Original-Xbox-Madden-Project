"""Put Madden 07's EA SPORTS Radio screen into Madden 09's uis_all.dat.

Credit: MisterAlex did this first on PS2 Madden 09. The fourth Stats/Info row, its action value 0x5244
and the screen's place as group 17's entry 53 follow MisterAlex's handoff notes.

build_all.py --radio-show runs the second form; its buttons need radio_show.py --show ... --controls.

    python radio_screen.py <07 uis_all.dat> <09 uis_all.dat> <out uis_all.dat> --slot 47   # in Newspaper's place
    python radio_screen.py <07 uis_all.dat> <09 uis_all.dat> <out uis_all.dat> --slot 53 --menu   # as a new entry,
                                                           # opened by a 4th row in Franchise > Stats/Info
    python radio_screen.py --check <uis_all.dat> [...]                                     # no-change rebuild

uis_all.dat is a TERF of TERFs; the screens are LZH1 entries (docs/findings.md section 12). The
radio screen is 07's [17][26] and its compressed bytes are copied as they are. Offsets are packed
to 4 bytes. Run qkl_sync.py for both fe.qkl and game.qkl afterwards: each holds the file's header.
"""
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'loadscreen'))
from press_start_timer import chunks  # noqa: E402
from lzh1emu import compress, decompress  # noqa: E402

GROUP, RADIO = 17, 26
HUB = (2, 4)
ACTION = 0x5244                    # a pending-action value no other row uses
LABEL = b'EA SPORTS\xb0 RADIO'     # 0xb0 is the game font's TM sign

# Script edits to the radio screen, as (offset, 07 bytes, 09 bytes). A call (0x43) with the top bit
# set goes to the shared menu library by number, and 09 renumbered it: 0x333 -> 0x3af and
# 0x36d -> 0x3e9 (from lining up the screens both games have). The footer's icon numbers changed too.
RADIO_EDITS = [
    (0x1a436, '4333030080', '43af030080'),         # pass the event on (buttons do nothing without it)
    (0x1a5cb, '436d030080', '43e9030080'),
    (0x1a65f, '436d030080', '43e9030080'),
    (0x1a94a, '1003000000', '1001000000'),         # Help: icon 3 -> 1 (X)
    (0x1a964, '1001000000', '1002000000'),         # Back: icon 1 -> 2 (B)
]


def unpack(buf):
    """(bytes before DIR1, [(data, codec, unpacked size)]); codec None when there is no COMP chunk."""
    c, n = chunks(buf, 0), struct.unpack_from('<H', buf, 14)[0]
    out = []
    for k in range(n):
        o, s = struct.unpack_from('<II', buf, c[b'DIR1'] + 8 + 8 * k)
        codec = struct.unpack_from('<II', buf, c[b'COMP'] + 8 + 8 * k) if b'COMP' in c else (None, s)
        out.append((bytes(buf[c[b'DATA'] + o:c[b'DATA'] + o + s]),) + codec)
    return bytes(buf[:c[b'DIR1']]), out


def pack(head, entries):
    head = bytearray(head)
    struct.pack_into('<H', head, 14, len(entries))
    table, comp, data = b'', b'', bytearray()
    for raw, codec, size in entries:
        table += struct.pack('<II', 8 + len(data), len(raw))
        if codec is not None:
            comp += struct.pack('<II', codec, size)
        data += raw + bytes(-len(raw) % 4)
    out = bytes(head) + b'DIR1' + struct.pack('<I', 8 + len(table)) + table
    if comp:
        out += b'COMP' + struct.pack('<I', 8 + len(comp)) + comp
    return out + b'DATA' + struct.pack('<I', 8 + len(data)) + bytes(data)


def check(path):
    buf = open(path, 'rb').read()
    head, groups = unpack(buf)
    assert pack(head, groups) == buf, f'{path}: outer rebuild differs'
    for k, (raw, _, _) in enumerate(groups):
        assert pack(*unpack(raw)) == raw, f'{path}: group {k} rebuild differs'
    return head, groups


def edit(entry, edits):
    """Apply (offset, old hex, new hex) edits to an LZH1 entry and recompress it."""
    raw, codec, size = entry
    assert codec == 5
    d = bytearray(decompress(raw, size)[0])
    for at, old, new in edits:
        old, new = bytes.fromhex(old), bytes.fromhex(new)
        assert d[at:at + len(old)] == old, f'{at:#x}: {d[at:at + len(old)].hex()}, expected {old.hex()}'
        d[at:at + len(old)] = new
    _, (_, used), _, out = compress(bytes(d))
    assert decompress(out[:used], len(d))[0] == bytes(d)
    return out[:used], codec, len(d)


def push(v):
    return b'\x10' + struct.pack('<i', v)


def jump(at, to, op=b'\x40'):
    """push distance, jmp (or 0x3f: jz); the distance counts from the end of these 6 bytes."""
    return push(to - (at + 6)) + op


def hub_edit(entry):
    """Add the fourth Stats/Info row, EA SPORTS Radio, to the franchise hub's script.

    The new code goes at the end of the script, reached by three jumps written over existing
    instructions, which are repeated there. The label replaces string 0, a debug warning.
    """
    raw, codec, size = entry
    assert codec == 5
    d = bytearray(decompress(raw, size)[0])

    def swap(at, old, new):
        old = bytes.fromhex(old)
        assert d[at:at + len(old)] == old, f'hub {at:#x}: {d[at:at + len(old)].hex()}'
        assert len(new) == len(old)
        d[at:at + len(old)] = new

    table = struct.unpack_from('<I', d, 12)[0]              # strings: (1, length, offset)
    one, room, at = struct.unpack_from('<III', d, table)
    assert one == 1 and d[at:at + 7] == b'WARNING' and len(LABEL) < room
    d[at:at + len(LABEL) + 1] = LABEL + b'\0'
    struct.pack_into('<I', d, table + 4, len(LABEL))

    def detour(at, old, body, back):
        """Jump from `at` to new code at the end of the script; its last jump goes to `back`."""
        start = len(d)
        code = body(start)
        code += jump(start + len(code), back)
        swap(at, old, jump(at, start) + bytes(len(old) // 2 - 6))
        d.extend(code)

    opener = len(d)
    d.extend(bytes.fromhex('41 10 11003500 71 00 42 41 10 11003500 08 42 44'))      # Newspaper's, for [17][53]

    # the rows are added with (row, string, 0); row 4 follows Newspaper's
    row3 = bytes(d[0x46b36:0x46b58])
    assert row3[:14] == bytes.fromhex('41 1003000000 1099000000 6f 1000')
    row4 = row3.replace(push(3), push(4), 1).replace(push(0x99), push(0), 1)
    swap(0x46add, '411003000000', b'\x41' + push(4))       # row count
    old = '415548010000fbff'
    detour(0x46b58, old, lambda at: row4 + bytes.fromhex(old), 0x46b60)

    # row chosen: store the pending action, as rows 1 to 3 do
    old = '4110faffffff'
    def chosen(at):                                         # noqa: E306
        yes = push(ACTION) + bytes.fromhex('56 5c010000 faff 41 1001000000 57 503f0000 f9ff 43 899c0300 42 42 42')
        test = push(-6) + b'\x1a' + push(4) + b'\x36'
        n = len(yes) + 6
        return test + push(n) + b'\x3f' + yes + jump(at + len(test) + 6 + len(yes), 0x44a17) + bytes.fromhex(old)
    detour(0x44a09, old, chosen, 0x44a0f)

    # pending action: open the screen
    old = '555c010000fbff'
    def act(at):                                            # noqa: E306
        yes = b'\x41' + push(-6) + b'\x1a\x43' + struct.pack('<I', opener) + b'\x42\x42'
        return bytes.fromhex(old) + push(ACTION) + b'\x36' + push(len(yes)) + b'\x3f' + yes + bytes.fromhex(old)
    detour(0x43f6c, old, act, 0x43f73)

    _, (_, used), _, out = compress(bytes(d))
    assert decompress(out[:used], len(d))[0] == bytes(d)
    return out[:used], codec, len(d)


def put(groups, g, k, entry):
    head, entries = unpack(groups[g][0])
    assert k <= len(entries), f'group {g} has {len(entries)} entries'
    entries[k:k + 1] = [entry]
    raw = pack(head, entries)
    groups[g] = (raw, None, len(raw))


def main(argv):
    if argv[0] == '--check':
        for p in argv[1:]:
            check(p)
            print(p, 'rebuilds byte for byte')
        return
    src07, src09, dst = argv[:3]
    slot = int(argv[argv.index('--slot') + 1])
    donor = open(src07, 'rb').read()          # read only: 07 aligns its groups to 0x800, 09 to 4
    radio = unpack(unpack(donor)[1][GROUP][0])[1][RADIO]
    if '--raw' not in argv:
        radio = edit(radio, RADIO_EDITS)
    head, groups = check(src09)
    put(groups, GROUP, slot, radio)
    if '--menu' in argv:
        g, k = HUB
        put(groups, g, k, hub_edit(unpack(groups[g][0])[1][k]))
    open(dst, 'wb').write(pack(head, groups))
    check(dst)
    print(f'radio screen ({len(radio[0]):,} bytes, {radio[2]:,} unpacked) -> [{GROUP}][{slot}]; {os.path.getsize(dst):,} bytes')


if __name__ == '__main__':
    if len(sys.argv) < 3:
        raise SystemExit(__doc__)
    main(sys.argv[1:])
