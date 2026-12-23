"""The engine knows no board: nothing under src/ names one, outside comments and docstrings."""

import ast
import re

from conftest import ROOT

ENGINE = ROOT / 'src' / 'pcb_automation'


def board_names():
    folders = [p.parent.name for top in ('boards', 'examples') for p in (ROOT / top).glob('*/board.py')]
    return sorted({re.sub('[-_]', '[-_]?', name) for name in folders})


def names_in(source, names):
    """[(line, text)] of every identifier and string of the code, docstrings aside, that names a board."""
    tree, found = ast.parse(source), []
    docs = {id(n.body[0].value) for n in ast.walk(tree)
            if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef)) and n.body and isinstance(n.body[0], ast.Expr)}
    helps = {id(k.value) for n in ast.walk(tree) if isinstance(n, ast.Call) for k in n.keywords if k.arg == 'help'}
    for node in ast.walk(tree):
        if id(node) in docs | helps:
            continue
        text = node.value if isinstance(node, ast.Constant) else getattr(node, 'id', None) or getattr(node, 'attr', None) \
            or getattr(node, 'name', None) or getattr(node, 'arg', None)
        if isinstance(text, str) and any(re.search(name, text, re.I) for name in names):
            found.append((getattr(node, 'lineno', 0), text))
    return found


def test_the_engine_names_no_board():
    names = board_names()
    assert len(names) >= 2
    assert {str(f.relative_to(ENGINE)): hits for f in sorted(ENGINE.rglob('*.py'))
            if (hits := names_in(f.read_text(encoding='utf-8'), names))} == {}


def test_a_board_name_in_the_code_is_found():
    """Mutation: the setting the engine had until phase 5."""
    source = '"""About ic-tester."""\nENV = {("ic_tester", "repo"): "IC_TESTER_REPO"}  # ic-tester\ndef ic_tester_fix(): pass\n'
    assert [line for line, _ in names_in(source, board_names())] == [3, 2, 2]
