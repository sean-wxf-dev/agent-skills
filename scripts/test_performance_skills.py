"""Keep the portable performance skill copies and their runnable examples in sync."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest


SKILLS = Path(__file__).resolve().parents[1] / "skills"
EXAMPLES = {
    "ios-hang-analysis": ("incidents", 1),
    "ios-launch-performance": ("metrics", 7),
    "ios-render-performance": ("worst", 1),
}


class StandalonePerformanceSkills(unittest.TestCase):
    def test_vendored_reader_matches(self):
        readers = {(SKILLS / name / "scripts/trace_reader.py").read_bytes() for name in EXAMPLES}
        self.assertEqual(len(readers), 1, "Apply trace reader fixes to all three independent copies")

    def test_documented_inputs_after_standalone_copy(self):
        for name, (field, count) in EXAMPLES.items():
            with self.subTest(name=name), tempfile.TemporaryDirectory() as temp:
                root = Path(temp) / name
                shutil.copytree(SKILLS / name, root, ignore=shutil.ignore_patterns("__pycache__"))
                def examples(file):
                    return re.findall(r"```(csv|json)\n(.*?)```", (root / file).read_text(encoding="utf-8"), re.S)

                inputs = examples("SKILL.md")
                self.assertTrue(inputs)
                self.assertEqual(inputs, examples("SKILL.zh-CN.md"))
                for extension, data in inputs:
                    sample = root / f"sample.{extension}"
                    sample.write_text(data, encoding="utf-8")
                    output = subprocess.check_output(
                        [sys.executable, "scripts/analyze.py", sample.name], cwd=root, timeout=10)
                    self.assertEqual(len(json.loads(output)[field]), count)
