"""Experiment 2b: sch_tidy on the channel sheet that Copper wrote itself (e4_apply_ops.py part b).

Run after `e4_apply_ops.py b`. The ic-tester channel sheets are refused by sch_tidy's identity gate
at their multi-unit symbols; this checks whether the same circuit passes when the sheet came from
Copper's own ops (the intent -> ops -> tidy flow this repo plans to use).
"""

from common import SCRATCH, erc, netlist, save, show, tool

project = SCRATCH / 'work' / 'e4-channel'
name = 'e4-channel'
before = {'nets': netlist(project, name), 'erc': erc(project, name)}
_, rd, _ = tool('sch_read', project=str(project), query='readability')
ok, t, secs = tool('sch_tidy', project=str(project))
if ok and t.get('style_used') == 'kept':
    ok, t, secs = tool('sch_tidy', project=str(project), force=True)
after = {'nets': netlist(project, name), 'erc': erc(project, name)}
_, rd2, _ = tool('sch_read', project=str(project), query='readability')
refused = sorted({x for tr in t.get('tried', []) for x in tr.get('refused', [])})
out = {'tidy_ok': ok, 'seconds': secs,
       'copper_report': {k: t.get(k) for k in ('style_used', 'fallback', 'connectivity', 'paper', 'hard', 'blocks',
                                               'error', 'message') if k in t},
       'refused': refused[:8],
       'kicad_netlist_identical': before['nets'] == after['nets'], 'erc_before': before['erc'], 'erc_after': after['erc'],
       'readability': [rd.get('score'), rd2.get('score')], 'paper': [rd.get('paper'), rd2.get('paper')]}
show('sch_tidy on a Copper-written channel sheet', out)
save('e2b_tidy_copper_sheet', out)
save('e2b_tidy_copper_sheet_raw', t)
