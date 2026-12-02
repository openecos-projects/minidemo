#!/usr/bin/env python3
"""Generate the full 24-bit image for the independent N25Q address oracle."""
def create_data(out):
    # Independent address-derived oracle; full 24-bit address space initialized.
    # Data include zero/ones, 55/AA, walking ones/zeros and mixed address hashes.
    byte_text=[f'{i:02x}\n' for i in range(256)]
    # Publish atomically: other verification jobs may snapshot this image.
    image_tmp=out/'data.vmf.tmp'
    with image_tmp.open('w') as f:
        for base in range(0,1<<24,1<<16):
            chunk=[]
            for a in range(base,base+(1<<16)):
                page=(a>>8)&7
                if page<4: value=(0,255,85,170)[page]
                elif page==4: value=1<<(a&7)
                elif page==5: value=255^(1<<(a&7))
                else:
                    x=(a*0x9e3779b1+0x7f4a7c15)&0xffffffff; x^=x>>16
                    value=(x^(x>>8)^(x>>24))&255
                chunk.append(byte_text[value])
            f.writelines(chunk)
    image_tmp.replace(out/'data.vmf')
