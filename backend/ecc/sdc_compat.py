"""Conservative implementation-target compatibility; native signoff unchanged."""

CORE_SLEW_LINE = 'set_max_transition 0.75 [get_pins -hierarchical {u_soc.*/* chip_buf_*/* reset_sync_*/*}]'


def conservative_sizer_slew(sdc, *, pin_command=CORE_SLEW_LINE):
    """Keep native per-pin target; use a stricter global target inside OpenROAD.

    ECC Sizer embeds OpenROAD/OpenSTA, which rejects Pin objects for this SDC
    command and otherwise aborts the remainder of the sourced constraints.
    The global implementation target additionally covers pad outputs; it does
    not relax any core target. ECC native STA still receives the original pin
    target and all original I/O budgets, exceptions and library limits.
    """
    if sdc.splitlines().count(pin_command) != 1:
        raise ValueError('expected exactly one reviewed core slew command')
    if not pin_command.startswith('set_max_transition 0.75 [get_pins '):
        raise ValueError('unreviewed core slew command')
    block = '\n'.join([
        '# ECC Sizer/OpenROAD: stricter global optimization target; native STA retains pin scope.',
        'if {[llength [info commands ord::get_db]] != 0} {',
        '    puts "ECC_SLEW_SCOPE conservative_global_implementation"',
        '    set_max_transition 0.75 [current_design]',
        '} else {',
        '    puts "ECC_SLEW_SCOPE original_native_pin_target"',
        '    ' + pin_command,
        '}',
    ])
    return sdc.replace(pin_command, block)
