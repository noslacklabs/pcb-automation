"""Experiment 3: Copper's guided router (engine v2) on the ic-tester board, hand-laid nets locked.

The committed board is fully routed. On a scratch copy every unlocked track and via is ripped up
(ripup='all'); the locked copper stays: the USB pair, the shunt's Kelvin pair and the ground
fan-out. Copper then routes the rest, and KiCad's DRC (run here, not by Copper) is the judge.
The result is compared with the committed board (Freerouting 1.9 + route_pcb.py clean-up).

    python eval/phase0/e3_route.py plan                 read-only analysis (pcb_route_plan)
    python eval/phase0/e3_route.py route <name> [budget_s] [limit_s] [plan.json]
                                                        rip up + route in work/route-<name>

Long job: run it in the background with output redirected to a log file. limit_s is a hard
wall-clock limit (default 5400 s) after which the process tree is killed.

Router v2 opens plane layers to signals for what it cannot finish otherwise ("plane rescue").
Set COPPER_V2_PLANES=0 in the environment to keep the In1 ground plane solid.
"""

import json
import os
import subprocess
import sys
import threading
import time

from board_stats import locked_fingerprint, stats
from common import NAME, RESULTS, SCRATCH, drc, fresh_copy, save, show, tool

HAND_LAID = ['USB_DP', 'USB_DM', '/Power/SHUNT_P', '/Power/SHUNT_N']


def log(*a):
    print(time.strftime('%H:%M:%S'), *a, flush=True)


def watchdog(limit_s):
    def kill():
        log(f'TIME LIMIT {limit_s} s reached: killing the process tree')
        if os.name == 'nt':
            subprocess.run(['taskkill', '/F', '/T', '/PID', str(os.getpid())])
        os._exit(124)
    t = threading.Timer(limit_s, kill)
    t.daemon = True
    t.start()


def plane_tracks(pcb, layer='In1.GND'):
    """Track segments on the ground-plane layer, by net: the plane is meant to stay solid."""
    import pcbnew
    board = pcbnew.LoadBoard(str(pcb))
    nets = {}
    for t in board.GetTracks():
        if t.GetClass() != 'PCB_VIA' and board.GetLayerName(t.GetLayer()) == layer:
            n = nets.setdefault(t.GetNetname(), [0, 0.0])
            n[0] += 1
            n[1] = round(n[1] + pcbnew.ToMM(t.GetLength()), 1)
    return {'layer': layer, 'segments': sum(v[0] for v in nets.values()),
            'length_mm': round(sum(v[1] for v in nets.values()), 1), 'nets': len(nets), 'by_net': nets}


def plan():
    project = fresh_copy('route-plan')
    ok, p, secs = tool('pcb_route_plan', project=str(project), ripup='all', heatmap=False)
    save('e3_plan_raw', p)
    nets = p.get('nets', [])
    rows = nets.get('rows', nets) if isinstance(nets, dict) else nets
    kinds = {}
    for r in rows if isinstance(rows, list) else []:
        kind = r[1] if isinstance(r, list) else r.get('kind')
        kinds[kind] = kinds.get(kind, 0) + 1
    out = {'ok': ok, 'seconds': secs, 'keys': sorted(p), 'board': p.get('board'), 'rules': p.get('rules'),
           'net_kinds': kinds, 'pours': p.get('pours'), 'suggested_plan': p.get('suggested_plan'), 'auto': p.get('auto'),
           'hot_spots': (p.get('hot_spots') or p.get('congestion', {}).get('hot_spots') if isinstance(p.get('congestion'), dict)
                         else p.get('hot_spots')),
           'error': {k: p.get(k) for k in ('error', 'message', 'fix') if k in p}}
    show('pcb_route_plan', out)
    save('e3_plan', out)


def route(name, budget_s, limit_s, plan_file=None):
    watchdog(limit_s)
    project = fresh_copy(f'route-{name}')
    pcb = project / f'{NAME}.kicad_pcb'
    before = {'stats': stats(pcb), 'drc': drc(project)}
    locked_before = locked_fingerprint(pcb)
    log('committed board:', json.dumps(before['stats'])[:400])

    plan_arg = json.loads(open(plan_file, encoding='utf-8').read()) if plan_file else {}
    if budget_s:
        plan_arg.setdefault('global', {})['time_budget_s'] = budget_s
    plan_arg = plan_arg or None
    args = {'project': str(project), 'ripup': 'all', 'render': False}
    if plan_arg:
        args['plan'] = plan_arg
    log(f'pcb_route_guided(ripup=all, plan={plan_arg}) ...')
    last = [0.0]

    def progress(frac, msg=''):
        if time.time() - last[0] > 20:
            last[0] = time.time()
            log(f'  progress {frac:.2f} {msg}')

    ok, r, secs = tool('pcb_route_guided', _progress=progress, **args)
    log(f'router returned ok={ok} after {secs} s')
    save(f'e3_route_raw_{name}', r)

    after = {'stats': stats(pcb), 'drc': drc(project)}
    locked_after = locked_fingerprint(pcb)
    out = {
        'run': name, 'plan': plan_arg, 'router_ok': ok, 'wall_seconds': secs,
        'copper_report': {k: r.get(k) for k in ('routed', 'total', 'percent', 'added', 'skipped', 'drc', 'not_written',
                                                'checkpoint', 'error', 'message', 'fix', 'notes', 'engine', 'work')
                          if k in r},
        'failed_count': len(r.get('failed', [])) if isinstance(r.get('failed'), list) else r.get('failed'),
        'failed_sample': (r.get('failed') or [])[:12] if isinstance(r.get('failed'), list) else None,
        'findings': [{k: f.get(k) for k in ('severity', 'code', 'message')} for f in (r.get('findings') or [])][:15],
        'committed': before, 'copper': after, 'tracks_on_plane_layer': plane_tracks(pcb),
        'locked_copper': {'items_before': len(locked_before), 'items_after': len(locked_after),
                          'missing': len(locked_before - locked_after), 'new_locked': len(locked_after - locked_before),
                          'survived_unchanged': locked_before <= locked_after},
    }
    show(f'route {name}', out)
    save(f'e3_route_{name}', out)
    log('done')


if __name__ == '__main__':
    if sys.argv[1] == 'plan':
        plan()
    else:
        route(sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 0, int(sys.argv[4]) if len(sys.argv) > 4 else 5400,
              sys.argv[5] if len(sys.argv) > 5 else None)
