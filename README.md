<picture><img src="docs/assets/readme/hero.svg" alt="agent-skills: minimal skills for coding agents" width="100%"></picture>

Six small skills for Claude Code, Pi, and Antigravity. A startup hook keeps installed copies current, and helper scripts turn complex CLI work into one cheap, repeatable command.

## Why agent-skills

- **Clean context with manual invoke.** `foundation`, `inspector`, `readme`, `semantic-instructions`, and `vibe-git` set `disable-model-invocation: true`. They consume zero idle context and load only when you type their slash command. `remember` stays model-invocable so agents can pull history on their own.
- **No tool churn.** Skills run stdlib Python scripts through the shell instead of registering MCP tools, keeping prompt caches warm.
- **Agent owns intent, scripts own mechanics.** Each `SKILL.md` states the goal and completion check. Deterministic scripts handle profiling, history queries, SVG linting, and Git state, so results reproduce in one command.

| Skill | Invocation | Why |
|---|---|---|
| [`foundation`](foundation/README.md) | `/foundation` only | Keep your codebase conventions in check and scale cleanly |
| [`remember`](remember/README.md) | Agent or user | Stateless maintenance-free memory system |
| [`inspector`](inspector/README.md) | `/inspector` only | Scannable repo information for vibe coders |
| [`readme`](readme/README.md) | `/readme` only | Standardize and polish your READMEs |
| [`semantic-instructions`](semantic-instructions/README.md) | `/semantic-instructions` only | Starting point to fix agent instructions |
| [`vibe-git`](vibe-git/README.md) | `/vibe-git` only | Safe agentic Git: savepoints, undo, risk flags, and atomic commits |

## Quick start

**Requires:** Python 3.11+ (skill scripts, stdlib only), Git 2.25+ (`vibe-git`), Node 22.18+ (sync hook). Pi optional.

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
- **`vibe-git`**: Stateless CLI (`gitflow.py`) for agentic Git: baseline tracking, budgeted scan/diff, risk flags, atomic multi-commit execution with hook-safe rollback, invisible savepoints, and undoable rewind. See [vibe-git/README.md](vibe-git/README.md) and [vibe-git/references/contracts.md](vibe-git/references/contracts.md).

### Agentic Git problems vibe-git solves

| Problem | How `vibe-git` solves it |
|---|---|
| Idle context bloat and cache churn | `disable-model-invocation: true`, plain CLI via shell (no registered tools), references read on demand |
| Diff flooding and guessed state | `scan` writes temp `scan-packet.json`; `diff` shares byte budget equally (512-byte floor) with rename aliases |
| Sweeping human WIP into commits | `baseline` hashes preexisting dirty blobs; `scan` marks `preexisting` and `editedSinceBaseline` |
| Stale plans (edit/stage race) | `snapshotId` hashes HEAD, isolated worktree tree, and real index; mismatches reject before mutation |
| Dropped, duplicate, or misordered files | Strict `commit-plan.v1` lists every changed path once across `commits[]`/`deferred[]` with DAG topo sort |
| Clobbered staging and mixed hunks | Commits via isolated temp index; `MIXED_STAGED` blocks unless deferred or `ackMixedStaged: true` |
| Hook bypass and partial failures | Real `git commit` honors hooks and signing; failure rolls back HEAD and index bytes, leaving files intact |
| Destructive undo and stash clutter | Invisible `refs/vibe-git/savepoints/*` refs (no stash or HEAD move); `rewind` previews and auto-saves first |
| Silent risk and opaque history | Script flags (`SECRET_RISK`, `MIXED_STAGED`, `TEST_WEAKENED`, `BLOAT_CEILING`, `NEW_DEPENDENCY`, `UNVERIFIED_LARGE`), `reversibility`, `Vibe-Kind:` trailer |
| Repo pollution and Git edge cases | Temp state in OS temp dir; `-z` NUL parsing, literal pathspecs, unborn repos, unsafe-op blocks, non-interactive env |

### How the sync hook works

| Behavior | Detail |
|---|---|
| Trigger | Pi extension `hooks/pi-sync.ts` on startup; Claude Code `SessionStart` hook in `~/.claude/settings.json` |
| Skip | No-op when `package.json` version, git HEAD, and every skill `VERSION` are unchanged |
| Scope | Replaces or prunes only skills listed in `.agent-skills-manifest.json`; other skills untouched |
| Method | Copies, not symlinks: no admin rights or Developer Mode on Windows |

<sub>Derived from each `SKILL.md` and `VERSION`, `inspector/scripts/`, `vibe-git/scripts/`, `vibe-git/schemas/`, `package.json`, `hooks/sync.mjs`, `hooks/pi-sync.ts`, and `readme/scripts/`.</sub>
