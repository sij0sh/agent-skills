<picture><img src="docs/assets/readme/hero.svg" alt="agent-skills: minimal skills for coding agents" width="100%"></picture>

Six small skills for Claude Code, Pi, and Antigravity. A startup hook keeps installed copies current, and helper scripts turn complex CLI work into one cheap, repeatable command.

## My skills conventions

- **Zero idle context.** `foundation`, `inspector`, `readme`, `semantic-instructions`, and `vibe-git` set `disable-model-invocation: true`, so they load only when you type their slash command. `remember` stays model-invocable because an agent should pull history on its own.
- **Agent picks the workflow, scripts fix the output.** Each `SKILL.md` states the goal and completion check, not a step list. Deterministic Python scripts handle profiling, history queries, SVG linting, and verification, so complex results reproduce for the cost of one command.

| Skill | Invocation | Why |
|---|---|---|
| `foundation` | `/foundation` only | Keep your codebase conventions in check and scale cleanly |
| `remember` | Agent or user | Stateless maintaince-free memory system |
| `inspector` | `/inspector` only | Scanable repo information for vibe coders |
| `readme` | `/readme` only | Stanardize and polish your READMEs |
| `semantic-instructions` | `/semantic-instructions` only | Starting point to fix agent instructions |
| `vibe-git` | `/vibe-git` only | Savepoints, undo, and safe atomic commits |

## Quick start

**Requires:** Python 3.11+ (skill scripts, stdlib only), Node 22.18+ (sync hook). Pi optional.

### Install

With Pi:

```bash
pi install git:github.com/sij0sh/agent-skills
```

Claude Code only, from a clone:

```bash
gh repo clone sij0sh/agent-skills
node agent-skills/hooks/sync.mjs --install
```

### First run

Restart your agent (Pi: `/reload`), then type `/foundation`, `/inspector`, `/readme`, `/semantic-instructions`, or `/vibe-git`, or ask about past decisions and let `remember` run.

### Update

- **Self-updating installs.** A hook shim mirrors every skill into `~/.agents/skills` and `~/.claude/skills` on each Pi start and each Claude Code session. Updating the package is the whole upgrade.

```bash
pi update --extensions
```

Clone installs: `git pull`. The next session start recopies changed skills and prunes deleted ones.

<details><summary>Uninstall</summary>

Remove copies and the Claude hook first (the hook points into the package):

```bash
node ~/.pi/agent/git/github.com/sij0sh/agent-skills/hooks/sync.mjs --uninstall
pi remove git:github.com/sij0sh/agent-skills
rm -rf ~/.cache/remember
```

</details>

## Reference

### Skills

- **`foundation`**: Profiles a repo read-only, then generates one standalone `scripts/guardrails.py` (LoC budgets, CI parity, secrets hygiene, CI feedback). Synthetic negative tests must pass before commit.
- **`remember`**: Queries current source, Git history, and past Claude Code, Pi, and Codex sessions to explain why code looks the way it does. Writes nothing to the repo; cache lives in `~/.cache/remember`.
- **`inspector`**: Builds a simple terms HTML report for non-technical readers: capability map, blast radius, and per-commit receipts whose warning flags come from scripts, not the agent. Uses `remember` for session evidence when installed.
- **`readme`**: Agent writes Markdown directly; `readmeflow.py hero` draws the banner and `readmeflow.py verify` checks links, ASCII, SVG safety, images, and word budget.
- **`semantic-instructions`**: Two-paragraph `SKILL.md` that cuts agent instructions to sentences with real behavioral effect. No scripts.
- **`vibe-git`**: Safe Git for agents: invisible savepoints, rewind, pre-commit risk flags, and atomic multi-commit plans that roll back on any hook failure. On failure HEAD and the index are restored exactly; files are left alone.

### How the sync hook works

| Behavior | Detail |
|---|---|
| Trigger | Pi extension `hooks/pi-sync.ts` on startup; Claude Code `SessionStart` hook in `~/.claude/settings.json` |
| Skip | No-op when `package.json` version, git HEAD, and every skill `VERSION` are unchanged |
| Scope | Replaces or prunes only skills listed in `.agent-skills-manifest.json`; other skills untouched |
| Method | Copies, not symlinks: no admin rights or Developer Mode on Windows |

<sub>Derived from each `SKILL.md` and `VERSION`, `inspector/scripts/`, `vibe-git/scripts/`, `package.json`, `hooks/sync.mjs`, `hooks/pi-sync.ts`, and `readme/scripts/`.</sub>
