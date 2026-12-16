#!/usr/bin/env python3
"""Format boundary checks independently of the executing ROM firmware."""
import struct,sys,zlib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"));from image import pack,inspect
image=pack(b'\x13\0\0\0'*4,b'\x44\x33\x22\x11',16,2)
assert inspect(image)['entry_offset']==2
extended=image+b'\xff'*64+b'Flash data'
info=inspect(extended,flash=True)
assert info['boot_bytes']==len(image) and info['trailing_bytes']==74
assert info['payload_crc32_range']==[32,len(image)]
assert inspect(extended[:-1]+b'!',flash=True)==info
for blob,flash in [(extended,False),(image[:-1],True),(image+b'\0'*0x1000000,True)]:
    try:inspect(blob,flash=flash)
    except ValueError:pass
    else:raise AssertionError('Accepted invalid image length')
for offset in range(len(image)):
    bad=bytearray(image);bad[offset]^=1
    for candidate,flash in [(bad,False),(bad+b'extra',True)]:
        try:inspect(candidate,flash=flash)
        except ValueError:pass
        else:raise AssertionError(f'Undetected byte mutation {offset}')
for text,data,bss,entry in [(4,0,0,0),(32768,0,28672,32766),(4,28672,0,0)]:
    inspect(pack(b'\0'*text,b'\0'*data,bss,entry))
for text,data,bss,entry in [(0,0,0,0),(32772,0,0,0),(4,28676,0,0),(4,4,28672,0),(4,0,2,0),(4,0,0,1),(4,0,0,4)]:
    try:pack(b'\0'*text,b'\0'*data,bss,entry)
    except ValueError:pass
    else:raise AssertionError('Accepted invalid layout')
print('BOOT_IMAGE_FORMAT_PASS corruptions=52 boundaries=10')

# ELF packing checks use the independently compiled ROM-loadable application.
# Run with an ELF argument to check segment assembly against the raw image.
if len(sys.argv)>1:
    from image import pack_elf
    blob=pack_elf(Path(sys.argv[1]));inspect(blob,flash=True)
    print('BOOT_ELF_PACK_PASS')
