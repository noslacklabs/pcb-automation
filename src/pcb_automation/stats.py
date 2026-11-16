"""Copper statistics of a board, and the fingerprint of its locked copper. Runs in KiCad's Python.

`snapshot(pcb)` is what the route stage and the bench compare before and after a router ran:
track length and vias, the tracks on plane layers (KiCad's DRC does not object to a signal track on
a ground plane, so it has to be counted), and every locked track and via. Equal locked sets before
and after mean the hand-laid copper survived unchanged.
"""

from collections import Counter

import pcbnew

from .board import is_via, plane_layers


def stats(b):
    mm = pcbnew.ToMM
    length, count, vias = Counter(), Counter(), Counter()
    locked_tracks, locked_vias = 0, 0
    for t in b.GetTracks():
        if is_via(t):
            vias[str(t.GetNetname())] += 1
            locked_vias += bool(t.IsLocked())
            continue
        layer = str(b.GetLayerName(t.GetLayer()))
        length[layer] += mm(t.GetLength())
        count[layer] += 1
        locked_tracks += bool(t.IsLocked())
    return {'footprints': len(b.GetFootprints()), 'pads': sum(1 for f in b.GetFootprints() for _ in f.Pads()),
            'nets': b.GetNetCount() - 1, 'copper_layers': b.GetCopperLayerCount(),
            'track_segments': sum(count.values()), 'track_mm': round(sum(length.values()), 1),
            'track_mm_by_layer': {k: round(v, 1) for k, v in sorted(length.items())},
            'vias': sum(vias.values()), 'vias_by_net': dict(vias.most_common(5)),
            'locked_track_segments': locked_tracks, 'locked_vias': locked_vias, 'zones': len(b.Zones())}


def locked(b):
    """Every locked track and via as a list; equal sets before and after = the locked copper survived."""
    items = []
    for t in b.GetTracks():
        if not t.IsLocked():
            continue
        if is_via(t):
            p = t.GetPosition()
            items.append(['via', str(t.GetNetname()), p.x, p.y, t.GetWidth(pcbnew.F_Cu), t.GetDrillValue()])
        else:
            a, c = t.GetStart(), t.GetEnd()
            items.append(['track', str(t.GetNetname()), str(b.GetLayerName(t.GetLayer())), a.x, a.y, c.x, c.y, t.GetWidth()])
    return sorted(items, key=str)


def plane_tracks(b):
    """Track segments on layers reserved for a plane, by net. A plane that is meant to stay solid has none."""
    planes = set(plane_layers(b))
    nets = {}
    for t in b.GetTracks():
        if not is_via(t) and t.GetLayer() in planes:
            n = nets.setdefault(str(t.GetNetname()), [0, 0.0])
            n[0] += 1
            n[1] = round(n[1] + pcbnew.ToMM(t.GetLength()), 1)
    return {'layers': [str(b.GetLayerName(layer)) for layer in sorted(planes)], 'segments': sum(v[0] for v in nets.values()),
            'length_mm': round(sum(v[1] for v in nets.values()), 1), 'nets': len(nets), 'by_net': nets}


def snapshot(pcb):
    """{'stats', 'locked', 'plane_tracks'} of a board file. Call through worker.call from outside KiCad's Python."""
    b = pcbnew.LoadBoard(str(pcb))
    return {'stats': stats(b), 'locked': locked(b), 'plane_tracks': plane_tracks(b)}
