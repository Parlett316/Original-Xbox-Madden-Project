"""Franchise awareness-inflation fix for Madden NFL 07, 08 and 09 (Xbox, USA).

Root cause (same in all three):
  Player roles (Team Leader, Mentor, Franchise QB, ...) are applied by writing
  rating bonuses straight into the stored PLAY ratings. Assigning a role calls
  the self-bonus and teammate-bonus routines with remove=0; removing a role
  calls them with remove=1 and then clears the slot. But when a player who
  already holds two roles earns a better one, the role pass frees a slot by
  writing "no role" to PROL/PRL2 directly, without the remove calls. The
  displaced role's bonuses stay baked in and are applied again the next time
  the role is earned, so awareness ratchets toward 99.

Fix 1: the direct slot clear jumps to a code cave that first reverses the
       displaced role's bonuses (the game's own routines, remove=1), then does
       the original clear and returns.
Fix 2: the teammate-bonus handlers clamp with an unsigned compare, so a rating
       pushed below 0 wrapped to 99. "mov eax,99" becomes
       "cdq / inc edx / imul eax,edx,99", clamping to 0..99.

The cave sits in the XBE header page's zero padding (VA 0x10f00);
SizeOfHeaders is raised to 0x1000 so the loader maps it, and the .text digest
is recomputed. The header RSA signature can't be regenerated, so the result
needs a softmodded/modchipped console or an emulator.

Usage: python madden_awareness_fix.py <original default.xbe> <output .xbe>
The game is identified by its .text digest; any other build is refused.

PS2 Madden 09 (SLUS_217.70, USA) gets the same two fixes when given its ELF:
       python madden_awareness_fix.py <SLUS_217.70> <output SLUS_217.70>
  Fix 1: the role pass's slot clear (jal 0x81a960 at 0x198950, the twin of
         the Xbox 0x3e1ce5) calls a 27-instruction stub in the zero padding
         after .vutext (0x88b110) that reverses the displaced role's bonuses
         (0x199300 self, 0x199538 teammates, remove = 1) and then makes the
         original update call.
  Fix 2: the PS2's teammate handlers share one add-and-clamp helper
         (0x1974c0). Its "sltiu <100 else 99" becomes signed (slti), and its
         update call goes through a 4-instruction stub (zero padding at the end
         of the front-end code, 0x3d5bf0) that sets a negative result to 0.
The sites and both caves are checked byte for byte before anything is written.
"""
import hashlib
import struct
import sys

BASE = 0x10000
CAVE_VA = 0x10F00
CLAMP_OLD = bytes.fromhex('b863000000')   # mov eax, 0x63
CLAMP_NEW = bytes.fromhex('99426bc263')   # cdq; inc edx; imul eax, edx, 0x63

# Per game: the slot-clear site (24 bytes replaced), where to resume, the
# remove routines (cdecl: role, player, remove), the DB exec routine and the
# "update PLAY set <field> = ? where PGID = ?" query, the "no role" value,
# how the old role is found on the stack, and the clamp sites.
GAMES = {
    'dc5a24213bf36d52357e275db5db1c808768c602': dict(
        name='Madden NFL 09', site=0x3E1CE5, resume=0x3E1CFD,
        remove_self=0x3E08B0, remove_team=0x3E0A50, dbexec=0x427EB0, query=0x63D8BC,
        none=0x2D, player=0x38, field_reg='ebp', role_from='tag', role_base=0x28,
        tail='mov_edi_eax', clamps=(0x3DFFD8, 0x3E01D8, 0x3E03D8)),
    '0a60f542ff05a3d93734120aecb3e8c8253cfea2': dict(
        name='Madden NFL 08', site=0x3CCC85, resume=0x3CCC9D,
        remove_self=0x3CB850, remove_team=0x3CB9F0, dbexec=0x411230, query=0x612F04,
        none=0x2D, player=0x38, field_reg='ebp', role_from='tag', role_base=0x28,
        tail='mov_edi_eax', clamps=(0x3CB108, 0x3CB308, 0x3CB508)),
    '715f2804984309ff7576e07d697a9c6459329f8c': dict(
        name='Madden NFL 07', site=0x3A75A0, resume=0x3A75BC,
        remove_self=0x3A6400, remove_team=0x3A65A0, dbexec=0x3E5FB0, query=0x5F1FE4,
        none=0x1F, player=0x30, field_reg='edi', role_from='slot', role_base=0x1C,
        slot=0x14, tail=None, clamps=(0x3A58A8, 0x3A5AA8, 0x3A5C9C, 0x3A5EB8, 0x3A60B8)),
}
PUSH_FIELD = {'ebp': b'\x55', 'edi': b'\x57'}


