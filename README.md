# AI coding setup

My portable setup for Claude Code, Codex and OpenCode: global instructions, skills, subagents, hooks and status lines.

## What belongs here

`ai-setup` owns the shared instructions, skills, agents, hooks, status panels,
portable install steps, and their tests. Make shared changes here and tag a
release when they are ready for use.

`ai-setup-personal` is a separate, private consumer. It selects a tagged release
and adds personal rules, local service connections, telemetry settings, and
machine-specific install steps. This public repo does not need that repo.
If a change applies only to one person's setup, keep it in their private repo.

## Contents

| Path | What it is |
|---|---|
| `CLAUDE.md` | Global instructions: workflow, code quality, git and communication rules |
| `skills/` | Skills: engineering judgement, design docs, code review, data-platform references (Spark, Snowflake, Databricks, Iceberg, OpenSearch, Pulsar, GraphQL), Rust style, verification |
| `agents/` | Claude Code subagents (Python, Rust, ops runner) |
| `codex-agents/` | Codex agent definitions |
| `output-styles/` | Brief output style: what needs you first, then the outcome |
| `hooks/` | Claude Code hooks: block shell poll loops; hold answers to the Brief style unless depth is asked for |
| `bin/wait-for` | Bounded wait for a log line or condition, used by the agents and hooks |
| `statusline/` | Claude Code status line and subagent status line |
| `opencode/` | OpenCode TUI plugins (status line, subagent panel), slash commands (`/skill-doctor`, `/plugin-eval`) and a `cli.json` template |
| `settings.json.in` | Claude Code settings template |

## Install (Claude Code)

Back up `~/.claude` first, then:

```sh
mkdir -p ~/.claude/{skills,agents,hooks,bin,output-styles}
cp CLAUDE.md ~/.claude/CLAUDE.md
cp -R skills/* ~/.claude/skills/
cp agents/*.md ~/.claude/agents/
cp hooks/*.py ~/.claude/hooks/
cp output-styles/*.md ~/.claude/output-styles/
cp bin/wait-for ~/.claude/bin/ && chmod +x ~/.claude/bin/wait-for
cp statusline/*.py ~/.claude/ && chmod +x ~/.claude/*statusline.py
sed "s|@HOME@|$HOME|g" settings.json.in > ~/.claude/settings.json
```

If you already have a `settings.json`, merge the `hooks` and `statusLine` blocks instead of overwriting it.

## Install (OpenCode)

```sh
cp -R opencode/statusline opencode/subagents opencode/commands ~/.config/opencode/
sed "s|@HOME@|$HOME|g" opencode/cli.json.in > ~/.config/opencode/cli.json
```

The status panel also uses the Claude status line installed above.

## Install (Codex)

Run `sh bin/install-codex` from this checkout. It links the shared instructions,
agent definitions, and skills. Keep the checkout in place. The installer stops
if an existing file would be replaced. It leaves Codex settings and sign-in alone.

## Tests

```sh
python3 hooks/test_no_poll_loop.py
python3 hooks/test_one_line_default.py
(cd opencode/statusline && node --test)
(cd opencode/subagents && node --test)
```

## Customise

The skills `career-growth`, `engineering-leadership`, `engineering-principles` and `staff-engineer` are written for "the user"; edit them to fit your role and company.
