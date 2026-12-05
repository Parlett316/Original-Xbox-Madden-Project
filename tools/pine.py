"""Read and write a running PCSX2's PS2 memory over PINE (EnablePINE = true, slot 28011).

    python pine.py read32 <addr> [count]      # words from EE RAM
    python pine.py dump <addr> <len> <out.bin>
    python pine.py watch <addr> [count] [seconds] [interval]   # print the words whenever they change
    python pine.py write32 <addr> <word> [word ...]
    python pine.py poke-elf <patched ELF> <VA>:<len> [...]      # copy code from an ELF into RAM
                                                    # (e.g. a patch, after loading a save state)

PINE is PCSX2's IPC protocol: a request is u32 total size, u8 opcode, arguments; a reply is
u32 total size, u8 result (0 = ok), data. Opcodes used: 0 read8, 2 read32, 3 read64, 6 write32.
PS2 ELF VAs here assume the SLUS layout (file offset + 0xFF000).
"""
import socket
import struct
import sys
import time


class Pine:
    def __init__(self, port=28011):
        self.s = socket.create_connection(('127.0.0.1', port), timeout=5)

    def _call(self, payload):
        self.s.sendall(struct.pack('<I', len(payload) + 4) + payload)
        head = self._recv(4)
        n = struct.unpack('<I', head)[0]
        body = self._recv(n - 4)
        if body[0] != 0:
            raise IOError('PINE request failed')
        return body[1:]

    def _recv(self, n):
        out = b''
        while len(out) < n:
            chunk = self.s.recv(n - len(out))
            if not chunk:
                raise IOError('PINE closed')
            out += chunk
        return out

    def read32(self, addr):
        return struct.unpack('<I', self._call(struct.pack('<BI', 2, addr)))[0]

    def read64(self, addr):
        return struct.unpack('<Q', self._call(struct.pack('<BI', 3, addr)))[0]

    def write32(self, addr, value):
        self._call(struct.pack('<BII', 6, addr, value))

    def write(self, addr, data):
        assert addr % 4 == 0 and len(data) % 4 == 0
        for i in range(0, len(data), 4):
            self.write32(addr + i, struct.unpack_from('<I', data, i)[0])

    def read(self, addr, n):
        out = bytearray()
        for a in range(addr, addr + n, 8):
            out += struct.pack('<Q', self.read64(a))
        return bytes(out[:n])


if __name__ == '__main__':
    p = Pine()
    cmd, a = sys.argv[1], sys.argv[2:]
    if cmd == 'read32':
        addr, count = int(a[0], 0), int(a[1], 0) if len(a) > 1 else 1
        print(' '.join(f'{p.read32(addr + 4 * i):08x}' for i in range(count)))
    elif cmd == 'dump':
        open(a[2], 'wb').write(p.read(int(a[0], 0), int(a[1], 0)))
    elif cmd == 'watch':
        addr = int(a[0], 0)
        count = int(a[1], 0) if len(a) > 1 else 1
        until = time.time() + (float(a[2]) if len(a) > 2 else 60)
        step = float(a[3]) if len(a) > 3 else 0
        last = None
        while time.time() < until:
            words = tuple(p.read32(addr + 4 * i) for i in range(count))
            if words != last:
                print(f'{time.time():.3f} ' + ' '.join(f'{w:08x}' for w in words), flush=True)
                last = words
            if step:
                time.sleep(step)
    elif cmd == 'write32':
        addr = int(a[0], 0)
        for i, w in enumerate(a[1:]):
            p.write32(addr + 4 * i, int(w, 16))
    elif cmd == 'poke-elf':
        elf = open(a[0], 'rb').read()
        for spec in a[1:]:
            va, n = (int(x, 0) for x in spec.split(':'))
            data = elf[va - 0xFF000:va - 0xFF000 + n]
            p.write(va, data)
            assert p.read(va, n) == data, f'readback differs at {va:#x}'
            print(f'{va:#x}: {n} bytes written')
    else:
        raise SystemExit(__doc__)
