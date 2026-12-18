# Agent Skills

English | [简体中文](README.zh-CN.md)

Reusable skills for coding agents, with an initial focus on iOS and Apple-platform development and room for other engineering workflows. Each skill is self-contained and follows the [Agent Skills format](https://agentskills.io/specification).

English is the default documentation language. Chinese translations are provided alongside the English files; the canonical agent entry point is always `SKILL.md`.

## Skills

| Skill | Purpose | Runtime requirements |
| --- | --- | --- |
| [ios-binary-reordering](skills/ios-binary-reordering/SKILL.md) | Capture startup calls and generate a UUID-checked Mach-O linker order file; distinguish measured startup order from historical candidates. | macOS, Xcode command-line tools, Python 3.10+; an iOS/macOS project for real capture |
| [ios-crash-analysis](skills/ios-crash-analysis/SKILL.md) | Analyze Apple crash reports, MetricKit, jetsam and ASan traces. Check memory fault evidence and symbolicate with matching local dSYMs. | Python 3.10+ for parsing, macOS with Xcode tools for symbolication |
| [ios-hang-analysis](skills/ios-hang-analysis/SKILL.md) | Inspect main-thread stalls, MetricKit hang trees and synchronous wait chains. | Python 3.10+, Xcode on macOS for .trace |
| [ios-render-performance](skills/ios-render-performance/SKILL.md) | Correlate hitches with sampled stacks and check frame pacing against variable budgets. | Python 3.10+, Xcode on macOS for .trace |
| [ios-launch-performance](skills/ios-launch-performance/SKILL.md) | Compare startup milestones and XCTest metrics. Inspect MetricKit histograms and launch intervals. | Python 3.10+, Xcode on macOS for .trace and .xcresult |

## Install

### Skills CLI

Use the third-party [Skills CLI](https://github.com/vercel-labs/skills) with a supported Node.js version. Its current [installation requirements and options](https://github.com/vercel-labs/skills/blob/main/docs/commands.md) are maintained upstream.

List available skills without installing:

```sh
npx skills add sean-wxf-dev/agent-skills --list
```

Choose the skill and agent you use. Substitute any name from the catalog in these examples.

```sh
# Codex
npx skills add sean-wxf-dev/agent-skills --skill ios-crash-analysis -a codex -g
npx skills add sean-wxf-dev/agent-skills --skill ios-binary-reordering -a codex -g

# Claude Code
npx skills add sean-wxf-dev/agent-skills --skill ios-binary-reordering -a claude-code -g

# Cursor
npx skills add sean-wxf-dev/agent-skills --skill ios-binary-reordering -a cursor -g

# OpenCode
npx skills add sean-wxf-dev/agent-skills --skill ios-binary-reordering -a opencode -g
```

Select multiple agents by repeating `-a`, for example `-a codex -a claude-code`. Omit `-g` to install into the current project. To choose skills and agents interactively:

```sh
npx skills add sean-wxf-dev/agent-skills
```

The CLI handles each agent's installation layout. Installing a skill does not install Xcode or its runtime dependencies, or run any application build. Support for other agents follows the [CLI's supported agents](https://github.com/vercel-labs/skills#supported-agents).

### Manual installation

Clone once to a location of your choice:

```sh
git clone https://github.com/sean-wxf-dev/agent-skills.git
cd agent-skills
```

Copy the **whole skill directory**, including scripts, assets, and references. Check for an existing same-named skill before copying; preserve your local changes.

For Codex installations that use `~/.codex/skills`:

```sh
mkdir -p "$HOME/.codex/skills"
cp -R skills/ios-binary-reordering "$HOME/.codex/skills/"
```

If your Codex setup uses `$CODEX_HOME/skills` or the shared `~/.agents/skills` location, use that configured destination instead.

For Claude Code:

```sh
mkdir -p "$HOME/.claude/skills"
cp -R skills/ios-binary-reordering "$HOME/.claude/skills/"
```

For project-scoped installations, use `.agents/skills/ios-binary-reordering` for agents that support the shared directory, or `.claude/skills/ios-binary-reordering` for Claude Code. For other agents, use their documented skill directory or the CLI above. Reload/restart the agent if it does not discover the new skill.

## Use

### Performance analysis

```text
Use $ios-hang-analysis to investigate the freeze in hang.trace and identify evidence for a lock wait.
Use $ios-render-performance to inspect scroll.trace for late frames during list reuse.
Use $ios-launch-performance to compare after.xcresult with before.xcresult.
```

Each skill also accepts offline input. See its entry for examples and supported formats.

### Crash analysis

```text
Use $ios-crash-analysis to analyze incident.ips with Release.xcarchive. What evidence supports a use-after-free and how can we verify it?
```

The archive is optional. For a local JSON report run `python3 skills/ios-crash-analysis/scripts/analyze.py incident.ips` from this checkout.

### Binary reordering

In Codex:

```text
Use $ios-binary-reordering to capture this project's startup calls and generate a validated order file.
```

In Claude Code:

```text
/ios-binary-reordering Generate a validated startup order file for this project.
```

Other agents can select the skill from its description or accept a request to use `ios-binary-reordering`. Ask for a Chinese response when desired; installing the English entry point does not restrict the conversation language.

The skill first discovers your project, target, configuration, architecture, and capture milestone. It does not assume an app name, bundle ID, device UUID, directory structure, dependency manager, or a particular MCP service. A simulator Debug capture is not evidence of device Release performance.

## Repository layout

```text
skills/<skill-name>/
├── SKILL.md                 # Canonical English agent entry point
├── SKILL.zh-CN.md           # Chinese translation
├── agents/                 # Optional agent UI metadata
├── assets/                 # Files copied into generated output
├── scripts/                # Self-contained tools and tests
└── references/             # English documentation and *.zh-CN.md translations
```

Keep skills independent so an individual skill can be installed without the rest of this repository. Agent-specific metadata is optional; the core instructions and scripts use the shared format.

## Validate and contribute

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
python scripts/validate.py --test
```

Validation checks skill metadata, bilingual documentation, and relative Markdown links, then runs each skill's isolated tests. macOS also runs the real Mach-O compiler/runtime/linker integration test; that test is skipped on other platforms. GitHub Actions runs the checks on Linux and macOS.

See [CONTRIBUTING.md](CONTRIBUTING.md) for the contribution and translation conventions. Licensed under [MIT](LICENSE).
