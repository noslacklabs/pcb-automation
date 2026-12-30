"""Route stage: one interface, several engines, the same finish and the same judge for all of them.

    report = route.route(pcb, engine='copper', hand_laid=['USB_DP', 'USB_DM'], ground={...})
    report = route.route(pcb, engine=['freerouting', 'copper'], ...)      # the second engine routes what the first left

Engines:
- 'copper': Copper's built-in router (engine v2), through the copper adapter. Fast, deterministic,
  nothing to clean up; on a dense board it stops short of 100 % (docs/evaluation.md, experiment 3).
- 'freerouting': Freerouting 1.9 headless. Slower, needs clean-up, finishes dense boards.
- 'none': no router; only the finish below (after a manual change, or to redo the finish).
- a list of engines runs them in order on the same board: each one keeps the copper that is there
  and routes what is still open; an engine is skipped once nothing is open. Freerouting can be named
  twice: its second pass gets the routed board, moves the earlier router copper where it has to (never
  the locked copper) and finishes what the first pass left.

What every engine gets, before and after:
- Locked copper (recipes.py) is left alone. The stage proves it: every locked track and via is
  fingerprinted before and after, and a difference fails the gate.
- Router copper on the hand-laid nets is removed again.
- The finish (cleanup.py): ground pours and stitching when `ground` is given, then KiCad's DRC
  decides what else happens: the router's side of each short is removed and the open connections
  are closed one by one where the new copper clears everything else.
- KiCad's DRC with schematic parity is the judge. 'ok' needs: no error, no open connection, no
  parity difference, locked copper unchanged, and no track on a plane layer.

A routing run is a long job: it runs in a worker process with a time limit and a log file.
"""

import shutil
import sys
import time
from pathlib import Path

from . import kicad, layout, worker

ENGINES = ('copper', 'freerouting', 'none')


class RouteError(RuntimeError):
    pass


def _engine_copper(pcb, budget=None, plan=None, ripup='none'):
    """Worker job: Copper's router on the board's project."""
    from . import copper
    plan = dict(plan or {})
    if budget:
        plan.setdefault('global', {})['time_budget_s'] = budget
    last = [0.0]

    def progress(fraction, message=''):
        if time.time() - last[0] > 15:
            last[0] = time.time()
            print(f'{time.strftime("%H:%M:%S")} {fraction:.2f} {message}', flush=True)

    r = copper.route_guided(Path(pcb).parent, plan or None, ripup=ripup, progress=progress)
    keep = ('routed', 'total', 'percent', 'unrouted_before', 'unrouted_after', 'seconds', 'written', 'totals')
    out = {k: r[k] for k in keep if k in r}
    out['copper_engine'] = r.get('engine')          # Copper's own name for its router ('v2')
    failed = r.get('failed')
    if isinstance(failed, list):
        out['failed'] = [{k: f.get(k) for k in ('net', 'reason')} for f in failed[:20] if isinstance(f, dict)]
        out['failed_count'] = len(failed)
    return out


def _say(*words):
    print(time.strftime('%H:%M:%S'), *words, flush=True)


def _engine_freerouting(pcb, work, passes=30, ground=('GND',), reuse=False):
    """Worker job: export, Freerouting, import, and the clean-up only Freerouting needs.

    `reuse` skips the router and imports its last session again (same unrouted board only).
    """
    import pcbnew
    from . import cleanup, freerouting
    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    dsn, ses = work / (Path(pcb).stem + '.dsn'), work / (Path(pcb).stem + '.ses')
    b = pcbnew.LoadBoard(str(pcb))
    if reuse:
        if not ses.is_file():
            raise freerouting.FreeroutingError(f'no session to reuse at {ses}')
        ran = {'seconds': 0.0}
        _say('reusing', ses.name)
    else:
        freerouting.export_dsn(b, dsn)
        _say('Freerouting, at most', passes, 'passes; its own log is freerouting-java.log')
        ran = freerouting.run(dsn, ses, passes, log=work / 'freerouting-java.log')
        _say('Freerouting done:', ran)
        if ran.get('interrupted'):
            _say('WARNING: the run looks interrupted (optimiser', ran.get('optimiser_seconds'), 's,', ran.get('gui_errors'),
                 'window errors): the session is probably incomplete')
    freerouting.import_ses(b, ses)
    in_areas = cleanup.clear_copper_areas(b, set(ground))
    cleanup.fill(b)                 # the next engine and the open count must see the planes connect
    pcbnew.SaveBoard(str(pcb), b)
    _say('session imported;', len(in_areas), 'router items removed from hand-drawn copper areas')
    return {**ran, 'passes': passes, 'reused': bool(reuse), 'session': str(ses), 'removed_from_copper_areas': len(in_areas)}


