"""Print Copper's tool catalogue (name, parameters) as this pinned version registers it.

    python eval/phase0/tool_catalog.py            names and parameter lists
    python eval/phase0/tool_catalog.py sch_tidy   one tool's full description and help text
"""

import sys

from common import copper_env

copper_env()
import copper_kicad  # noqa: E402
import copper_kicad.tools  # noqa: E402,F401
from copper_kicad.mcp import registry  # noqa: E402

if len(sys.argv) > 1:
    for name in sys.argv[1:]:
        t = registry.TOOLS[name]
        d = t.describe()
        print(f'=== {name}\n{d.get("description", "")}\n')
        for k, v in d.get('inputSchema', {}).get('properties', {}).items():
            print(f'  {k}: {v.get("type", "")} {v.get("description", "")}')
        if t.has_help():
            print('\n--- help\n' + registry.help_text(name))
else:
    print(f'copper {copper_kicad.__version__}: {len(registry.TOOLS)} tools')
    for name in sorted(registry.TOOLS):
        props = registry.TOOLS[name].describe().get('inputSchema', {}).get('properties', {})
        print(f'{name}({", ".join(props)})')
