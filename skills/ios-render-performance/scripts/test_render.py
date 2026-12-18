from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from analyze import analyze, read, SCHEMAS
from trace_reader import read_xml


class RenderTests(unittest.TestCase):
    def test_explicit_hitch_time(self):
        xml = """<trace-query-result><node><schema name="hitches">
        <col><mnemonic>start</mnemonic></col><col><mnemonic>duration</mnemonic></col>
        <col><mnemonic>hitch-duration</mnemonic></col></schema>
        <row><start-time>0</start-time><duration>25000000</duration><duration>8333000</duration></row>
        </node></trace-query-result>"""
        self.assertAlmostEqual(analyze(read_xml(xml, SCHEMAS))["total_ms"], 8.333)

    def test_dynamic_rate(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"frame.csv"
            path.write_text("start_ms,duration_ms,budget_ms\n0,16,16.667\n16,16,8.333\n")
            result = analyze(read(path, 1, None))
        self.assertEqual(result["over_budget_fraction"], .5)
        self.assertAlmostEqual(result["total_ms"], 7.667)
        self.assertEqual(result["p95_frame_ms"], 16)
        self.assertNotIn("hitch_ms_per_recorded_second", result)

    def test_no_late_frames(self):
        result = analyze({"frames": [{"start_ms": 1, "duration_ms": 8.334, "budget_ms": 8.333}]})
        self.assertEqual(result["count"], 0)

    def test_hitch_duration_not_frame_duration(self):
        data = {"events": [{"start_ms": 30, "duration_ms": 8}, {"start_ms": 10, "duration_ms": 4}],
                "samples": [{"at_ms": 31, "stack": ["layout"]}, {"at_ms": 38, "stack": ["later"]}]}
        result = analyze(data, 2000)
        self.assertEqual(result["hitch_ms_per_recorded_second"], 6)
        self.assertEqual(result["worst"][0]["main_samples"], 1)
        self.assertNotIn("hitch_ms_per_recorded_second", analyze(data))
        with self.assertRaises(ValueError):
            analyze(data, 20)

    def test_no_double_counting(self):
        with self.assertRaises(ValueError):
            analyze({"events": [{"start_ms": 2, "duration_ms": 30}, {"start_ms": 3, "duration_ms": 5}]})
        for value in (0, -1, float("nan")):
            with self.assertRaises(ValueError):
                analyze({"frames": [{"start_ms": 0, "duration_ms": 16, "budget_ms": value}]})

    def test_xml_col_mapping_and_pid(self):
        xml = """<trace-query-result><node><schema name="hitches">
        <col><mnemonic>start</mnemonic></col><col><mnemonic>duration</mnemonic></col>
        <col><mnemonic>process</mnemonic></col></schema>
        <row><time>1000000</time><time>23000000</time><process fmt="Demo (2)"/></row>
        <row><time>2000000</time><time>34000000</time><process fmt="Other (4)"/></row>
        </node></trace-query-result>"""
        with self.assertRaises(ValueError):
            read_xml(xml, SCHEMAS)
        result = analyze(read_xml(xml, SCHEMAS, process="Demo"))
        self.assertEqual(result["total_ms"], 23)
