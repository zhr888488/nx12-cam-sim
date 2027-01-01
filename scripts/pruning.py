"""Shared by NX Python 3.6 and the external driver. No NX handles cross phases."""
import math


def empty_indexes(trial):
    rows = trial['operations']
    steps = trial['plan']['steps']
    names = [row['name'] for row in rows]
    if not names or len(set(names)) != len(names) or names != [s['name'] for s in steps]:
        raise ValueError('Ambiguous trial program')
    volumes = [row['incoming_mm3'] for row in rows]
    if not all(math.isfinite(v) and v > 0 for v in volumes):
        raise ValueError('Invalid trial IPW')
    return [i for i, step in enumerate(steps[:-1]) if step['mode'] == 'INDEX'
            and abs(volumes[i] - volumes[i+1]) < 1.e-6]


def match_paths(expected, observed):
    if len(expected) != len(observed):
        raise ValueError('Unexpected trial operation count')
    for a, b in zip(expected, observed):
        for op in (a, b):
            if (not op['has_path'] or op['needs_regen'] or not op.get('shapes') or
                    'unknown_motion' in op or not op['cutting_length'] > 0):
                raise ValueError('Unusable trial path: ' + op['name'])
        for key in ('name', 'kind', 'tool', 'events', 'length', 'cutting_length', 'motion_sha256'):
            if a[key] != b[key]:
                raise ValueError('Trial changed: ' + a['name'] + ' ' + key)


def retained_build(trial, cleanup):
    """Reconstruct the retained build report from immutable trial and cleanup records."""
    discard = empty_indexes(trial)
    rows = trial['operations']
    removed = [rows[i]['name'] for i in discard]
    if not discard or removed != cleanup['removed'] or cleanup['unloaded'] != 0:
        raise ValueError('Invalid cleanup record')
    match_paths(rows, cleanup['before'])
    kept = [dict(row, ipw_source='before_index_pruning') for i, row in enumerate(rows) if i not in discard]
    match_paths(kept, cleanup['after'])
    steps = [s for i, s in enumerate(trial['plan']['steps']) if i not in discard]
    plan = dict(trial['plan'], steps=steps, pruned_indexes=removed,
                trial_inputs_mm3=[[r['name'], r['incoming_mm3']] for r in rows],
                trial_paths={r['name']: r['motion_sha256'] for r in rows})
    return dict(trial, plan=plan, operations=kept, pruning_version=1)