def rel32(src_next, dst):
    return struct.pack('<i', dst - src_next)


def original_clear(g):
    """The 24 replaced bytes: mov edx,[esp+player]; push edx; push none;
    push field; push query; push ebx(0); call dbexec; add esp,0x14; +tail."""
    return (bytes.fromhex('8b5424') + bytes([g['player']]) + b'\x52' +
            b'\x6a' + bytes([g['none']]) + PUSH_FIELD[g['field_reg']] +
            b'\x68' + struct.pack('<I', g['query']) + b'\x53')


def build_cave(g):
    c = bytearray()

    def here():
        return CAVE_VA + len(c)

    if g['role_from'] == 'tag':
        # 08/09: old role = (ebp == 'PROL') ? [esp+base-4] : [esp+base]
        c += bytes.fromhex('0fbae510')                    # bt   ebp, 16 (CF=1 for PROL)
        c += bytes.fromhex('1bc0')                        # sbb  eax, eax
        c += bytes.fromhex('8b4484') + bytes([g['role_base']])  # mov eax, [esp+eax*4+base]
    else:
        # 07: old role = [esp + base + 4*[esp+slot]]
        c += bytes.fromhex('8b4424') + bytes([g['slot']])        # mov eax, [esp+slot]
        c += bytes.fromhex('8b4484') + bytes([g['role_base']])  # mov eax, [esp+eax*4+base]
    c += b'\x83\xf8' + bytes([g['none']])                 # cmp  eax, none
    je_at = len(c)
    c += bytes.fromhex('7400')                            # je   clear
    c += b'\x50'                                          # push eax           ; keep role
    c += bytes.fromhex('6a01')                            # push 1             ; remove
    c += bytes.fromhex('ff7424') + bytes([g['player'] + 8])  # push [player]
    c += b'\x50'                                          # push eax           ; role
    c += b'\xe8' + rel32(here() + 5, g['remove_self'])
    c += bytes.fromhex('83c40c')                          # add  esp, 0xc
    c += b'\x58'                                          # pop  eax
    c += bytes.fromhex('6a01')                            # push 1
    c += bytes.fromhex('ff7424') + bytes([g['player'] + 4])  # push [player]
    c += b'\x50'                                          # push eax
    c += b'\xe8' + rel32(here() + 5, g['remove_team'])
    c += bytes.fromhex('83c40c')                          # add  esp, 0xc
    c[je_at + 1] = len(c) - (je_at + 2)
    # original slot clear
    c += original_clear(g)
    c += b'\xe8' + rel32(here() + 5, g['dbexec'])
    c += bytes.fromhex('83c414')                          # add  esp, 0x14
    if g['tail'] == 'mov_edi_eax':
        c += bytes.fromhex('8bf8')                        # mov  edi, eax
    c += b'\xe9' + rel32(here() + 5, g['resume'])
    return bytes(c)


def expected_site(g):
    s = original_clear(g) + b'\xe8????' + bytes.fromhex('83c414')
    s += bytes.fromhex('8bf8') if g['tail'] == 'mov_edi_eax' else b'\xeb?'
    return s


def matches(data, pattern):
    return len(data) == len(pattern) and all(p == ord('?') or p == d for d, p in zip(data, pattern))


# --- PS2 Madden 09 (MIPS R5900 ELF; VA = file offset + 0xFF000) ---------------
PS2_BASE = 0xFF000
PS2_DBEXEC = 0x81A960          # the DB exec routine: (0, query, a2.., a3.., t0..)
PS2_UPDATE_QUERY = 0x117B48    # "update PLAY set ? = ? where PGID = ?"
PS2_SLOT_JAL = 0x198950        # role pass: clear PROL/PRL2 (field in $s2)
PS2_REMOVE_SELF, PS2_REMOVE_TEAM = 0x199300, 0x199538   # (role, player, remove)
PS2_CLAMP_SLTIU, PS2_CLAMP_JAL = 0x197528, 0x197534
PS2_SLOT_CAVE, PS2_CLAMP_CAVE = 0x88B110, 0x3D5BF0
PROL = 0x4C4F5250              # 'PROL' as the game builds it (lui 0x4c4f / ori 0x5250)
ZERO, V0, A0, A1, A2, A3, T0, S2, SP, RA = 0, 2, 4, 5, 6, 7, 8, 18, 29, 31


