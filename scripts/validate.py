#!/usr/bin/env python3
"""Validate the bilingual skill catalog and optionally run isolated tests."""
import argparse
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import unquote, urlsplit

import yaml


NAME = re.compile(r'[a-z0-9]+(?:-[a-z0-9]+)*')
LINK = re.compile(r'!?\[[^\]]*\]\(([^)]+)\)')


def validate_skill(skill):
    errors = []
    for name in ('SKILL.md', 'SKILL.zh-CN.md'):
        if not (skill / name).is_file():
            errors.append(f'{skill.name}: missing {name}')
    entry = skill / 'SKILL.md'
    if not entry.is_file():
        return errors
    text = entry.read_text(encoding='utf-8')
    match = re.match(r'\A---\r?\n(.*?)\r?\n---(?:\r?\n|\Z)', text, re.S)
    if not match:
        return [*errors, f'{entry}: missing YAML frontmatter']
    try:
        meta = yaml.safe_load(match[1])
    except yaml.YAMLError as error:
        return [*errors, f'{entry}: invalid YAML: {error}']
    if not isinstance(meta, dict):
        return [*errors, f'{entry}: frontmatter must be a mapping']
    if not NAME.fullmatch(skill.name) or len(skill.name) > 64 or meta.get('name') != skill.name:
        errors.append(f'{entry}: name must match a lowercase hyphenated directory name (up to 64 characters)')
    description = meta.get('description')
    if not isinstance(description, str) or not description.strip() or len(description) > 1024:
        errors.append(f'{entry}: description must contain 1–1024 characters')
    if not text[match.end():].strip():
        errors.append(f'{entry}: empty instructions')
    return errors


def validate_markdown(page, root):
    text = page.read_text(encoding='utf-8')
    text = re.sub(r'^(`{3,}|~{3,}).*?^\1[^\n]*$', '', text, flags=re.M | re.S)
    errors = []
    for raw in LINK.findall(text):
        destination = raw.strip().split(' "', 1)[0].strip('<>')
        parsed = urlsplit(destination)
        if parsed.scheme or parsed.netloc or not parsed.path:
            continue
        target = (page.parent / unquote(parsed.path)).resolve()
        if not target.is_relative_to(root.resolve()) or not target.exists():
            errors.append(f'{page}: broken or out-of-repository link: {destination}')
    return errors


def validate(root):
    errors = []
    for name in ('README.md', 'README.zh-CN.md', 'CONTRIBUTING.md', 'CONTRIBUTING.zh-CN.md', 'LICENSE'):
        if not (root / name).is_file():
            errors.append(f'Missing repository file: {name}')
    skills = sorted(p for p in (root / 'skills').glob('*') if p.is_dir())
    if not skills:
        errors.append('No skills found')
    for skill in skills:
        errors.extend(validate_skill(skill))
    for path in root.rglob('*'):
        if any(part in {'.git', '.venv', '__pycache__', 'node_modules'} for part in path.relative_to(root).parts):
            continue
        if path.is_symlink():
            errors.append(f'Publish regular files, not local symlinks: {path}')
        elif path.is_file() and path.suffix == '.md':
            errors.extend(validate_markdown(path, root))
    return errors, skills


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--test', action='store_true', help='Run repository and per-skill isolated tests')
    args = parser.parse_args()
    root = args.root.resolve()
    errors, skills = validate(root)
    if errors:
        print('\n'.join(errors), file=sys.stderr)
        return 1
    print(f'Validated {len(skills)} skill(s), bilingual entry points, and local Markdown links.', flush=True)
    if args.test:
        for directory in [root / 'scripts', *(skill / 'scripts' for skill in skills)]:
            if next(directory.glob('test_*.py'), None):
                result = subprocess.run([sys.executable, '-m', 'unittest', 'discover', '-s', str(directory), '-p', 'test_*.py'])
                if result.returncode:
                    return result.returncode
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
