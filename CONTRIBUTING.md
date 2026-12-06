# Contributing

English | [简体中文](CONTRIBUTING.zh-CN.md)

## Add or change a skill

1. Keep each skill in `skills/<lowercase-hyphenated-name>/`. Its frontmatter `name` must match the directory.
2. Write `SKILL.md` in English and provide `SKILL.zh-CN.md`. English is the canonical agent entry point. Translate substantial reference documents into adjacent `*.zh-CN.md` files and link both languages.
3. Keep required code and resources inside the skill directory. Do not assume an app name, business module, local home path, device UUID, agent-only tool, or sibling skill.
4. Include scripts only when they improve repeatability. Use isolated fixtures for compiler/runtime checks and document platform requirements and skipped checks.
5. Keep claimed capabilities proportional to evidence. Separate candidate data, observed runtime output, link verification, and measured performance.

## Check your changes

Python 3.10+ is required for repository tooling:

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
python scripts/validate.py --test
```

Linux runs portable checks; macOS additionally runs Mach-O integration tests. Test instructions against a different project or isolated fixture when changing behavior. Review installation examples and both language versions together.

Keep credentials, signing material, private project identifiers, generated app binaries, build caches, and real user data out of contributions. Add only fixtures you can redistribute under this repository's MIT license, and retain attribution for referenced external work.

Open a pull request describing the user-visible change, affected skill, and checks actually run. A skill's API or integration may be agent-specific; describe that boundary instead of claiming support was tested in every agent.
