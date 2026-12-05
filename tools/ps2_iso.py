"""Rebuild a PS2 disc image (ISO 9660 + UDF 1.02 bridge) with changed files, for PCSX2.

    python ps2_iso.py ls    <disc.iso> [DIR]
    python ps2_iso.py build <stock.iso> <out.iso> [<overlay dir> ...] [--put DISC/PATH=file ...]

`build` copies the stock image and replaces files on it. Each overlay dir's files go into
the disc's DATA folder by name, case ignored (build_all.py's data folder works as is);
--put names any other disc file (e.g. SLUS_217.70=patched.elf). Only files already on the
disc can be replaced. With no files at all the copy is the stock image byte for byte.

A PS2 disc carries two directory trees over the same file data: ISO 9660, which the
console and PCSX2 read, and UDF 1.02, which Windows shows when the image is mounted.
Both are updated. A file that fits in its old sectors is written in place (the rest of
its last sector zeroed); a larger one goes to the end of the image, and the volume size
(ISO PVD, UDF partition length in both descriptor sequences) grows to cover it. Stock
ends on a copy of the UDF anchor (the one at sector 256 is what readers use first); an
image that grew ends on a new copy, pointing at itself. UDF
descriptors get their tag checksum and CRC recomputed. After writing, both trees are
read back and every file is checked: replaced ones against their source, the others
against the stock image's extents.
"""
import os
import shutil
import struct
import sys

SECTOR = 2048


def sectors(n):
    return (n + SECTOR - 1) // SECTOR


# ---------------------------------------------------------------- ISO 9660

def iso_tree(f):
    """{PATH: (record file offset, lba, size)} for every file (no ';1'), upper case."""
    f.seek(16 * SECTOR)
    pvd = f.read(SECTOR)
    assert pvd[0] == 1 and pvd[1:6] == b'CD001', 'no ISO 9660 primary volume descriptor'
    out = {}

    def walk(lba, size, prefix):
        f.seek(lba * SECTOR)
        data = f.read(size)
        pos = 0
        while pos < size:
            n = data[pos]
            if n == 0:                    # records don't cross sectors
                pos = (pos // SECTOR + 1) * SECTOR
                continue
            ext, length = struct.unpack_from('<I', data, pos + 2)[0], struct.unpack_from('<I', data, pos + 10)[0]
            flags, ln = data[pos + 25], data[pos + 32]
            name = data[pos + 33:pos + 33 + ln]
            if name not in (b'\x00', b'\x01'):
                name = name.decode('latin1').split(';')[0].rstrip('.').upper()
                path = prefix + name
                if flags & 2:
                    walk(ext, length, path + '/')
                else:
                    out[path] = (lba * SECTOR + pos, ext, length)
            pos += n

    walk(struct.unpack_from('<I', pvd, 158)[0], struct.unpack_from('<I', pvd, 166)[0], '')
    return out


def iso_set(f, rec, lba, size):
    f.seek(rec + 2)
    f.write(struct.pack('<I', lba) + struct.pack('>I', lba) + struct.pack('<I', size) + struct.pack('>I', size))


# ---------------------------------------------------------------- UDF

def crc_itu(data):
    crc = 0
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) if crc & 0x8000 else crc << 1
            crc &= 0xffff
    return crc


def fix_tag(d):
    """Recompute a UDF descriptor tag's CRC (over its CRC length) and checksum, in place."""
    n = struct.unpack_from('<H', d, 10)[0]
    struct.pack_into('<H', d, 8, crc_itu(d[16:16 + n]))
    d[4] = (sum(d[0:4]) + sum(d[5:16])) & 0xff


def read_sector(f, s):
    f.seek(s * SECTOR)
    return bytearray(f.read(SECTOR))


