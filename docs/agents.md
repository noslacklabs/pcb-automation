# With an AI agent

Every agent gets the same guide, the same commands and the same gates. There are two ways in.

## An agent with a shell

Claude Code, Codex, Cursor, Gemini CLI, Copilot, OpenCode and others: open this folder and ask for a board. They read
[AGENTS.md](../AGENTS.md) (Claude Code through `CLAUDE.md`, and it also has the skill `pcb-design`), which sends them to `./pcba guide`.
Gemini CLI reads `GEMINI.md` unless its setting `context.fileName` names `AGENTS.md`.

Let the agent run `./pcba`. With Docker the board scripts it writes run in a container that sees this checkout and the current folder;
with `./pcba setup` they run on your machine, with your rights, like any other script an agent writes.

## An agent without a shell: the MCP server

`./pcba mcp` speaks MCP over standard input and output. Set it up once by hand first (`./pcba doctor`): a client gives up waiting
while the Docker image is being built. Use the full path of your checkout; `boards` is the only folder the server writes in.

Claude Desktop (`claude_desktop_config.json`), Cursor (`.cursor/mcp.json`), Gemini CLI (`settings.json`) and most others:

```json
{"mcpServers": {"pcb": {"command": "/path/to/pcb-automation/pcba", "args": ["mcp", "--boards", "/path/to/pcb-automation/boards"]}}}
```

VS Code (`.vscode/mcp.json`):

```json
{"servers": {"pcb": {"type": "stdio", "command": "/path/to/pcb-automation/pcba", "args": ["mcp", "--boards", "/path/to/pcb-automation/boards"]}}}
```

Codex (`~/.codex/config.toml`):

```toml
[mcp_servers.pcb]
command = "/path/to/pcb-automation/pcba"
args = ["mcp", "--boards", "/path/to/pcb-automation/boards"]
```

On Windows the command is `C:\\path\\to\\pcb-automation\\pcba.cmd`.

| Tool | What it does |
|---|---|
| `guide` | the guide: `design`, `reference` or `supported` |
| `doctor` | what is missing on this machine |
| `new_board`, `list_boards`, `read_file`, `write_file`, `constraints` | the files of a board, and only those |
| `find`, `part`, `parts` | symbols and footprints, pins and pads, part numbers |
| `check` | what is wrong with a script, in a second |
| `build`, `build_status`, `stop_build` | a build runs in the background and is asked for |
| `render` | pictures of both sides |

There is also the prompt `design_board`. The settings above follow what each client documents; the server itself was tried with the
reference client of the MCP Python SDK, not inside each of these programs.

## The answers

Every command answers in JSON with `--json`: one object on standard output, everything else on standard error. The exit code is 0 when
it passed, 1 when a check failed, 2 when it could not run (`{"ok": false, "error": "..."}`). A build's answer:

| Key | What it holds |
|---|---|
| `ok`, `verdict` | `PASS`, `FAIL`, or `PASS so far` when stages are still to run |
| `stopped_at`, `stages` | each stage with its `gate`, one line of numbers and, when it failed, its `problems` |
| `left_out_of_the_checks` | what the script excludes or vouches for itself: parts nobody fits, allowed overlaps, its own ratings |
| `to_verify_by_a_person` | what no check could verify, by name |
| `before_ordering` | what whoever orders the board has to know |
| `files`, `report`, `project` | where everything is |

## What an agent cannot do quietly

- Loosen a rule. After the layout and after the routing, the rules KiCad judged by (severities, exclusions, sizes, the fab's custom
  rules) are compared with the ones the engine wrote. A weaker one fails the gate, whether a script or an editor changed it.
- Change the board after it was judged. The fab stage takes only the board file the route stage passed.
- Leave something out without a word. Whatever a script takes out of a check by design is listed in the report and in the answer.

It can still design the wrong circuit, or change the engine itself in a checkout it may write to: `git diff` shows that. Read the
report before you order.