def _grounds(ground):
    """`ground` as a list of complete entries."""
    return [{'net': 'GND', 'layers': ['F.Cu', 'B.Cu'], **g} for g in ([ground] if isinstance(ground, dict) else ground or [])]


def _finish(pcb, hand_laid=(), ground=None, gap_width=0.15, gap_clearance=0.15, silk=True, rounds=3, sizes=None):
    """Worker job: the clean-up after any engine. See the module's description. `sizes`: layout.fab_sizes."""
    import pcbnew
    from . import cleanup
    b = pcbnew.LoadBoard(str(pcb))
    vias = [tuple(v) for v in (sizes or {}).get('vias') or cleanup.VIAS]
    text = (sizes or {}).get('silk') or (0.8, 0.15)
    keep = cleanup.prune_hand_laid(b, hand_laid)        # removed items stay referenced until the end (SWIG)
    out = {'removed_from_hand_laid_nets': len(keep)}
    _say('finish:', len(keep), 'router items removed from the hand-laid nets')
    grounds = _grounds(ground)
    for g in grounds:
        keep += cleanup.pour_ground(b, g['net'], g['layers'], pads=g.get('pads', 'thermal'), area=g.get('area')) or []
        _say(g['net'], 'poured on', ', '.join(g['layers']))
    if grounds:
        cleanup.fill(b)
        pcbnew.SaveBoard(str(pcb), b)
        out.update({'island_vias': 0, 'islands_without_room': 0})
    for g in grounds:
        if g.get('stitch'):
            n = cleanup.stitch(b, g['net'], g['stitch'])
            out['stitching_vias'] = out.get('stitching_vias', 0) + n
            cleanup.fill(b)
            _say(n, 'stitching vias')
        added, stuck = cleanup.stitch_islands(b, g['net'])
        out['island_vias'] += added
        out['islands_without_room'] += stuck
        _say(added, 'island vias;', stuck, 'islands without room')
        cleanup.fill(b)
    cleanup.fill(b)
    pcbnew.SaveBoard(str(pcb), b)
    out.update({'shorts_removed': 0, 'gaps_closed': 0, 'left_open': []})
    out.setdefault('island_vias', 0)
    for n in range(rounds):
        report = kicad.drc_report(pcb, parity=False)
        gone = cleanup.remove_shorts(b, report)
        keep += gone
        out['shorts_removed'] += len(gone)
        _say(f'round {n + 1}: KiCad DRC lists', len(report.get('violations', [])), 'violations;', len(gone), 'router items removed')
        if gone:
            cleanup.fill(b)
            pcbnew.SaveBoard(str(pcb), b)
            report = kicad.drc_report(pcb, parity=False)
        unrouted = report.get('unconnected_items', [])
        _say(f'round {n + 1}:', len(unrouted), 'open connections')
        if not unrouted:
            out['left_open'] = []
            break
        closed, left = cleanup.close_gaps(b, unrouted, gap_width, gap_clearance, vias=vias)
        out['gaps_closed'] += closed
        out['left_open'] = left
        cleanup.fill(b)
        stitched = 0
        for g in grounds:               # new tracks can cut a piece off a pour: tie every piece down again
            added = cleanup.stitch_islands(b, g['net'], in_pads=True)[0]
            stitched += added
            out['island_vias'] += added
            cleanup.fill(b)
        pcbnew.SaveBoard(str(pcb), b)
        _say(f'round {n + 1}:', closed, 'closed,', len(left), 'left open,', stitched, 'island vias')
        if not closed and not stitched:
            break
    if silk:
        out['silk_refs_moved'], out['silk_refs_kept_on_fab'] = cleanup.silk_refs(b, *text)
    out['vias_in_pads'] = cleanup.vias_in_pads(b)
    b.BuildConnectivity()
    pcbnew.SaveBoard(str(pcb), b)
    _say('finish done')
    return out


def judge(pcb, before=None):
    """KiCad's verdict on a routed board, plus what DRC cannot see: locked copper and tracks on plane layers."""
    after = worker.call('pcb_automation.stats:snapshot', pcb=str(pcb))
    drc = kicad.drc(pcb)
    out = {'drc': drc, 'stats': after['stats'], 'tracks_on_plane_layers': after['plane_tracks']}
    survived = True
    if before is not None:
        was, now = {tuple(i) for i in before['locked']}, {tuple(i) for i in after['locked']}
        survived = was <= now
        out['locked_copper'] = {'before': len(was), 'after': len(now), 'missing': len(was - now), 'survived': survived}
    out['ok'] = drc['ok'] and survived and after['plane_tracks']['segments'] == 0
    return out


