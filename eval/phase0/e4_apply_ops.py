"""Experiment 4: Copper as a library. `sch/ops.py: apply_ops(pr, ops)` called from a script.

A. A tiny intent (connector, LDO, LED) declared as parts + pin-to-net connections in Python.
   The same declaration emits the Copper ops and the expected netlist. apply_ops writes the
   schematic; KiCad's ERC and our parity check judge it. Then one connection is deliberately
   moved and the parity check must fail.
B. Scale: the parts and nets of one ic-tester channel sheet (KiCad's own netlist of the scratch
   copy) are replayed as one ops batch into an empty project. Time, ERC, parity.
C. An edit on one of our generated sheets: a test point added to an existing net through ops.

No MCP server and no tool registry is involved in the apply_ops calls: only the package.
"""

import shutil
import sys
import time

from common import (NAME, SCRATCH, components, copper_env, erc, fresh_copy, netlist, parity, save, show, tool)

copper_env()
from copper_kicad import project as P  # noqa: E402
from copper_kicad.mcp.registry import ToolError  # noqa: E402
from copper_kicad.sch.ops import apply_ops  # noqa: E402

POWER = {'GND', '+5V', '+3V3', 'VBUS'}


# --- a minimal "intent" layer: parts and pin-to-net connections; ops and expected nets come from it

class Intent:
    def __init__(self):
        self.parts, self.nets, self.nc = [], {}, []

    def add(self, ref, lib_id, value, footprint, pins, **fields):
        self.parts.append({'ref': ref, 'lib_id': lib_id, 'value': value, 'footprint': footprint, 'fields': fields})
        for pin, net in pins.items():
            if net is None:
                self.nc.append(f'{ref}.{pin}')
            else:
                self.nets.setdefault(net, []).append((ref, str(pin)))

    def ops(self, flags=()):
        ops = [{'op': 'place', 'lib_id': p['lib_id'], 'ref': p['ref'], 'value': p['value'], 'footprint': p['footprint'],
                **({'fields': p['fields']} if p['fields'] else {})} for p in self.parts]
        ops += [{'op': 'connect', 'pins': [f'{r}.{p}' for r, p in pins], 'net': net} for net, pins in self.nets.items()]
        if self.nc:
            ops.append({'op': 'no_connect', 'pins': self.nc})
        ops += [{'op': 'pwr_flag', 'net': n} for n in flags]
        return ops

    def expected(self):
        return {net: sorted(pins) for net, pins in self.nets.items()}


def new_project(name):
    root = SCRATCH / 'work' / name
    if root.exists():
        shutil.rmtree(root)
    ok, r, _ = tool('project_create', name=name, dir=str(root), template='blank')
    if not ok:
        sys.exit(f'project_create failed: {r}')
    return P.resolve(str(root))


def apply(pr, ops, **kw):
    t0 = time.time()
    try:
        r = apply_ops(pr, ops, **kw)
        return True, r, round(time.time() - t0, 1)
    except ToolError as e:
        return False, e.to_dict(), round(time.time() - t0, 1)


def brief(r):
    return {k: (v if not isinstance(v, list) else f'{len(v)} entries: {v[:4]}') for k, v in r.items()
            if k in ('changed', 'refs', 'warnings', 'revision', 'file', 'error', 'message', 'fix', 'code')}


def part_a():
    it = Intent()
    it.add('J1', 'Connector_Generic:Conn_01x02', 'VIN 5V', 'Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical',
           {1: 'VIN', 2: 'GND'})
    it.add('U1', 'Regulator_Linear:AP2112K-3.3', 'AP2112K-3.3', 'Package_TO_SOT_SMD:SOT-23-5',
           {1: 'VIN', 2: 'GND', 3: 'VIN', 4: None, 5: '+3V3'}, MPN='AP2112K-3.3TRG1')
    it.add('C1', 'Device:C', '1uF', 'Capacitor_SMD:C_0603_1608Metric', {1: 'VIN', 2: 'GND'})
    it.add('C2', 'Device:C', '1uF', 'Capacitor_SMD:C_0603_1608Metric', {1: '+3V3', 2: 'GND'})
    it.add('R1', 'Device:R', '1k', 'Resistor_SMD:R_0603_1608Metric', {1: '+3V3', 2: 'LED_A'})
    it.add('D1', 'Device:LED', 'green', 'LED_SMD:LED_0805_2012Metric', {1: 'GND', 2: 'LED_A'})

    pr = new_project('e4-mini')
    ops = it.ops(flags=('VIN', 'GND'))
    ok_dry, dry, _ = apply(pr, ops, dry_run=True)
    ok, r, secs = apply(pr, ops)
    out = {'ops': len(ops), 'dry_run_ok': ok_dry, 'apply_ok': ok, 'seconds': secs, 'result': brief(r),
           'kicad_erc': erc(pr.dir, pr.name), 'parity': parity(pr.dir, name=pr.name, expected=it.expected()),
           'kicad_nets': {k: v for k, v in netlist(pr.dir, pr.name).items()}}

    # a bad batch must leave the file untouched (atomicity): a valid place followed by a pin that does not exist
    before = pr.sch.read_bytes()
    ok_b, b, _ = apply(pr, [{'op': 'place', 'lib_id': 'Device:R', 'ref': 'R9', 'value': '10k'},
                            {'op': 'connect', 'pin': 'U9.1', 'net': 'X2'}])
    out['atomic'] = {'bad_batch_refused': not ok_b, 'error': brief(b), 'file_unchanged': pr.sch.read_bytes() == before}

    # moving a pin to another net in ONE batch (disconnect + connect) - recorded as it comes out
    ok_1, one, _ = apply(pr, [{'op': 'disconnect', 'pin': 'R1.2'}, {'op': 'connect', 'pin': 'R1.2', 'net': 'GND'}])
    out['move_pin_in_one_batch'] = {'apply_ok': ok_1, 'result': brief(one)}

    # mutation: take R1.2 off LED_A (two batches if one was refused); the declared netlist must no longer match
    if not ok_1:
        ok_d, d, _ = apply(pr, [{'op': 'disconnect', 'pin': 'R1.2'}])
        ok_c, c, _ = apply(pr, [{'op': 'connect', 'pin': 'R1.2', 'net': 'GND'}])
        out['move_pin_in_two_batches'] = {'disconnect_ok': ok_d, 'connect_ok': ok_c, 'connect_result': brief(c)}
    broken = parity(pr.dir, name=pr.name, expected=it.expected())
    out['mutation'] = {'differences': broken['differences'], 'diffs': broken['diffs'], 'caught': broken['differences'] > 0,
                       'kicad_erc_after': erc(pr.dir, pr.name)}
    return out


