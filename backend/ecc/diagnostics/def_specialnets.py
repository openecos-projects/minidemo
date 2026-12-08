"""Compare DEF special nets across harmless writer formatting differences.

Only endpoint order and coordinate shorthand are normalized. Net names,
endpoint multiplicity, geometry order, layers, widths, vias and attributes
remain significant. Unsupported point syntax fails closed.
"""
import re


def specialnet_signature(text):
    section = re.search(
        r'(?ms)^\s*SPECIALNETS\s+(\d+)\s*;(.*?)^\s*END SPECIALNETS', text)
    if not section:
        raise ValueError('missing SPECIALNETS section')
    result = {}
    entries = re.findall(r'^\s*-\s+(\S+)(.*?);', section[2], re.S | re.M)
    for name, body in entries:
        if name in result:
            raise ValueError('duplicate special net')
        head, separator, tail = body.partition('+')
        if not separator:
            raise ValueError('special net has no attributes')
        pairs = re.findall(r'\(\s*(\S+)\s+(\S+)\s*\)', head)
        if re.sub(r'\(\s*(\S+)\s+(\S+)\s*\)', '', head).strip():
            raise ValueError('unsupported special-net endpoint syntax')
        tokens = re.findall(r'\(|\)|[^\s()]+', tail)
        normalized, previous = [], None
        i = 0
        while i < len(tokens):
            token = tokens[i]
            if token in ['NEW', 'ROUTED', 'FIXED', 'COVER']:
                previous = None
            if token != '(':
                if token in [')', '*']:
                    raise ValueError('unexpected coordinate token')
                normalized.append(token)
                i += 1
                continue
            try:
                end = tokens.index(')', i + 1)
            except ValueError as exc:
                raise ValueError('unterminated special-net point') from exc
            point = tokens[i + 1:end]
            if len(point) not in (2, 3):
                raise ValueError('unsupported special-net point')
            coordinates = []
            for axis, value in enumerate(point[:2]):
                if value == '*':
                    if previous is None:
                        raise ValueError('shorthand without preceding route point')
                    value = previous[axis]
                elif not re.fullmatch(r'-?\d+', value):
                    raise ValueError('unsupported coordinate')
                coordinates.append(value)
            if len(point) == 3 and not re.fullmatch(r'-?\d+', point[2]):
                raise ValueError('unsupported point extension')
            previous = coordinates
            normalized += ['(', *coordinates, *point[2:], ')']
            i = end + 1
        result[name] = {'endpoints': sorted(pairs), 'geometry_and_attributes': normalized}
    if len(result) != int(section[1]):
        raise ValueError('special-net count mismatch')
    return result
