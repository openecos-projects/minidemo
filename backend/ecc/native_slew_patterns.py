"""Auditable native SDC target-expression adaptation, without changing limits."""
import re

from sdc_compat import CORE_SLEW_LINE

PATTERNS = '{u_soc.*/* chip_buf_*/* reset_sync_*/*}'


def native_pattern_slew(source):
    """Replace only the reviewed command; preserve the Sizer conditional branch.

    Native power resolves an expanded collection very slowly. Raw patterns
    avoid that path. Empty alternatives must be filtered, because native
    electrical-limit commands reject an unmatched alternative. Acceptance
    requires comparing the exported effective targets against the original
    get_pins collection for the actual design.
    """
    lines = source.splitlines(keepends=True)
    matches = [i for i, line in enumerate(lines) if line.strip() == CORE_SLEW_LINE]
    if len(matches) != 1:
        raise ValueError('expected exactly one reviewed native slew command')
    i = matches[0]
    indent = re.match(r'^\s*', lines[i].rstrip('\r\n'))[0]
    body = [
        'set minidemo_slew_patterns {}',
        'foreach minidemo_slew_pattern '+PATTERNS+' {',
        '    if {[llength [get_pins -quiet -hierarchical $minidemo_slew_pattern]] > 0} {',
        '        lappend minidemo_slew_patterns $minidemo_slew_pattern',
        '    }',
        '}',
        'if {[llength $minidemo_slew_patterns] == 0} {error "empty native core slew targets"}',
        'set_max_transition 0.75 $minidemo_slew_patterns',
        'unset minidemo_slew_pattern minidemo_slew_patterns',
    ]
    lines[i] = ''.join(indent+line+'\n' for line in body)
    return ''.join(lines)


def exported_slew_targets(text):
    """Decode native write_sdc's Tcl word, list and literal glob escaping.

    Do not evaluate the exported file. Unexpected target types, multiple
    words, duplicate pins or a changed value fail closed.
    """
    import tkinter
    interp = tkinter.Tcl()
    result = []
    for line in text.splitlines():
        if not line.startswith('set_max_transition'):
            continue
        match = re.fullmatch(r'set_max_transition\s+(\S+)\s+\[get_pins (.*)\]', line)
        if not match or float(match[1]) != 0.75:
            raise ValueError('unexpected exported slew constraint: '+line)
        word = interp.splitlist(match[2])
        if len(word) != 1:
            raise ValueError('expected one exported target word')
        patterns = interp.splitlist(word[0])
        if len(patterns) != 1:
            raise ValueError('expected one exported pin pattern')
        # Native export escapes Tcl glob metacharacters in literal pin names.
        name = re.sub(r'\\([\\\[\]*?])', r'\1', patterns[0])
        result.append(name)
    if not result or len(result) != len(set(result)):
        raise ValueError('empty or duplicate effective slew targets')
    return set(result)
