"""Picture of a routed scratch board (copper layers) through Copper's render tool.

    python eval/phase0/render_board.py <work folder name> [width]

Writes the PNG path it produced; the picture stays in the scratch folder.
"""

import shutil
import sys

from common import RESULTS, SCRATCH, tool

name = sys.argv[1]
width = int(sys.argv[2]) if len(sys.argv) > 2 else 2400
project = SCRATCH / 'work' / name
ok, r, secs = tool('render', project=str(project), target='pcb', layers=['F.Cu', 'In2.Sig', 'B.Cu', 'Edge.Cuts'], width=width)
print(ok, secs, {k: r[k] for k in r if k != 'images'})
pngs = sorted((project / 'copper-out').rglob('*.png'), key=lambda p: p.stat().st_mtime)
if pngs:
    out = RESULTS / f'board_{name}.png'
    shutil.copy(pngs[-1], out)
    print(out)
