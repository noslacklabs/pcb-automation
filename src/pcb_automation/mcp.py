"""MCP server: the commands of `pcba` for an agent that has no shell. Speaks MCP over stdin and stdout, standard library only.

    pcba mcp --boards boards

Every tool is one `pcba` command run with `--json`, so the two cannot drift apart. What the server adds:

- a long build runs in the background: `build` answers after `wait` seconds at the latest, `build_status` takes it up again;
- files can be read and written only in the folder of a board under `--boards`, and only a board's own kinds of file. The engine,
  the fabs' numbers and generated KiCad files are out of reach of `write_file`;
- `render` answers with pictures.

A board script is Python and runs with the rights of this process, also when it is only checked. In the Docker image that is a
container that sees this checkout and the current folder.
"""

import base64
import json
import re
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from . import NO_WINDOW, __version__, start

PROTOCOLS = ('2025-11-25', '2025-06-18', '2025-03-26', '2024-11-05')
FILE = re.compile(r'[A-Za-z0-9_][A-Za-z0-9_.-]{0,59}\.(py|json|md)$')
MOST = 400_000                      # characters a written file may have
START_HERE = ('Design printed circuit boards that KiCad 10 checks. Read `guide` first, then `new_board`, `write_file`, `check`, `build`. '
              'A board is done when `build` says PASS, and not before. Tell the user what the report lists under '
              '`left_out_of_the_checks` and `to_verify_by_a_person`; never weaken a check to pass it.')


class ToolError(Exception):
    pass


def _tool(name, about, required=(), /, **properties):
    return {'name': name, 'description': about,
            'inputSchema': {'type': 'object', 'properties': properties, 'required': list(required), 'additionalProperties': False}}


def _text(about, **more):
    return {'type': 'string', 'description': about, **more}


BOARD = _text('the name of a board: its folder under the boards folder')
WAIT = {'type': 'number', 'description': 'answer after this many seconds at the latest (default 45, at most 600)'}
TOOLS = [
    _tool('guide', 'The way from a request to a finished board (design), every call a board script can use (reference), and what the '
          'engine can and cannot do (supported). Read design first.',
          topic=_text('design, reference or supported', enum=['design', 'reference', 'supported'])),
    _tool('doctor', 'What this machine has, what a build still needs, and how to get it.'),
    _tool('list_boards', 'The boards there are, with their files.'),
    _tool('new_board', 'Start a board from a template that passes every gate.', ['name'],
          name=_text('lower-case letters, digits and underscores, a letter first'),
          plain={'type': 'boolean', 'description': 'true: a board without an enclosure (default: with one)'},
          title=_text('what the board is, in a few words')),
    _tool('read_file', "A file of a board.", ['board', 'file'], board=BOARD, file=_text('board.py, enclosure.py, constraints.json ...')),
    _tool('write_file', "Write a file of a board (.py, .json or .md), whole.", ['board', 'file', 'text'], board=BOARD,
          file=_text('board.py, enclosure.py, constraints.json ...'), text=_text("the file's new content")),
    _tool('constraints', 'Write constraints.json from enclosure.py, after its numbers changed.', ['board'], board=BOARD),
    _tool('find', "Search KiCad's own symbols and footprints. All words have to match.", ['words'],
          words=_text('usb_c receptacle 16p'), limit={'type': 'integer', 'description': 'how many of each kind (default 12)'}),
    _tool('part', "A symbol's pin numbers and names, and with a footprint its pads, their places and the courtyard.", ['symbol'],
          symbol=_text('Library:Symbol'), footprint=_text('Library:Footprint')),
    _tool('parts', "Search the offline JLCPCB table for part numbers.", ['spec'], spec=_text('10k 0603, an MPN, or C25804')),
    _tool('check', 'What is wrong with a board script, in seconds, without building it.', ['board'], board=BOARD),
    _tool('build', 'Build a board through every gate, stopping at the first that fails. Takes a minute or more: when the answer says '
          '"running", call build_status.', ['board'], board=BOARD,
          stages={'type': 'array', 'items': {'type': 'string', 'enum': ['schematic', 'layout', 'route', 'fab', 'interference']},
                  'description': 'only these stages, from what the earlier ones left (default: all)'},
          engine=_text('copper, freerouting or freerouting+copper'), fab=_text('jlcpcb, pcbway or oshpark'), wait=WAIT),
    _tool('build_status', 'How a started build stands; its result when it is done.', ['board'], board=BOARD, wait=WAIT),
    _tool('stop_build', 'Stop a running build.', ['board'], board=BOARD),
    _tool('render', 'Pictures of a built board from both sides.', ['board'], board=BOARD),
]
RESOURCES = [{'uri': f'pcba://guide/{topic}', 'name': f'guide: {topic}', 'mimeType': 'text/markdown'} for topic in ('design', 'reference', 'supported')]
PROMPTS = [{'name': 'design_board', 'description': 'From a request in plain words to a board that passes every check.',
            'arguments': [{'name': 'request', 'description': 'what the board has to do', 'required': True}]}]


