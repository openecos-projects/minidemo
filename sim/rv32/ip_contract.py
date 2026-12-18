"""Translate the RV32 integration contract into firmware constants and bus probes."""
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
MAP = HERE / 'ip_map.json'
MODES = {'rw', 'ro', 'wo', 'rc', 'w1c', 'claim', 'banked', 'keyed', 'reset_key', 'ignore'}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique(items):
    result = dict(items)
    require(len(items) == len(result), 'Duplicate JSON key')
    return result


def registers(port):
    step = port.get('width', 32) // 8
    items = [(step*i, reg) for i, reg in enumerate(port.get('registers', []))]
    items.extend((4*i, f'PRIORITY_{i}:rw') for i in range(1, port.get('priority_ids', 0)+1))
    items.extend((int(k, 0), v) for k, v in port.get('sparse', {}).items())
    names, result = set(), {}
    for offset, reg in items:
        name, mode = reg.split(':')
        require(mode in MODES and re.fullmatch('[A-Z][A-Z0-9_]*', name), f'Invalid register {reg}')
        require(name not in names and offset not in result, f'Duplicate register {reg}')
        require(0 <= offset < port['size'] and offset % step == 0, f'Invalid offset {reg}')
        result[offset] = name, mode
        names.add(name)
    return result


def validate(spec, firmware):
    ports = spec['ports']
    symbols = {}
    windows = []
    def define(key, val):
        require(key not in symbols, f'Duplicate symbol {key}')
        symbols[key] = val

    def window(name, base, size):
        require(re.fullmatch('[A-Z][A-Z0-9_]*', name), f'Invalid name {name}')
        require(0 <= base < base+size <= 2**32 and base % 4 == size % 4 == 0, name)
        for start, end, other in windows:
            require(base >= end or base+size <= start, f'Window overlap {name} / {other}')
        windows.append((base, base+size, name))
        define(name+'_BASE', base)
        define(name+'_SIZE', size)

    for name, (base, size) in spec['memory'].items():
        window(name, int(base, 0), size)
    irq = set()
    require(0 < len(ports) <= 32 and ports['plic']['priority_ids'] == 31, 'Bridge or PLIC capacity')
    for key, port in ports.items():
        name, base = port['firmware'], int(port['base'], 0)
        require(re.fullmatch('[a-z][a-z0-9_]*', key), key)
        window(name, base, port['size'])
        if key == 'flash':
            require(port['access'] == 'read_fetch' and not registers(port), 'Flash mapping')
            continue
        width = port.get('width', 32)
        require(width in (8, 32) and port['holes'] in ('ignore', 'error'), name)
        pointer = rf'#define\s+{name}\s+\(\(volatile uint{width}_t \*\)(0x[0-9a-fA-F]+)u\)'
        match = re.search(pointer, firmware)
        require(match and int(match[1], 16) == base, f'Firmware pointer {name}')
        regs = registers(port)
        require(regs, f'Missing registers {key}')
        for offset, (reg, _) in regs.items():
            define(f'{name}_{reg}_OFFSET', offset)
        if 'irq' in port:
            line = port['irq']
            require(type(line) is int and 1 <= line <= 31 and line not in irq, f'PLIC ID {line}')
            irq.add(line)
            define(name+'_IRQ', line)
    require(len(spec['pins']) == 8, 'Expected eight GPIOs')
    used = set()
    for pin, roles in enumerate(spec['pins']):
        for role, signal in roles.items():
            require(role in ('strap','alt0','alt1','input') and signal not in used, f'Pin {pin} {signal}')
            require(re.fullmatch(r'[a-z]\w*(?:\.\w+|\[\d+\])?', signal), signal)
            used.add(signal)
            suffix = re.sub(r'[^A-Z0-9]+', '_', signal.upper()).strip('_')
            define('PIN_'+suffix, pin)
    require(spec['pins'][0].get('strap') == 'uart_recovery', 'GPIO0 boot strap')
    return symbols