def _i(op, rs, rt, imm):
    return (op << 26) | (rs << 21) | (rt << 16) | (imm & 0xFFFF)


def _r(rs, rt, rd, funct):
    return (rs << 21) | (rt << 16) | (rd << 11) | funct


def _jal(t):
    return (3 << 26) | ((t >> 2) & 0x3FFFFFF)


def _j(t):
    return (2 << 26) | ((t >> 2) & 0x3FFFFFF)


def ps2_slot_cave():
    """Entered by jal from 0x198950 with $s2 = 'PROL' or 'PRL2'; the caller's frame
    holds the player's roles at 0($sp) (PROL) and 4($sp) (PRL2) and the player at
    0x24($sp). Reverse the displaced role's bonuses, then make the original call."""
    F = 0x10                                     # our frame; caller's sp = ours + F
    c = [
        _i(9, SP, SP, -F),                       # addiu sp, sp, -0x10
        _i(0x3F, SP, RA, 0),                     # sd    ra, 0(sp)
        _i(0xF, 0, V0, PROL >> 16),              # lui   v0, 0x4c4f
        _i(0xD, V0, V0, PROL & 0xFFFF),          # ori   v0, v0, 0x5250
        _i(5, S2, V0, 2),                        # bne   s2, v0, +2   (PRL2)
        _i(0x23, SP, A0, F + 4),                 #  lw   a0, 4(caller sp)   [delay]
        _i(0x23, SP, A0, F + 0),                 # lw    a0, 0(caller sp)   (PROL)
        _i(9, ZERO, V0, 0x2D),                   # addiu v0, zero, 0x2d     (no role)
        _i(4, A0, V0, 8),                        # beq   a0, v0, done
        _i(0x2B, SP, A0, 8),                     #  sw   a0, 8(sp)          [delay]
        _i(0x23, SP, A1, F + 0x24),              # lw    a1, player
        _jal(PS2_REMOVE_SELF),                   # jal   remove_self(role, player, 1)
        _i(9, ZERO, A2, 1),                      #  addiu a2, zero, 1       [delay]
        _i(0x23, SP, A0, 8),                     # lw    a0, 8(sp)
        _i(0x23, SP, A1, F + 0x24),              # lw    a1, player
        _jal(PS2_REMOVE_TEAM),                   # jal   remove_team(role, player, 1)
        _i(9, ZERO, A2, 1),                      #  addiu a2, zero, 1       [delay]
        # done: the original call, as set up at 0x198940..0x198954
        _i(0x37, SP, RA, 0),                     # ld    ra, 0(sp)
        _i(0x23, SP, T0, F + 0x24),              # lw    t0, player
        _i(0xF, 0, A1, (PS2_UPDATE_QUERY + 0x8000) >> 16),   # lui a1, hi
        _i(9, A1, A1, PS2_UPDATE_QUERY & 0xFFFF),           # addiu a1, a1, lo
        _r(S2, ZERO, A2, 0x2D),                  # move  a2, s2
        _i(9, ZERO, A3, 0x2D),                   # addiu a3, zero, 0x2d
        _r(ZERO, ZERO, A0, 0x2D),                # move  a0, zero
        _j(PS2_DBEXEC),                          # j     dbexec (returns to 0x198958)
        _i(9, SP, SP, F),                        #  addiu sp, sp, 0x10      [delay]
    ]
    return b''.join(struct.pack('<I', w) for w in c)


def ps2_clamp_cave():
    return b''.join(struct.pack('<I', w) for w in (
        _r(A3, ZERO, V0, 0x2A),                  # slt   v0, a3, zero
        _r(ZERO, V0, A3, 0x0B),                  # movn  a3, zero, v0
        _j(PS2_DBEXEC),                          # j     dbexec
        0,                                       #  nop
    ))


