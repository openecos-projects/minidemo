#!/usr/bin/env python3
"""Generate immutable dispatch tables and demo assets for the small CPU ISA."""
import argparse
from pathlib import Path

p = argparse.ArgumentParser()
p.add_argument('output', type=Path)
p.add_argument('--uart-div', type=int, required=True)
a = p.parse_args()
assert 16 <= a.uart_div <= 16 * 65535 and a.uart_div % 16 == 0
out = ['    .section .rodata,"a"']
def data(name, values):
    out.append(name + ':')
    for i in range(0, len(values), 16):
        out.append('    .byte ' + ','.join(str(v) for v in values[i:i+16]))
def text(name, value):
    data(name, list(value.encode('ascii')) + [0])
def pointers(name, targets):
    out.extend(['    .balign 4', name + ':'])
    out.extend('    .word ' + t for t in targets)

text('banner', '\r\nECOS mini console\r\n')
text('help_text', 'h  Help\r\ni  System information\r\ne  Echo mode (ESC to return)\r\n'
     'd  Dump Flash page 0-F\r\nt  Run self-test\r\nq  Quit\r\n')
text('prompt_text', '> ')
text('info_text', 'CPU: ysyx_25010028, 16 registers, no RAM\r\n'
     'UART: optimized, 8N1, DIV=' + str(a.uart_div // 16) + '\r\n'
     'Flash: spi_fast, 0x0B read-only, 16 MiB window\r\n'
     'Demo pages: 0x30010000-0x30010FFF (256 bytes/page)\r\n')
text('unknown_text', '? Unknown command; h for help.\r\n')
text('echo_text', 'Echo mode; ESC returns.\r\n')
text('echo_done_text', '\r\nEcho done.\r\n')
text('quit_text', 'Console exited.\r\n')
text('page_prompt', 'Page [0-F]: ')
text('page_error', 'Invalid page; use 0-F.\r\n')
text('newline', '\r\n')
text('row_end', '|\r\n')
text('test_start', 'Self-test\r\n')
text('uart_pass', 'UART PASS (SCR + loopback)\r\n')
text('flash_pass', 'FLASH PASS (256 checks)\r\n')
text('all_pass', 'SELFTEST PASS\r\n')
text('uart_fail', 'UART FAIL\r\n')
text('flash_fail', 'FLASH FAIL\r\n')
text('rx_error_text', '\r\nUART RX error; input cleared.\r\n')
for i in range(16):
    text(f'page_header_{i}', f'\r\nFlash 0x{0x30010000+i*256:08X}\r\n')
    text(f'row_header_{i}', f'{i*16:02X}: ')
pointers('page_addresses', [f'0x{0x30010000+i*256:08x}' for i in range(16)])
pointers('page_headers', [f'page_header_{i}' for i in range(16)])
pointers('row_headers', [f'row_header_{i}' for i in range(16)])
commands = {ord(c): 'command_' + name for name in ['help', 'info', 'echo', 'dump', 'test', 'quit']
            for c in (name[0], name[0].upper())}
commands.update({c: 'command_wait' for c in (9, 10, 13, 32)})
pointers('command_table', [commands.get(i, 'command_unknown') for i in range(256)])
pointers('echo_table', ['echo_done' if i == 27 else 'echo_byte' for i in range(256)])
hexchars = '0123456789abcdef'
hexvalues = {ord(c): i for i, c in enumerate(hexchars)}
hexvalues.update({ord(c): i for i, c in enumerate(hexchars.upper())})
pointers('page_table', ['page_valid' if i in hexvalues else 'page_cancel' if i == 27
                      else 'page_wait' if i in (9, 10, 13, 32) else 'page_invalid'
                      for i in range(256)])
data('hex_value', [hexvalues.get(i, 0) for i in range(256)])
data('hex_high', [ord('0123456789ABCDEF'[i // 16]) for i in range(256)])
data('hex_low', [ord('0123456789ABCDEF'[i % 16]) for i in range(256)])
data('printable', [i if 32 <= i <= 126 else 46 for i in range(256)])
pointers('string_table', ['puts_done'] + ['puts_byte'] * 255)
pointers('quit_drain_table', ['quit_park' if i & 64 else 'quit_drain' for i in range(256)])
for name, bit, ready, wait in [('tx_status_table', 32, 'putchar_ready', 'putchar'),
                              ('rx_status_table', 1, 'getchar_ready', 'getchar'),
                              ('drain_table', 64, 'drain_ready', 'drain')]:
    pointers(name, ['rx_error' if i & 0x9e else ready if i & bit else wait
                   for i in range(256)])
pointers('loopback_status_table', ['test_fail' if i & 0x9e else 'loopback_ready'
                                 if i & 1 else 'loopback_retry' for i in range(256)])
pointers('loopback_count_table', ['loopback_next'] * 255 + ['test_fail'])
pointers('equal_table', ['check_ok' if i == 255 else 'test_fail' for i in range(511)])
pointers('flash_count_table', ['flash_check_next'] * 255 + ['test_pass'])
for name, nxt, done in [('hex_column_table', 'dump_hex_next', 'dump_ascii_start'),
                        ('ascii_column_table', 'dump_ascii_next', 'dump_row_done'),
                        ('row_next_table', 'dump_next_row', 'prompt')]:
    pointers(name, [nxt] * 15 + [done])
offsets = [0, 1, 15, 16, 31, 63, 127, 128, 191, 239, 240, 247, 248, 253, 254, 255]
out.extend(['    .balign 4', 'flash_checks:'])
for offset in offsets:
    for page in range(16):
        value = (offset + page * 53) % 256
        out.append(f'    .word 0x{0x30010000+page*256+offset:08x}, {-value}')
out.append('    .section .console_data,"a"')
for page in range(16):
    data(f'demo_page_{page}', [(i + page * 53) % 256 for i in range(256)])
a.output.parent.mkdir(parents=True, exist_ok=True)
a.output.write_text('\n'.join(out) + '\n')