def check_memory(symbols):
    linker = (ROOT/'sw/rv32/link.ld').read_text()
    regions = {name: (int(base, 0), int(size) << {'K': 10, 'M': 20}[unit])
               for name, base, size, unit in re.findall(
                   r'(\w+)\s+\(\w+\)\s*:\s*ORIGIN\s*=\s*(0x\w+),\s*LENGTH\s*=\s*(\d+)([KM])', linker)}
    require(regions['FLASH'] == (symbols['FLASH_BASE'], symbols['FLASH_SIZE']), 'Linker Flash')
    iram, dram = regions['IRAM'], regions['DRAM']
    require(iram[0] == symbols['SRAM_BASE'] and sum(iram) == dram[0] and
            iram[1]+dram[1] == symbols['SRAM_SIZE'], 'Linker SRAM')
    soc = (ROOT/'rtl/rv32_soc.sv').read_text()
    require(f".RESET_PC(32'h{symbols['BOOTROM_BASE']:08x})" in soc and
            symbols['BOOTROM_SIZE'] == 4096, 'Reset vector or ROM size')
    boot = (ROOT/'ip/bootrom/sw/boot.c').read_text()
    for key, addr in [('FLASH', symbols['FLASH_BASE']), ('UART', symbols['UART_BASE']),
                      ('GPIO_IN', symbols['GPIO_BASE']+symbols['GPIO_PADIN_OFFSET']),
                      ('IRAM', iram[0]), ('DRAM', dram[0])]:
        require(re.search(rf'^#define {key} .*0x{addr:08x}u', boot, re.M), f'Boot address {key}')


def vectors(ports):
    # On this bridge UART addresses are word-aligned. The byte mask chooses the lane.
    for i, (name, port) in enumerate(ports.items()):
        base, size = int(port['base'], 0), port['size']
        selected = 1 << i
        byte = port.get('width') == 8
        if name == 'flash':
            for address in (base, base+size-4):
                for wr, fetch in ((0,0), (0,1), (1,0)):
                    yield address, wr, fetch, 15, 0, 0 if wr else selected, wr, 0
            continue
        regs = registers(port)
        offsets = set(regs)
        if size <= 64:
            offsets.update(range(0, size, 1 if byte else 4))
        else:
            offsets.update(o+4 for o in regs if o+4 < size)
            offsets.add(size-4)
        strict = port['holes'] == 'error'
        for off in sorted(offsets):
            mode = regs.get(off, ('', 'hole'))[1]
            for wr in (0, 1):
                error = strict and (mode == 'hole' or (wr and mode in ('ro','rc','reset_key')))
                mask = 1 << (off % 4) if byte else 15
                yield base+(off & ~3), wr, 0, mask, 0, selected, int(error), int(not wr and not error and mode == 'hole')
        yield base, 0, 1, 15, 0, 0, 1, 0
        for wr in (0, 1):
            for mask in range(16):
                if mask not in ((1,2,4,8) if byte else (15,)):
                    yield base, wr, 0, mask, 1, 0, 1, 0
            if not byte:
                for low in (1, 2, 3):
                    yield base+low, wr, 0, 15, 1, 0, 1, 0
            for edge in (base-4, base+size):
                if not any(int(p['base'], 0) <= edge < int(p['base'], 0)+p['size'] for p in ports.values()):
                    yield edge, wr, 0, 1 if byte else 15, 0, 0, 1, 0


