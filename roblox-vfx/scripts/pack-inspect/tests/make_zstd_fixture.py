#!/usr/bin/env python3
"""Write a zstd copy of a binary .rbxm: every compressed chunk is unpacked and packed again with zstd
(newer Studio builds save zstd chunks). The tests use it to prove that the reader warns and exits 3 on
Python older than 3.14, and reads the file in full on 3.14+.

Needs Python 3.14+ (compression.zstd). Nothing from the input file is executed.
Usage:
  sandbox-exec -p '(version 1)(allow default)(deny network*)' python3.14 -I -B \\
    scripts/pack-inspect/tests/make_zstd_fixture.py IN.rbxm OUT.rbxm
Exit 0 written, 1 bad input, 2 usage or Python too old.
"""
import importlib.util
import os
import struct
import sys


def load_reader():
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'rbxm_vfx_manifest.py')
    spec = importlib.util.spec_from_file_location('rbxm_vfx_manifest', path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main(argv):
    if len(argv) > 1 and argv[1] in ('-h', '--help'):
        print(__doc__); return 0
    if len(argv) != 3:
        print(__doc__, file=sys.stderr)
        return 2
    try:
        import compression.zstd as zstd
    except ImportError:
        print('ERROR: needs Python 3.14+ (compression.zstd); this is %d.%d' % sys.version_info[:2], file=sys.stderr)
        return 2
    reader = load_reader()
    with open(argv[1], 'rb') as fh:
        data = fh.read()
    if data[:8] != b'<roblox!':
        print('ERROR: %s is not a binary .rbxm' % argv[1], file=sys.stderr)
        return 1
    out = bytearray(data[:32])
    p, packed, kept = 32, 0, 0
    while p + 16 <= len(data):
        name = data[p:p + 4]
        cl, ul, reserved = struct.unpack('<III', data[p + 4:p + 16])
        p += 16
        if cl == 0:  # stored uncompressed: keep as is
            body = data[p:p + ul]
            p += ul
            out += name + struct.pack('<III', 0, ul, reserved) + body
            kept += 1
        else:
            plain, problem = reader.decompress(data[p:p + cl], ul)
            p += cl
            if problem:
                print('ERROR: %s chunk: %s' % (name.decode('latin1'), problem), file=sys.stderr)
                return 1
            z = zstd.compress(plain)
            out += name + struct.pack('<III', len(z), ul, reserved) + z
            packed += 1
        if name.startswith(b'END'):
            break
    out += data[p:]
    with open(argv[2], 'wb') as fh:
        fh.write(out)
    print('%s: %d chunks packed with zstd, %d kept uncompressed, %d bytes' % (os.path.basename(argv[2]), packed, kept, len(out)))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