class Server:
    def __init__(self, boards='boards'):
        self.boards = Path(boards).resolve()
        self.builds = {}                    # board -> {'process', 'out', 'started'}

    # ------------------------------------------------------------------ what the tools stand on
    def pcba(self, *args, timeout=300):
        """One pcba command with --json. Its answer, whatever its exit code: a failed check is an answer too."""
        r = subprocess.run([sys.executable, '-m', 'pcb_automation', args[0], '--json', *args[1:]], capture_output=True, text=True, encoding='utf-8',
                           errors='replace', stdin=subprocess.DEVNULL, timeout=timeout, **NO_WINDOW)
        try:
            return json.loads(r.stdout)
        except ValueError:
            raise ToolError((r.stderr or r.stdout or f'exit code {r.returncode}').strip()[-2000:]) from None

    def folder(self, board):
        if not isinstance(board, str) or not start.NAME.match(board):
            raise ToolError(f'{board!r} is no name of a board (lower-case letters, digits and underscores)')
        folder = self.boards / board
        if not folder.is_dir():
            raise ToolError(f'there is no board {board!r}; list_boards shows what there is, new_board starts one')
        if folder.resolve() != folder:
            raise ToolError(f'{board} leads out of the boards folder')
        return folder

    def script(self, board):
        script = self.folder(board) / 'board.py'
        if not script.is_file():
            raise ToolError(f'{board} has no board.py')
        return str(script)

    def file(self, board, name):
        if not isinstance(name, str) or not FILE.match(name):
            raise ToolError(f'{name!r}: a plain file name ending in .py, .json or .md is needed')
        path = self.folder(board) / name
        if path.is_symlink():
            raise ToolError(f'{name} is a link')
        return path

    # ------------------------------------------------------------------ tools
    def guide(self, topic='design'):
        from .__main__ import GUIDES
        if topic not in GUIDES or not GUIDES[topic].is_file():
            raise ToolError(f'no guide {topic!r}; there are {", ".join(GUIDES)}')
        return GUIDES[topic].read_text(encoding='utf-8')

    def doctor(self):
        return self.pcba('doctor')

    def list_boards(self):
        found = sorted(self.boards.glob('*/board.py')) if self.boards.is_dir() else []
        return {'folder': str(self.boards), 'boards': {b.parent.name: sorted(f.name for f in b.parent.iterdir() if FILE.match(f.name)) for b in found}}

    def new_board(self, name, plain=False, title=None):
        return self.pcba('new', name, '--in', str(self.boards), *(['--plain'] if plain else []), *(['--title', title] if title else []))

    def read_file(self, board, file):
        path = self.file(board, file)
        if not path.is_file():
            raise ToolError(f'{board} has no {file}')
        return path.read_text(encoding='utf-8')

    def write_file(self, board, file, text):
        path = self.file(board, file)
        if not isinstance(text, str) or len(text) > MOST:
            raise ToolError(f'the text of a file is needed, {MOST} characters at most')
        path.write_text(text, encoding='utf-8', newline='\n')
        return {'ok': True, 'file': str(path), 'lines': text.count('\n')}

    def constraints(self, board):
        return self.pcba('constraints', self.script(board))

    def find(self, words, limit=12):
        return self.pcba('find', '--limit', str(int(limit)), '--', *str(words).split())

    def part(self, symbol, footprint=None):
        return self.pcba('part', *(['--footprint', footprint] if footprint else []), '--', symbol)

    def parts(self, spec):
        return self.pcba('parts', '--', spec)

    def check(self, board):
        return self.pcba('check', self.script(board))

    def build(self, board, stages=(), engine=None, fab=None, wait=45):
        script = self.script(board)
        if self._running(board):
            raise ToolError(f'{board} is being built already: build_status shows it, stop_build ends it')
        args = [a for s in stages or () for a in ('--stage', str(s))]
        args += (['--engine', engine] if engine else []) + (['--fab', fab] if fab else [])
        out = tempfile.TemporaryFile()
        group = dict(NO_WINDOW) if NO_WINDOW else {'start_new_session': True}
        process = subprocess.Popen([sys.executable, '-m', 'pcb_automation', 'build', script, *args, '--json'], stdout=out,
                                   stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, **group)
        self.builds[board] = {'process': process, 'out': out, 'started': time.time()}
        return self.build_status(board, wait)

    def _running(self, board):
        b = self.builds.get(board)
        return bool(b) and b['process'].poll() is None

    def build_status(self, board, wait=45):
        b = self.builds.get(board)
        if b is None:
            raise ToolError(f'no build of {board} was started here')
        try:
            b['process'].wait(min(max(float(wait), 0), 600))
        except subprocess.TimeoutExpired:
            return {'running': True, 'board': board, 'seconds': round(time.time() - b['started']),
                    'next': 'call build_status again; a small board takes one to three minutes'}
        b['out'].seek(0)
        text = b['out'].read().decode('utf-8', 'replace')
        try:
            return json.loads(text)
        except ValueError:
            raise ToolError(f"the build ended with exit code {b['process'].returncode} and no report") from None

    def stop_build(self, board):
        if not self._running(board):
            raise ToolError(f'no build of {board} is running')
        from . import worker
        worker.kill_tree(self.builds[board]['process'].pid)
        self.builds[board]['process'].wait()
        return {'ok': True, 'stopped': board}

    def render(self, board):
        from . import pipeline
        b = pipeline.Board(self.script(board))
        if not b.pcb.is_file():
            raise ToolError(f'{board} has no board file yet: build it first')
        with tempfile.TemporaryDirectory() as tmp:
            files = self.pcba('render', str(b.pcb), '--out', tmp).get('files')
            if not files:
                raise ToolError('KiCad made no picture')
            return [{'type': 'image', 'mimeType': 'image/png', 'data': base64.b64encode(Path(f).read_bytes()).decode()} for f in files]

    # ------------------------------------------------------------------ MCP
    def call(self, name, arguments):
        tool = next((t for t in TOOLS if t['name'] == name), None)
        if tool is None:
            raise LookupError(f'unknown tool {name}')
        schema = tool['inputSchema']
        try:
            unknown = sorted(set(arguments) - set(schema['properties']))
            missing = [k for k in schema['required'] if k not in arguments]
            if unknown or missing:
                raise ToolError('; '.join(filter(None, [unknown and f"unknown: {', '.join(unknown)}", missing and f"missing: {', '.join(missing)}"])))
            answer = getattr(self, name)(**arguments)
        except Exception as error:              # the agent gets the reason and can act on it
            return {'content': [{'type': 'text', 'text': str(error) or type(error).__name__}], 'isError': True}
        if isinstance(answer, list):
            return {'content': answer}
        return {'content': [{'type': 'text', 'text': answer if isinstance(answer, str) else json.dumps(answer, indent=1)}]}

    def handle(self, method, params):
        if method == 'initialize':
            asked = params.get('protocolVersion')
            return {'protocolVersion': asked if asked in PROTOCOLS else PROTOCOLS[0], 'instructions': START_HERE,
                    'capabilities': {'tools': {}, 'resources': {}, 'prompts': {}},
                    'serverInfo': {'name': 'pcb-automation', 'version': __version__}}
        if method == 'ping':
            return {}
        if method == 'tools/list':
            return {'tools': TOOLS}
        if method == 'tools/call':
            return self.call(params.get('name'), params.get('arguments') or {})
        if method == 'resources/list':
            return {'resources': RESOURCES}
        if method == 'resources/templates/list':
            return {'resourceTemplates': []}
        if method == 'resources/read':
            uri = str(params.get('uri'))
            if uri not in [r['uri'] for r in RESOURCES]:
                raise LookupError(f'no resource {uri}')
            return {'contents': [{'uri': uri, 'mimeType': 'text/markdown', 'text': self.guide(uri.rsplit('/', 1)[-1])}]}
        if method == 'prompts/list':
            return {'prompts': PROMPTS}
        if method == 'prompts/get':
            if params.get('name') != 'design_board':
                raise LookupError(f"no prompt {params.get('name')}")
            request = (params.get('arguments') or {}).get('request', '')
            return {'messages': [{'role': 'user', 'content': {'type': 'text', 'text': f'{START_HERE}\n\nThe board: {request}'}}]}
        raise NotImplementedError(method)

    def close(self):
        for board in list(self.builds):
            if self._running(board):
                self.stop_build(board)