def connections(spec, symbols):
    ports = spec['ports']
    signals = {p['irq']: key+'_irq' for key, p in ports.items() if 'irq' in p}
    for signal in signals.values():
        yield f'force dut.{signal}=0;'
    for irq, signal in signals.items():
        yield f'force dut.{signal}=1; #1;'
        yield f'if (dut.plic.irq_i !== 32\'h{1<<irq:08x}) $fatal(1,"PLIC {signal}");'
        yield f'force dut.{signal}=0;'
    for signal in signals.values():
        yield f'release dut.{signal};'
    yield 'restart();'
    # Exercise a valid reset key at the bridge without resetting the testbench.
    yield 'if (reset_pulses !== 0) $fatal(1,"unexpected reset");'
    cmd = symbols['RESET_CTRL_BASE'] + symbols['RESET_CTRL_COMMAND_OFFSET']
    reset_bit = 1 << list(ports).index('reset')
    yield f"transfer({cmd},1,0,15,32'h52535421,{reset_bit},0,0);"
    yield 'if (reset_pulses !== 1) $fatal(1,"software reset key");'
    yield 'restart();'
    for key, register in [('i2c','TXR'), ('gpio','PADDIR'), ('gptimer','PSCR'),
                          ('pwm','PSCR'), ('plic','ENABLE'), ('timer','MSIP')]:
        name = ports[key]['firmware']
        addr = symbols[name+'_BASE'] + symbols[name+'_'+register+'_OFFSET']
        target = 1 << list(ports).index(key)
        value = 1 if key == 'timer' else 0x5a
        yield f'transfer({addr},1,0,15,{value},{target},0,0);'
        yield f'transfer({addr},1,0,1,0,0,1,0);'
        yield f'transfer({addr},0,0,15,0,{target},0,0);'
        yield f'if (rsp_rdata !== {value}) $fatal(1,"{name} partial write side effect");'
    yield 'restart();'
    gpio = symbols['GPIO_BASE']
    index = 1 << list(ports).index('gpio')
    def write(reg, data):
        addr = gpio + symbols['GPIO_'+reg+'_OFFSET']
        return f'transfer({addr},1,0,15,{data},{index},0,0);'
    yield write('IOFCFG', 255)
    for alt in (0, 1):
        yield write('PINMUX', 255*alt)
        outputs = {i: pin[f'alt{alt}'] for i,pin in enumerate(spec['pins']) if f'alt{alt}' in pin}
        mask = sum(1<<i for i in outputs)
        yield f'if (gpio_oe !== {mask}) $fatal(1,"ALT{alt} enables");'
        for pin, signal in outputs.items():
            for val in (0, 1):
                yield f'force dut.{signal}={val}; #1;'
                yield f'if (gpio_o[{pin}] !== {val}) $fatal(1,"GPIO{pin} ALT{alt}");'
            yield f'release dut.{signal};'
        for i in range(8):
            yield f'gpio_i={1<<i}; #1;'
            for pin, roles in enumerate(spec['pins']):
                if 'input' in roles:
                    yield f'if (dut.{roles["input"]} !== {int(i==pin)}) $fatal(1,"GPIO{pin} input");'
    yield write('IOFCFG', 0)
    yield 'gpio_i=255; #1; if (dut.gpio.alt_i !== 0) $fatal(1,"GPIO input gate");'
    # Abort transfers in SETUP, ACCESS and RESPONSE.
    for phase in (1, 2, 3):
        yield f'req_addr={gpio}; req_rmask=15; req_write=0; req_fetch=0; req_valid=1;'
        yield f'repeat ({phase}) @(negedge clk); restart();'


def generate(out):
    spec = json.loads(MAP.read_text(), object_pairs_hook=unique)
    symbols = validate(spec, (ROOT/'sw/rv32/main.c').read_text())
    check_memory(symbols)
    header = ['#ifndef RV32_IP_MAP_H', '#define RV32_IP_MAP_H']
    header.extend(f'#define RV32_{key} 0x{val:08x}u' for key,val in symbols.items())
    (out/'ip_map.h').write_text('\n'.join(header+['#endif','']))
    ports = spec['ports']
    selects = ','.join('dut.'+name+'_select' for name in reversed(ports))
    declarations = ['wire [31:0] selects = {' + selects + '};']
    for name in ports:
        if name in ('timer', 'reset'):
            continue
        clk, rst = {'i2c': ('apb4_pclk','apb4_presetn'), 'flash': ('pclk','presetn')}.get(name, ('clk','resetn'))
        declarations.append(f'always @(clk) #1 if (dut.{name}.{clk} !== clk || dut.{name}.{rst} !== !reset) '
                            f'$fatal(1,"clock/reset {name}");')
    (out/'ip_ports.svh').write_text('\n'.join(declarations)+'\n')
    cases = ['transfer('+','.join(map(str,row))+');' for row in vectors(ports)]
    cases.extend(connections(spec, symbols))
    (out/'ip_cases.svh').write_text('\n'.join(cases)+'\n')
    return len(ports)