def route(pcb, engine='copper', *, hand_laid=None, ground=None, budget=None, plan=None, passes=30, reuse=False,
          restart=False, time_limit=5400, gap_track=(0.15, 0.15), silk=True, log=None):
    """Route the board `pcb` in place with one engine (or several, in order), finish it and judge it. Returns the report.

    `hand_laid`: nets laid in full by recipes (default: what the layout stage recorded).
    `ground`: {'net': 'GND', 'layers': ['F.Cu', 'B.Cu'], 'stitch': pitch, 'pads': 'thermal'} pours
    ground on the outer layers after routing and ties the pours together (cleanup.pour_ground). A list of these, for more
    than one ground: each after the first has an 'area' (points from the drill origin, Y up) that is its own.
    `budget` (seconds) and `plan` go to Copper's
    router, `passes` to Freerouting; `reuse` imports Freerouting's last session instead of running it
    (the board must be the unrouted one that session was made from). `time_limit` stops the engine
    and fails the stage.
    `gap_track` is the (width, clearance) of the tracks that close what the router left open.
    The unrouted board is kept as routing/<name>.unrouted.kicad_pcb (the layout stage writes it; a board
    routed without one gets it here, once). `restart` copies it back over the board before routing,
    so a second attempt starts from the layout and not from the earlier result.
    """
    engines = [engine] if isinstance(engine, str) else list(engine)
    unknown = [e for e in engines if e not in ENGINES]
    if unknown or not engines:
        raise RouteError(f'unknown engine {unknown or engine!r}; known: {", ".join(ENGINES)}')
    name = '+'.join(engines)
    pcb = Path(pcb).resolve()
    hand_laid = list(layout.hand_laid(pcb) if hand_laid is None else hand_laid)
    work = pcb.parent / 'routing'
    work.mkdir(exist_ok=True)
    log = Path(log) if log else work / f'{name}.log'
    unrouted = layout.unrouted_copy(pcb)
    if restart:
        if not unrouted.is_file():
            raise RouteError(f'restart: no unrouted board at {unrouted}; run the layout stage first')
        shutil.copyfile(unrouted, pcb)
    elif not unrouted.is_file():
        shutil.copyfile(pcb, unrouted)
    before = worker.call('pcb_automation.stats:snapshot', pcb=str(pcb))
    report = {'engine': name, 'pcb': str(pcb), 'log': str(log), 'hand_laid': hand_laid, 'router': []}
    t0 = time.time()
    try:
        open_now = None
        for i, e in enumerate(engines):
            if e == 'none':
                continue
            if open_now == 0:
                report['router'].append({'engine': e, 'skipped': 'nothing open'})
                continue
            t1 = time.time()
            if e == 'copper':
                # in this Python: Copper is here, and starts KiCad's by itself
                ran = worker.call('pcb_automation.route:_engine_copper', python=sys.executable, pcb=str(pcb), budget=budget,
                                  plan=plan, log=log, timeout=time_limit)
            else:
                first = not any(r['engine'] == 'freerouting' for r in report['router'])
                ran = worker.call('pcb_automation.route:_engine_freerouting', pcb=str(pcb),
                                  work=str(work if first else work / f'pass-{i + 1}'), passes=passes,
                                  ground=[g['net'] for g in _grounds(ground)] or ['GND'], reuse=reuse and first, log=log, timeout=time_limit)
            open_now = kicad.drc(pcb, parity=False)['unrouted']
            report['router'].append({**ran, 'engine': e, 'open_after': open_now, 'wall_seconds': round(time.time() - t1, 1)})
        report['router_seconds'] = round(time.time() - t0, 1)
        report['finish'] = worker.call('pcb_automation.route:_finish', pcb=str(pcb), hand_laid=hand_laid, ground=ground,
                                       gap_width=gap_track[0], gap_clearance=gap_track[1], silk=silk, sizes=layout.fab_sizes(pcb),
                                       log=log, timeout=1800)
    except worker.WorkerError as error:
        report.update({'error': str(error), 'ok': False, 'seconds': round(time.time() - t0, 1)})
        return report
    report['seconds'] = round(time.time() - t0, 1)
    report.update(judge(pcb, before))
    return report


def engines():
    """Which engines this machine can run: {'copper': bool, 'freerouting': bool}."""
    from . import copper, freerouting
    return {'copper': copper.installed_version() == copper.PINNED, 'freerouting': freerouting.available()}