def patch_ps2(b):
    u32 = lambda va: struct.unpack_from('<I', b, va - PS2_BASE)[0]
    put = lambda va, w: struct.pack_into('<I', b, va - PS2_BASE, w)
    want = {PS2_SLOT_JAL: _jal(PS2_DBEXEC), PS2_SLOT_JAL + 4: _i(9, ZERO, A3, 0x2D),
            0x198948: _r(S2, ZERO, A2, 0x2D),
            PS2_CLAMP_SLTIU: _i(0xB, A3, V0, 0x64), PS2_CLAMP_JAL: _jal(PS2_DBEXEC),
            0x197518: _i(9, ZERO, 3, 0x63), 0x197530: _r(3, V0, A3, 0x0A)}
    for va, w in want.items():
        assert u32(va) == w, f'unexpected code at {va:#x}: not the stock PS2 Madden 09 SLUS'
    slot, clamp = ps2_slot_cave(), ps2_clamp_cave()
    assert len(slot) <= 0x88B180 - PS2_SLOT_CAVE and len(clamp) <= 0x3D5C00 - PS2_CLAMP_CAVE
    for va, code in ((PS2_SLOT_CAVE, slot), (PS2_CLAMP_CAVE, clamp)):
        assert not any(b[va - PS2_BASE:va - PS2_BASE + len(code)]), f'cave at {va:#x} is not free'
        b[va - PS2_BASE:va - PS2_BASE + len(code)] = code
    put(PS2_SLOT_JAL, _jal(PS2_SLOT_CAVE))
    put(PS2_CLAMP_SLTIU, _i(0xA, A3, V0, 0x64))  # slti v0, a3, 100
    put(PS2_CLAMP_JAL, _jal(PS2_CLAMP_CAVE))
    print('PS2 Madden 09: slot-clear stub %d bytes at %#x (hook %#x); clamp stub at %#x (hook %#x)'
          % (len(slot), PS2_SLOT_CAVE, PS2_SLOT_JAL, PS2_CLAMP_CAVE, PS2_CLAMP_JAL))


def main(src, dst):
    b = bytearray(open(src, 'rb').read())
    if b[:4] == b'\x7fELF':
        patch_ps2(b)
        open(dst, 'wb').write(b)
        print(f'wrote {dst}')
        return
    u32 = lambda o: struct.unpack_from('<I', b, o)[0]
    assert b[:4] == b'XBEH', 'not an XBE'
    assert u32(0x104) == BASE
    text_hdr = u32(0x120) - BASE
    t_va, t_vs, t_ra, t_rs = struct.unpack_from('<4I', b, text_hdr + 4)
    g = GAMES.get(bytes(b[text_hdr + 0x24:text_hdr + 0x38]).hex())
    if g is None or t_va != 0x11000:
        sys.exit('unrecognised XBE: this script targets retail Madden NFL 07/08/09 (USA) default.xbe')
    off = lambda va: va - t_va + t_ra

    site = bytes(b[off(g['site']):off(g['site']) + 24])
    assert matches(site, expected_site(g)), 'unexpected code at the slot-clear site'
    call = struct.unpack_from('<i', site, 15)[0]
    assert g['site'] + 19 + call == g['dbexec']
    if g['tail'] is None:  # 07: short jmp to resume
        assert g['site'] + 24 + struct.unpack_from('<b', site, 23)[0] == g['resume']
    else:
        assert g['site'] + 24 == g['resume']
    for a in g['clamps']:
        assert b[off(a) - 5:off(a) + 5] == bytes.fromhex('83f8637605') + CLAMP_OLD

    cave = build_cave(g)
    cave_off = CAVE_VA - BASE
    assert u32(0x108) <= cave_off and cave_off + len(cave) <= 0x1000 <= t_ra
    assert not any(b[cave_off:cave_off + len(cave)])

    b[cave_off:cave_off + len(cave)] = cave
    struct.pack_into('<I', b, 0x108, 0x1000)
    b[off(g['site']):off(g['site']) + 24] = b'\xe9' + rel32(g['site'] + 5, CAVE_VA) + b'\x90' * 19
    for a in g['clamps']:
        b[off(a):off(a) + 5] = CLAMP_NEW

    dig = hashlib.sha1(struct.pack('<I', t_rs) + bytes(b[t_ra:t_ra + t_rs])).digest()
    b[text_hdr + 0x24:text_hdr + 0x38] = dig

    open(dst, 'wb').write(b)
    print(f"{g['name']}: wrote {dst}")
    print('cave %d bytes at VA %#x; hook at %#x; clamp fixes at %s'
          % (len(cave), CAVE_VA, g['site'], ', '.join(hex(a) for a in g['clamps'])))


if __name__ == '__main__':
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
