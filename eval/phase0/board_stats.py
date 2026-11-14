"""Copper statistics of a board, read with pcbnew (KiCad's Python).

    python eval/phase0/board_stats.py <board.kicad_pcb>

Also used by e3_route.py: `stats()` for the numbers and `locked_fingerprint()` to prove that the
hand-laid (locked) copper is still there, unchanged, after a router ran.
"""

import json
import sys
from collections import Counter


def _load(path):
    import pcbnew
    return pcbnew, pcbnew.LoadBoard(str(path))


def _items(pcbnew, board):
    for t in board.GetTracks():
        yield t, t.GetClass() == 'PCB_VIA'


def stats(path, detail=False):
    pcbnew, board = _load(path)
    mm = pcbnew.ToMM
    length, count, locked_len = Counter(), Counter(), Counter()
    vias, locked_vias, locked_tracks = Counter(), Counter(), Counter()
    for t, is_via in _items(pcbnew, board):
        net = t.GetNetname()
        if is_via:
            vias[net] += 1
            if t.IsLocked():
                locked_vias[net] += 1
            continue
        layer = board.GetLayerName(t.GetLayer())
        length[layer] += mm(t.GetLength())
        count[layer] += 1
        if t.IsLocked():
            locked_tracks[net] += 1
            locked_len[net] += mm(t.GetLength())
    zones = [{'net': z.GetNetname(), 'layers': [board.GetLayerName(l) for l in z.GetLayerSet().Seq()],
              'rule_area': bool(z.GetIsRuleArea()), 'locked': bool(z.IsLocked()),
              'area_mm2': round(z.GetFilledArea() / 1e12, 1) if not z.GetIsRuleArea() else None}
             for z in board.Zones()]
    pads = sum(1 for f in board.GetFootprints() for _ in f.Pads())
    out = {
        'footprints': len(board.GetFootprints()), 'pads': pads, 'nets': board.GetNetCount() - 1,
        'copper_layers': board.GetCopperLayerCount(),
        'track_segments': sum(count.values()), 'track_m': round(sum(length.values()) / 1000, 2),
        'track_m_by_layer': {k: round(v / 1000, 2) for k, v in sorted(length.items())},
        'vias': sum(vias.values()), 'vias_gnd': vias.get('GND', 0),
        'locked_track_segments': sum(locked_tracks.values()), 'locked_vias': sum(locked_vias.values()),
        'locked_tracks_by_net': {k: [v, round(locked_len[k], 2)] for k, v in sorted(locked_tracks.items())},
        'locked_vias_by_net': dict(sorted(locked_vias.items())),
        'zones': len(zones),
    }
    if detail:
        out['zone_list'] = zones
    return out


def locked_fingerprint(path):
    """Every locked track and via as a tuple; equal sets before and after = the locked copper survived."""
    pcbnew, board = _load(path)
    items = set()
    for t, is_via in _items(pcbnew, board):
        if not t.IsLocked():
            continue
        if is_via:
            items.add(('via', t.GetNetname(), t.GetPosition().x, t.GetPosition().y, t.GetWidth(board.GetLayerID('F.Cu')),
                       t.GetDrillValue()))
        else:
            a, b = t.GetStart(), t.GetEnd()
            items.add(('track', t.GetNetname(), board.GetLayerName(t.GetLayer()), a.x, a.y, b.x, b.y, t.GetWidth()))
    return items


if __name__ == '__main__':
    print(json.dumps(stats(sys.argv[1], detail=True), indent=1))