class Udf:
    def __init__(self, f):
        self.f = f
        anchor = read_sector(f, 256)
        assert struct.unpack_from('<H', anchor, 0)[0] == 2, 'no UDF anchor at sector 256'
        self.vds = [struct.unpack_from('<II', anchor, o) for o in (16, 24)]   # (length, location): main, reserve
        self.pds = []                                                       # partition descriptor sectors
        fsd = None
        for length, loc in self.vds:
            for s in range(loc, loc + sectors(length)):
                d = read_sector(f, s)
                tid = struct.unpack_from('<H', d, 0)[0]
                if tid == 5:
                    self.pds.append(s)
                    self.part_start, self.part_len = struct.unpack_from('<II', d, 188)
                elif tid == 6 and fsd is None:
                    assert struct.unpack_from('<I', d, 212)[0] == SECTOR
                    fsd = struct.unpack_from('<I', d, 252)[0]
                elif tid == 8:
                    break
        d = read_sector(f, self.part_start + fsd)
        assert struct.unpack_from('<H', d, 0)[0] == 256, 'no UDF file set descriptor'
        self.files = {}
        self._walk(struct.unpack_from('<I', d, 404)[0], '')

    def _fe(self, block):
        s = self.part_start + block
        d = read_sector(self.f, s)
        assert struct.unpack_from('<H', d, 0)[0] == 261, f'no file entry at sector {s}'
        adtype = struct.unpack_from('<H', d, 34)[0] & 7
        l_ea, l_ad = struct.unpack_from('<II', d, 168)
        size = struct.unpack_from('<Q', d, 56)[0]
        step = {0: 8, 1: 16}[adtype]
        ads = []
        for o in range(176 + l_ea, 176 + l_ea + l_ad, step):
            ln, pos = struct.unpack_from('<II', d, o)
            ads.append((o, ln & 0x3fffffff, pos))
        return s, d, adtype, size, ads

    def _walk(self, block, prefix):
        s, d, adtype, size, ads = self._fe(block)
        data = b''
        for _, ln, pos in ads:
            self.f.seek((self.part_start + pos) * SECTOR)
            data += self.f.read(ln)
        data = data[:size]
        pos = 0
        while pos + 38 <= len(data):
            assert struct.unpack_from('<H', data, pos)[0] == 257, 'bad file identifier'
            chars, l_fi = data[pos + 18], data[pos + 19]
            icb = struct.unpack_from('<I', data, pos + 24)[0]
            l_iu = struct.unpack_from('<H', data, pos + 36)[0]
            raw = data[pos + 38 + l_iu:pos + 38 + l_iu + l_fi]
            if not chars & 8:             # not the parent entry
                name = (raw[1:].decode('latin1') if raw[:1] == b'\x08' else raw[1:].decode('utf-16-be')).upper()
                if chars & 2:
                    self._walk(icb, prefix + name + '/')
                else:
                    fs, fd, fad, fsize, fads = self._fe(icb)
                    self.files[prefix + name] = (fs, fad, fsize, fads)
            pos += (38 + l_iu + l_fi + 3) & ~3

    def extent(self, path):
        """(first sector, size) of a file's data."""
        fs, fad, fsize, fads = self.files[path]
        return self.part_start + fads[0][2], fsize

    def set(self, path, lba, size):
        fs, fad, fsize, fads = self.files[path]
        assert len(fads) == 1 and size < 0x40000000, f'{path}: only single-extent files'
        d = read_sector(self.f, fs)
        struct.pack_into('<QQ', d, 56, size, sectors(size))
        o = fads[0][0]
        ln = struct.unpack_from('<I', d, o)[0]
        struct.pack_into('<II', d, o, (ln & 0xc0000000) | size, lba - self.part_start)
        fix_tag(d)
        self.f.seek(fs * SECTOR)
        self.f.write(d)

    def grow_partition(self, end_sector):
        if self.part_start + self.part_len >= end_sector:
            return
        for s in self.pds:
            d = read_sector(self.f, s)
            struct.pack_into('<I', d, 192, end_sector - self.part_start)
            fix_tag(d)
            self.f.seek(s * SECTOR)
            self.f.write(d)


# ---------------------------------------------------------------- commands

def listing(f):
    iso, udf = iso_tree(f), Udf(f)
    rows = []
    for path, (rec, lba, size) in sorted(iso.items(), key=lambda kv: kv[1][1]):
        u = udf.extent(path) if path in udf.files else None
        rows.append((path, lba, size, u == (lba, size)))
    return rows, udf


