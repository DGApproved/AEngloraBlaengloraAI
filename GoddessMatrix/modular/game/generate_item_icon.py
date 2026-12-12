#!/usr/bin/env python3
# Dependency-free PNG fallback icon generator for GoddessMatrix hotbar items.
import sys,struct,zlib
out=sys.argv[1]
W=H=64
pix=[[(0,0,0,0) for _ in range(W)] for _ in range(H)]
def rect(x0,y0,x1,y1,c):
    for y in range(max(0,y0),min(H,y1)):
        for x in range(max(0,x0),min(W,x1)):pix[y][x]=c
# warm wooden reference table silhouette
rect(9,17,55,27,(151,98,54,255));rect(13,27,20,56,(94,58,35,255));rect(44,27,51,56,(94,58,35,255))
rect(15,21,49,24,(208,154,91,255))
# small provenance emblem on tabletop: gold disc with dark AI glyph approximation
for y in range(17,27):
    for x in range(40,50):
        if (x-45)**2+(y-22)**2<=16:pix[y][x]=(238,205,104,255)
rect(43,20,44,25,(25,38,36,255));rect(47,20,48,25,(25,38,36,255));rect(44,20,47,21,(25,38,36,255));rect(44,22,47,23,(25,38,36,255))
raw=b''.join(b'\x00'+bytes(sum(row,())) for row in pix)
def chunk(t,d):return struct.pack('>I',len(d))+t+d+struct.pack('>I',zlib.crc32(t+d)&0xffffffff)
png=b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',W,H,8,6,0,0,0))+chunk(b'IDAT',zlib.compress(raw,9))+chunk(b'IEND',b'')
open(out,'wb').write(png)
