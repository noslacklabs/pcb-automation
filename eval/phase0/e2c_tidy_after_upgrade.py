"""Experiment 2c: does sch_tidy accept the ic-tester channel sheet once KiCad 10 has re-saved it?

ic-tester's generator writes sheets with the KiCad 9 format stamp (version 20250114). sch_tidy's
identity gate refuses every sheet that holds a multi-unit symbol ("G0 ... data other than its
position would change"). Here `kicad-cli sch upgrade --force` re-saves the whole copy in KiCad 10
format first; parity is checked after the upgrade and again after the tidy.
"""

from common import NAME, erc, fresh_copy, kicad_cli, netlist, parity, save, show, tool

SHEETS = ['channels_01_04.kicad_sch', 'control.kicad_sch', 'sense.kicad_sch']

out = {}
for sheet in SHEETS:
    project = fresh_copy('tidy-upgraded')
    stamp = lambda: (project / sheet).read_text(encoding='utf-8').split('(version ', 1)[1].split(')', 1)[0]  # noqa: E731
    before_stamp = stamp()
    kicad_cli('sch', 'upgrade', '--force', project / f'{NAME}.kicad_sch')
    upgraded = {'stamp': [before_stamp, stamp()], 'parity_differences': parity(project)['differences'], 'erc': erc(project)}
    nets = netlist(project)
    ok, t, secs = tool('sch_tidy', project=str(project), sheet=sheet, force=True)
    refused = sorted({x for tr in t.get('tried', []) for x in tr.get('refused', [])})
    out[sheet] = {'after_upgrade': upgraded, 'tidy_ok': ok, 'seconds': secs, 'style_used': t.get('style_used'),
                  'refused': refused[:4], 'hard': t.get('hard'), 'blocks': t.get('blocks'),
                  'kicad_netlist_identical': nets == netlist(project),
                  'parity_differences_after_tidy': parity(project)['differences'], 'erc_after_tidy': erc(project),
                  'readability': t.get('readability')}
show('sch_tidy after a KiCad 10 re-save', out)
save('e2c_tidy_after_upgrade', out)
