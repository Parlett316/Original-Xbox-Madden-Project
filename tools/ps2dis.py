"""Disassemble the PS2 Madden 09 ELF (SLUS_217.70, MIPS R5900), find constants and callers.

    python ps2dis.py <SLUS> <start VA> <end VA>      # disassemble
    python ps2dis.py <SLUS> --callers <VA>           # jal / j sites
    python ps2dis.py <SLUS> --float <value>          # lui/ori pairs and literals for a float
    python ps2dis.py <SLUS> --gp                     # $gp from .reginfo

The .text sections map at file offset + 0xFF000. Capstone's MIPS64 mode decodes most of the
R5900; its 128-bit ops (lq/sq, MMI) come out as '?' or as unrelated MSA/DSP mnemonics.
Globals are often reached as offset($gp). docs/findings.md section 8 has what was found.
"""
import struct
import sys

BASE = 0xFF000
TEXT = (0x8F580, 0x386500 + 0x3FCF58)        # file range of the three .text sections
REGINFO = 0x861B18


def load(path):
    return open(path, 'rb').read()


def dis(d, a, b):
    from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS64, CS_MODE_LITTLE_ENDIAN
    md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS64 + CS_MODE_LITTLE_ENDIAN)
    for va in range(a, b, 4):
        w = d[va - BASE:va - BASE + 4]
        ins = list(md.disasm(w, va))
        print(hex(va), w[::-1].hex(), (ins[0].mnemonic + ' ' + ins[0].op_str) if ins else '?')


def callers(d, t):
    jal, j = (3 << 26) | ((t >> 2) & 0x3FFFFFF), (2 << 26) | ((t >> 2) & 0x3FFFFFF)
    out = []
    for off in range(TEXT[0], TEXT[1], 4):
        w = struct.unpack_from('<I', d, off)[0]
        if w in (jal, j):
            out.append(('' if w == jal else 'j ') + hex(off + BASE))
    return out


def find_float(d, value):
    w = struct.unpack('<I', struct.pack('<f', value))[0]
    hi, lo = w >> 16, w & 0xFFFF
    code = []
    for off in range(TEXT[0], TEXT[1], 4):
        ins = struct.unpack_from('<I', d, off)[0]
        if ins >> 26 == 0x0F and ins & 0xFFFF == hi:          # lui rt, hi
            rt = (ins >> 16) & 31
            if lo == 0:
                code.append(hex(off + BASE))
                continue
            for k in range(1, 10):
                n = struct.unpack_from('<I', d, off + 4 * k)[0]
                if n >> 26 == 0x0D and (n >> 21) & 31 == rt and n & 0xFFFF == lo:
                    code.append(hex(off + BASE))
                    break
    lits, i, b = [], 0, struct.pack('<I', w)
    while (i := d.find(b, i)) >= 0:
        lits.append(hex(i))
        i += 1
    print(f'{value} = {w:#010x}')
    print('  lui/ori at', code)
    print('  literal at file offsets', lits[:40])


def main(argv):
    d = load(argv[0])
    if argv[1] == '--callers':
        print(callers(d, int(argv[2], 16)))
    elif argv[1] == '--float':
        find_float(d, float(argv[2]))
    elif argv[1] == '--gp':
        print(hex(struct.unpack_from('<6I', d, REGINFO)[5]))
    else:
        dis(d, int(argv[1], 16), int(argv[2], 16))


if __name__ == '__main__':
    main(sys.argv[1:])
