#!/usr/bin/env python3
"""Tiny PNG statistics without PIL (Python 3.6+): size, share of non-background pixels, distinct colours.

  pngstat.py <file.png>  ->  "1400x1400, 37.2% drawn, 14 colours"

Used as a caption for layout renders: agents that cannot view images still learn whether the picture shows
anything (an empty render = 0.0% drawn). Supports 8-bit RGB / RGBA / grey / palette, non-interlaced
(what KLayout and ImageMagick write).
"""
import struct, sys, zlib


def read(path):
    data = open(path, "rb").read()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG")
    pos, idat, hdr = 8, b"", None
    while pos < len(data):
        n, typ = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + n]
        if typ == b"IHDR":
            hdr = struct.unpack(">IIBBBBB", body)
        elif typ == b"IDAT":
            idat += body
        pos += 12 + n
    w, h, depth, ctype, _, _, interlace = hdr
    if depth != 8 or interlace:
        raise ValueError("only 8-bit non-interlaced PNGs")
    bpp = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[ctype]
    raw = zlib.decompress(idat)
    stride = w * bpp
    prev = bytearray(stride)
    rows = []
    i = 0
    for _ in range(h):
        f = raw[i]
        line = bytearray(raw[i + 1:i + 1 + stride])
        i += 1 + stride
        for x in range(stride):
            a = line[x - bpp] if x >= bpp else 0
            b = prev[x]
            c = prev[x - bpp] if x >= bpp else 0
            if f == 1:
                line[x] = (line[x] + a) & 255
            elif f == 2:
                line[x] = (line[x] + b) & 255
            elif f == 3:
                line[x] = (line[x] + ((a + b) >> 1)) & 255
            elif f == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                line[x] = (line[x] + pr) & 255
        rows.append(bytes(line))
        prev = line
    return w, h, bpp, rows


def stats(path, step=2):
    w, h, bpp, rows = read(path)
    colours, drawn, total = {}, 0, 0
    bg = rows[0][:bpp]  # top-left pixel = background
    for y in range(0, h, step):
        r = rows[y]
        for x in range(0, w, step):
            px = r[x * bpp:(x + 1) * bpp]
            colours[px] = colours.get(px, 0) + 1
            total += 1
            if px != bg:
                drawn += 1
    return w, h, 100.0 * drawn / max(total, 1), len(colours)


if __name__ == "__main__":
    w, h, pct, n = stats(sys.argv[1])
    print("%dx%d, %.1f%% drawn, %d colours" % (w, h, pct, n))
