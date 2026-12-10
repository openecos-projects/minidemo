"""Interpret systemd observations without inferring tool or signoff success."""


def terminal_observation(properties, *, query_succeeded, admission_verified,
                         cgroup_exists):
    """Return terminal evidence, or None when an admitted job may still be live.

    A transient systemd unit can disappear after exit. Only accept that case
    after a successful recorded admission and removal of its exact cgroup.
    Missing units have no retained exit status; never report default zero as
    a successful execution. Read errors remain unknown and cannot free a slot.
    """
    if not query_succeeded or not admission_verified:
        return None
    if properties.get('MainPID') != '0':
        return None
    load, active = properties.get('LoadState'), properties.get('ActiveState')
    if cgroup_exists:
        return None
    if load == 'loaded' and active in ('inactive', 'failed'):
        return {'classification': 'TERMINAL_RETAINED_SERVICE',
                'properties': dict(properties)}
    if load == 'not-found' and active == 'inactive':
        result = dict(properties)
        result['Result'] = 'UNAVAILABLE_UNIT_GARBAGE_COLLECTED'
        result['ExecMainStatus'] = 'UNAVAILABLE_UNIT_GARBAGE_COLLECTED'
        return {'classification': 'TERMINAL_MISSING_UNIT_AND_CGROUP',
                'properties': result}
    return None
