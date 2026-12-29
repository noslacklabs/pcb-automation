"""The MCP server, spoken to over its own lines of JSON. Its tools are `pcba` commands, so only what it adds is tested here."""

import io
import json

import pytest

from pcb_automation import mcp


def talk(tmp_path, *requests):
    """The server's answers by id."""
    lines = b''.join((r if isinstance(r, bytes) else json.dumps({'jsonrpc': '2.0', **r}).encode()) + b'\n' for r in requests)
    out = io.BytesIO()
    assert mcp.serve(tmp_path / 'boards', io.BytesIO(lines), out) == 0
    return {m.get('id'): m for m in map(json.loads, out.getvalue().splitlines())}


def tool(tmp_path, tool_name, /, **arguments):
    result = talk(tmp_path, {'id': 1, 'method': 'tools/call', 'params': {'name': tool_name, 'arguments': arguments}})[1]['result']
    return result['content'][0]['text'], result.get('isError', False)


def test_it_introduces_itself_and_lists_what_it_can_do(tmp_path):
    got = talk(tmp_path, {'id': 1, 'method': 'initialize', 'params': {'protocolVersion': '2025-03-26'}}, {'method': 'notifications/initialized'},
               {'id': 2, 'method': 'initialize', 'params': {'protocolVersion': '1999-01-01'}}, {'id': 3, 'method': 'tools/list'},
               {'id': 4, 'method': 'ping'}, {'id': 5, 'method': 'prompts/get', 'params': {'name': 'design_board', 'arguments': {'request': 'a lamp'}}},
               {'id': 6, 'method': 'resources/read', 'params': {'uri': 'pcba://guide/design'}}, {'id': 7, 'method': 'nonsense'},
               {'id': 8, 'method': 'tools/call', 'params': {'name': 'nonsense'}}, b'{broken')
    assert got[1]['result']['protocolVersion'] == '2025-03-26' and got[2]['result']['protocolVersion'] == mcp.PROTOCOLS[0]
    assert got[4]['result'] == {} and 'a lamp' in got[5]['result']['messages'][0]['content']['text']
    assert '# Designing a board' in got[6]['result']['contents'][0]['text']
    assert got[7]['error']['code'] == -32601 and got[8]['error']['code'] == -32602 and got[None]['error']['code'] == -32700
    for t in got[3]['result']['tools']:
        assert callable(getattr(mcp.Server, t['name'])) and set(t['inputSchema']['required']) <= set(t['inputSchema']['properties'])


def test_a_board_is_started_read_changed_and_checked(tmp_path):
    assert json.loads(tool(tmp_path, 'new_board', name='lamp')[0])['ok']
    assert json.loads(tool(tmp_path, 'list_boards')[0])['boards'] == {'lamp': ['board.py', 'constraints.json', 'enclosure.py']}
    text, _ = tool(tmp_path, 'read_file', board='lamp', file='board.py')
    assert json.loads(tool(tmp_path, 'check', board='lamp')[0])['ok']
    # Mutation: a net misspelt once
    assert not tool(tmp_path, 'write_file', board='lamp', file='board.py', text=text.replace("2: 'LED_A'}, LCSC='C21190'", "2: 'LED_B'}, LCSC='C21190'"))[1]
    report = json.loads(tool(tmp_path, 'check', board='lamp')[0])
    assert not report['ok'] and 'nets with a single pin' in report['problems'][0]


@pytest.mark.parametrize('board, file', [('lamp', '../board.py'), ('lamp', '/etc/passwd'), ('..', 'x.py'), ('../src', 'x.py'), ('lamp', 'x.sh'),
                                         ('lamp', '.hidden.py'), ('lamp', 'a.kicad_pcb'), ('nowhere', 'board.py'), ('lamp', ''), (7, 'x.py')])
def test_it_writes_only_into_a_boards_own_folder(tmp_path, board, file):
    tool(tmp_path, 'new_board', name='lamp')
    before = {f: f.read_bytes() for f in tmp_path.rglob('*') if f.is_file()}
    for name, more in (('write_file', {'text': 'x'}), ('read_file', {})):
        text, failed = tool(tmp_path, name, board=board, file=file, **more)
        assert failed and text
    assert {f: f.read_bytes() for f in tmp_path.rglob('*') if f.is_file()} == before


def test_a_link_out_of_the_boards_folder_is_not_followed(tmp_path):
    tool(tmp_path, 'new_board', name='lamp')
    outside = tmp_path / 'outside.py'
    outside.write_text('mine', encoding='utf-8')
    try:
        (tmp_path / 'boards' / 'lamp' / 'link.py').symlink_to(outside)
        (tmp_path / 'boards' / 'away').symlink_to(tmp_path)
    except OSError:
        pytest.skip('no links on this system')
    assert tool(tmp_path, 'write_file', board='lamp', file='link.py', text='x')[1]
    assert tool(tmp_path, 'write_file', board='away', file='outside.py', text='x')[1]
    assert outside.read_text(encoding='utf-8') == 'mine'


def test_wrong_arguments_and_builds_nobody_started_are_told(tmp_path):
    assert tool(tmp_path, 'check') == ('missing: board', True)
    assert tool(tmp_path, 'doctor', loud=True) == ('unknown: loud', True)
    assert 'no build of lamp' in tool(tmp_path, 'build_status', board='lamp')[0]
