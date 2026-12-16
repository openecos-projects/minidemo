#!/usr/bin/env python3
"""Build/inspect the 32-byte ECOS ROM image format."""
import argparse,struct,zlib,json,hashlib,os
from pathlib import Path
MAGIC=0x534f4345
TEXT_LIMIT=32768
DATA_LIMIT=28672

def check_header(header):
    if len(header)!=32:raise ValueError('Header must contain 32 bytes')
    magic,version,text,data,bss,entry,payload_crc,header_crc=struct.unpack('<8I',header)
    if magic!=MAGIC or version!=1:raise ValueError('Invalid image format')
    if zlib.crc32(header[:28])!=header_crc:raise ValueError('Header CRC mismatch')
    if text<4 or text>TEXT_LIMIT or data>DATA_LIMIT or bss>DATA_LIMIT:raise ValueError('Image exceeds SRAM bounds')
    if (text|data|bss)&3 or data+bss>DATA_LIMIT or entry>=text or entry&1:raise ValueError('Invalid image layout or entry')
    return dict(text_bytes=text,data_bytes=data,bss_bytes=bss,entry_offset=entry,payload_crc32=payload_crc)

def pack(text,data=b'',bss=0,entry=0):
    if len(text)%4 or len(data)%4:raise ValueError('Text and data must be word padded')
    payload=text+data
    head=struct.pack('<7I',MAGIC,1,len(text),len(data),bss,entry,zlib.crc32(payload))
    header=head+struct.pack('<I',zlib.crc32(head));check_header(header)
    return header+payload

def inspect(blob, *, flash=False):
    result=check_header(blob[:32]);length=result['text_bytes']+result['data_bytes']
    end=32+length
    if len(blob)<end or (not flash and len(blob)!=end):raise ValueError('Payload length mismatch')
    if flash and len(blob)>0x1000000:raise ValueError('Flash image exceeds 16 MiB')
    if zlib.crc32(blob[32:end])!=result['payload_crc32']:raise ValueError('Payload CRC mismatch')
    result.update(boot_bytes=end,payload_crc32_range=[32,end],trailing_bytes=len(blob)-end)
    return result

def pack_elf(path):
    """Pack a little-endian RV32 ELF; preserve explicit Flash test sections."""
    elf=Path(path).read_bytes()
    if elf[:7]!=b'\x7fELF\x01\x01\x01' or len(elf)<52:raise ValueError('Expected ELF32 little endian')
    fields=struct.unpack_from('<HHIIIIIHHHHHH',elf,16)
    kind,machine,version,entry,_,offset,_,_,_,_,size,count,names=fields
    if (kind,machine,version)!=(2,243,1) or size!=40 or not 0<=names<count:raise ValueError('Invalid RV32 executable')
    if offset+size*count>len(elf):raise ValueError('Truncated section table')
    sections=[struct.unpack_from('<10I',elf,offset+i*size) for i in range(count)]
    strings=sections[names];table=elf[strings[4]:strings[4]+strings[5]];allocated={}
    for s in sections:
        if not s[2]&2 or not s[5]:continue
        end=table.find(b'\0',s[0])
        if end<0:raise ValueError('Invalid section name')
        name=table[s[0]:end].decode('ascii')
        if name in allocated:raise ValueError('Duplicate section')
        if s[1]!=8 and s[4]+s[5]>len(elf):raise ValueError('Truncated section')
        allocated[name]=s
    if '.text' not in allocated:raise ValueError('Missing text')
    text=allocated.pop('.text');data=allocated.pop('.data',None);bss=allocated.pop('.bss',None)
    if text[3]!=0x80000000 or text[1]!=1:raise ValueError('Invalid text address/type')
    if data and (data[3]!=0x80008000 or data[1]!=1):raise ValueError('Invalid data address/type')
    data_end=0x80008000+(data[5] if data else 0)
    if bss and (bss[1]!=8 or bss[3]<data_end or bss[3]+bss[5]>0x8000f000):raise ValueError('Invalid BSS layout')
    raw=bytearray(pack(elf[text[4]:text[4]+text[5]],elf[data[4]:data[4]+data[5]] if data else b'',
                       bss[3]+bss[5]-data_end if bss else 0,entry-0x80000000))
    for name,s in sorted(allocated.items(),key=lambda item:item[1][3]):
        position=s[3]-0x30000000
        if s[1]!=1 or position<len(raw) or position+s[5]>0x1000000:raise ValueError('Unsupported allocated section: '+name)
        raw.extend(b'\xff'*(position-len(raw)));raw.extend(elf[s[4]:s[4]+s[5]])
    return bytes(raw)

def write_elf_image(elf,output):
    """Publish a content-bound image; failed packing cannot retain acceptance."""
    elf,output=Path(elf).resolve(),Path(output).resolve()
    stamp=output.with_name(output.name+'.manifest.json')
    stamp.unlink(missing_ok=True)
    digest=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
    inputs={str(p):digest(p) for p in [elf,Path(__file__).resolve()]}
    blob=pack_elf(elf)
    inspect(blob,flash=True)
    assert inputs=={p:digest(p) for p in inputs}, 'Image inputs changed while packing'
    output.parent.mkdir(parents=True,exist_ok=True)
    if not output.exists() or output.read_bytes()!=blob:
        temporary=output.with_name(output.name+'.tmp');temporary.write_bytes(blob);os.replace(temporary,output)
    record={'status':'PASS_PACKED_IMAGE','inputs':inputs,'image_sha256':digest(output)}
    temporary=stamp.with_suffix('.tmp');temporary.write_text(json.dumps(record,indent=2)+'\n');os.replace(temporary,stamp)
    return blob

def main():
    p=argparse.ArgumentParser();sub=p.add_subparsers(dest='action',required=True)
    make=sub.add_parser('pack');make.add_argument('--text',type=Path,required=True);make.add_argument('--data',type=Path);make.add_argument('--bss',type=int,default=0);make.add_argument('--entry',type=lambda x:int(x,0),default=0);make.add_argument('--out',type=Path,required=True)
    read=sub.add_parser('inspect');read.add_argument('image',type=Path)
    read.add_argument('--uart',action='store_true',help='Require exactly one packet without trailing Flash data')
    elf=sub.add_parser('pack-elf');elf.add_argument('elf',type=Path);elf.add_argument('--out',type=Path,required=True);a=p.parse_args()
    if a.action=='pack':blob=pack(a.text.read_bytes(),a.data.read_bytes() if a.data else b'',a.bss,a.entry);a.out.write_bytes(blob)
    elif a.action=='pack-elf':blob=write_elf_image(a.elf,a.out)
    else:blob=a.image.read_bytes()
    flash=a.action=='pack-elf' or (a.action=='inspect' and not a.uart)
    print(json.dumps(inspect(blob,flash=flash),indent=2))
if __name__=='__main__':main()