def part_b(sheet_name='/Channels 1-4/'):
    src = fresh_copy('apply-source')
    comps = {r: c for r, c in components(src).items() if c['sheet'] == sheet_name}
    nets = netlist(src, unconnected=True)
    it = Intent()
    pins = {r: {} for r in comps}
    for net, nodes in nets.items():
        for ref, pin in nodes:
            if ref in comps:
                pins[ref][pin] = None if net.startswith('unconnected-') else net.rsplit('/', 1)[-1]
    for ref, c in comps.items():
        fields = {k: v for k, v in c['fields'].items() if k in ('MPN', 'LCSC') and v}
        it.add(ref, c['lib_id'], c['value'], c['footprint'], pins[ref], **fields)

    pr = new_project('e4-channel')
    ops = it.ops(flags=sorted(n for n in it.nets if n in POWER))
    ok, r, secs = apply(pr, ops)
    out = {'source_sheet': sheet_name, 'parts': len(comps), 'connected_pins': sum(len(v) for v in it.nets.values()),
           'nets': len(it.nets), 'no_connects': len(it.nc), 'ops': len(ops), 'apply_ok': ok, 'seconds': secs,
           'result': brief(r)}
    if ok:
        out['kicad_erc'] = erc(pr.dir, pr.name)
        out['parity'] = parity(pr.dir, name=pr.name, expected=it.expected())
        text = pr.sch.read_text(encoding='utf-8')
        out['sheet'] = {'bytes': len(text), 'paper': text.split('(paper "', 1)[1].split('"', 1)[0] if '(paper "' in text else None}
        ok_t, rd, _ = tool('sch_read', project=str(pr.dir), query='readability')
        out['readability'] = {k: rd.get(k) for k in ('score', 'overlaps', 'wire_crossings', 'labels', 'wired_local_ratio', 'paper')}
    return out


def part_c():
    project = fresh_copy('apply-edit')
    pr = P.resolve(str(project))
    before = parity(project)
    ops = [{'op': 'place', 'lib_id': 'Connector:TestPoint', 'ref': 'TP99', 'value': 'SNS1',
            'footprint': 'TestPoint:TestPoint_Pad_D1.0mm'},
           {'op': 'connect', 'pin': 'TP99.1', 'net': 'SNS1'}]
    ok, r, secs = apply(pr, ops, sheet='sense.kicad_sch')
    after = parity(project)
    return {'apply_ok': ok, 'seconds': secs, 'result': brief(r), 'kicad_erc': erc(project),
            'parity_before': before['differences'], 'parity_after': after['differences'], 'diffs_after': after['diffs'],
            'exactly_the_declared_change': after['diffs'] == [{'net': 'SNS1', 'missing': [], 'extra': [('TP99', '1')]}]}


def part_d():
    """Hierarchy: can ops create a sub-sheet and hook it into the root sheet?"""
    pr = new_project('e4-hier')
    ops = [{'op': 'place', 'lib_id': 'Device:R', 'ref': 'R1', 'value': '10k', 'footprint': 'Resistor_SMD:R_0603_1608Metric'},
           {'op': 'connect', 'pin': 'R1.1', 'net': 'SIG', 'kind': 'global'}, {'op': 'connect', 'pin': 'R1.2', 'net': 'GND'}]
    ok, r, secs = apply(pr, ops, sheet='sub.kicad_sch')
    out = {'apply_to_new_subsheet_ok': ok, 'result': brief(r), 'sub_file_exists': (pr.dir / 'sub.kicad_sch').exists(),
           'root_has_sheet_symbol': '(sheet' in pr.sch.read_text(encoding='utf-8').replace('(sheet_instances', '')}
    if ok:
        out['kicad_nets_from_root'] = netlist(pr.dir, pr.name)
        out['components_from_root'] = sorted(components(pr.dir, pr.name))
    return out


if __name__ == '__main__':
    which = sys.argv[1:] or ['a', 'b', 'c', 'd']
    out = {}
    for w in which:
        out[w] = {'a': part_a, 'b': part_b, 'c': part_c, 'd': part_d}[w]()
        show(f'part {w}', out[w])
        save(f'e4_apply_ops_{w}', out[w])