def serve(boards='boards', source=None, sink=None):
    """Answer JSON-RPC lines from `source` on `sink` until it ends. Each request has a thread: a build that is being waited for
    does not hold up the rest."""
    source, sink = source or sys.stdin.buffer, sink or sys.stdout.buffer
    server, lock, threads = Server(boards), threading.Lock(), []

    def send(message):
        with lock:
            sink.write(json.dumps({'jsonrpc': '2.0', **message}).encode('utf-8') + b'\n')
            sink.flush()

    def answer(request):
        id_ = request['id']
        try:
            send({'id': id_, 'result': server.handle(request['method'], request.get('params') or {})})
        except NotImplementedError as error:
            send({'id': id_, 'error': {'code': -32601, 'message': f'unknown method {error}'}})
        except LookupError as error:
            send({'id': id_, 'error': {'code': -32602, 'message': str(error)}})
        except Exception as error:
            send({'id': id_, 'error': {'code': -32603, 'message': f'{type(error).__name__}: {error}'}})

    try:
        for line in source:
            if not line.strip():
                continue
            try:
                request = json.loads(line)
            except ValueError:
                send({'id': None, 'error': {'code': -32700, 'message': 'not JSON'}})
                continue
            if not isinstance(request, dict) or not isinstance(request.get('method'), str):
                if not (isinstance(request, dict) and ('result' in request or 'error' in request)):
                    send({'id': None, 'error': {'code': -32600, 'message': 'not a request'}})
                continue
            if 'id' not in request:             # a notification needs no answer
                continue
            thread = threading.Thread(target=answer, args=(request,), daemon=True)
            thread.start()
            threads = [t for t in threads if t.is_alive()] + [thread]
        for t in threads:
            t.join(5)
    finally:
        server.close()
    return 0