def cmd_ls(iso_path, folder=None):
    with open(iso_path, 'rb') as f:
        rows, udf = listing(f)
    print(f'UDF partition {udf.part_start} + {udf.part_len} sectors')
    for path, lba, size, same in rows:
        if folder is None or path.startswith(folder.upper().rstrip('/') + '/'):
            print(f'{lba:>8} {size:>13,}  {path}{"" if same else "   (UDF differs!)"}')


def cmd_build(stock, out, overlay_dirs, puts):
    with open(stock, 'rb') as f:
        iso = iso_tree(f)
    changes = {}                          # disc path -> source file
    for dir_ in overlay_dirs:
        for name in sorted(os.listdir(dir_)):
            src = os.path.join(dir_, name)
            if os.path.isfile(src):
                changes['DATA/' + name.upper()] = src
    for p in puts:
        disc, src = p.split('=', 1)
        changes[disc.upper().replace('\\', '/').lstrip('/')] = src
    missing = [p for p in changes if p not in iso]
    if missing:
        raise SystemExit(f'not on the disc (only existing files can be replaced): {", ".join(missing)}')

    print(f'copying {stock} -> {out}')
    shutil.copyfile(stock, out)
    with open(out, 'r+b') as f:
        udf = Udf(f)
        f.seek(0, 2)
        end = stock_end = f.tell() // SECTOR
        for path, src in sorted(changes.items()):
            rec, lba, size = iso[path]
            assert path in udf.files and udf.extent(path) == (lba, size), f'{path}: ISO and UDF disagree'
            data = open(src, 'rb').read()
            if sectors(len(data)) <= sectors(size):
                where, at = 'in place', lba
            else:
                where, at = 'moved to the end', end
                end += sectors(len(data))
            f.seek(at * SECTOR)
            f.write(data + b'\0' * (sectors(len(data)) * SECTOR - len(data)))
            iso_set(f, rec, at, len(data))
            udf.set(path, at, len(data))
            print(f'  {path:24} {size:>13,} -> {len(data):>13,} bytes, {where} (sector {at})')
        f.seek(0, 2)
        assert f.tell() == end * SECTOR
        if end > stock_end:               # stock's own sizes stay as they are otherwise
            anchor = read_sector(f, stock_end - 1)
            if struct.unpack_from('<H', anchor, 0)[0] == 2:   # stock ends on a UDF anchor: end on one again
                struct.pack_into('<I', anchor, 12, end)
                fix_tag(anchor)
                f.seek(end * SECTOR)
                f.write(anchor)
                udf.grow_partition(end)
                end += 1
            else:
                udf.grow_partition(end)
            f.seek(16 * SECTOR + 80)
            f.write(struct.pack('<I', end) + struct.pack('>I', end))

    # read both trees back and check every file
    with open(stock, 'rb') as fs, open(out, 'rb') as fo:
        before = {p: (lba, size) for p, _, lba, size in [(p, *v) for p, v in iso_tree(fs).items()]}
        rows, udf2 = listing(fo)
        for path, lba, size, same in rows:
            assert same, f'{path}: ISO and UDF disagree after the build'
            if path in changes:
                fo.seek(lba * SECTOR)
                assert fo.read(size) == open(changes[path], 'rb').read(), f'{path}: wrong data'
            else:
                assert (lba, size) == before[path], f'{path}: moved'
                fo.seek(lba * SECTOR)
                fs.seek(lba * SECTOR)
                if size <= 64 << 20:      # big untouched files: extents checked above
                    assert fo.read(size) == fs.read(size), f'{path}: data changed'
    print(f'{out}: {os.path.getsize(out):,} bytes, {len(changes)} file(s) replaced, both trees check out')


def main(argv):
    if argv[:1] == ['ls'] and len(argv) in (2, 3):
        return cmd_ls(*argv[1:])
    if argv[:1] == ['build'] and len(argv) >= 3:
        rest, puts, dirs = argv[3:], [], []
        while rest:
            a = rest.pop(0)
            if a == '--put':
                puts.append(rest.pop(0))
            else:
                dirs.append(a)
        return cmd_build(argv[1], argv[2], dirs, puts)
    raise SystemExit(__doc__)


if __name__ == '__main__':
    main(sys.argv[1:])
