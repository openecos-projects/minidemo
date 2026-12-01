"""Additional legacy baseline, without modifying the three accepted configurations."""
from common import *
VARIANTS=['all_oldip']
def sources(variant):
 assert variant=='all_oldip'
 s=ROOT/'rtl/vendor/old_ip/spi/rtl'
 return [ROOT/'rtl/vendor/ysyx_25010028.v',*[s/n for n in ['spi_defines.v','spi_clgen.v','spi_shift.v','spi_top.v','spi_flash.v']],ROOT/'rtl/vendor/old_ip/uart/rtl/uart_apb.v',HERE/'rtl/minidemo.sv']
def includes(variant):return [ROOT/'rtl/include',ROOT/'rtl/vendor/old_ip/spi/rtl',ROOT/'rtl/vendor/old_ip/uart/rtl']
def defines(variant):return []
def source_hashes(variant):
 files=sources(variant)+[HERE/'common.py',HERE/'oldip_common.py',ROOT/'rtl/include/soc_define.sv']
 files+=list((ROOT/'rtl/vendor/old_ip/uart/rtl/uart16550').glob('*.v'))
 return {str(p):sha(p) for p in files}
