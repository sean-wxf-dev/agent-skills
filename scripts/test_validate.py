"""Regression tests for documentation errors that can break an installed skill."""
from pathlib import Path
import tempfile
import unittest

from validate import validate_markdown, validate_skill


class PublicationChecks(unittest.TestCase):
    def test_missing_linked_resource_is_reported(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            page = root / 'SKILL.md'
            page.write_text('[Integration](references/missing.md)\n')
            self.assertTrue(validate_markdown(page, root))
            (root / 'references').mkdir()
            (root / 'references/missing.md').write_text('# Integration\n')
            self.assertEqual(validate_markdown(page, root), [])

    def test_code_sample_is_not_a_document_link(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            page = root / 'sample.md'
            page.write_text('```text\n[example](not-a-file.md)\n```\n')
            self.assertEqual(validate_markdown(page, root), [])

    def test_skill_renaming_requires_matching_metadata(self):
        with tempfile.TemporaryDirectory() as temp:
            skill = Path(temp) / 'new-name'
            skill.mkdir()
            entry = skill / 'SKILL.md'
            entry.write_text('---\nname: old-name\ndescription: Use when capturing startup calls.\n---\n# Skill\n')
            (skill / 'SKILL.zh-CN.md').write_text('# 中文\n')
            self.assertTrue(validate_skill(skill))
            entry.write_text(entry.read_text().replace('old-name', 'new-name'))
            self.assertEqual(validate_skill(skill), [])


if __name__ == '__main__':
    unittest.main()
