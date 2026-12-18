import unittest

from analyze import SCHEMAS, analyze, duration
from trace_reader import read_xml


class HangTests(unittest.TestCase):
    def test_different_run_selectors(self):
        xml = """<trace-query-result>
        <node xpath='/trace-toc/run[@number="1"]/data'><schema name="hang"/>
        <row><start>0</start><duration>1000000</duration></row></node>
        <node xpath="/trace-toc/run[2]/data"/></trace-query-result>"""
        with self.assertRaisesRegex(ValueError, "single run"):
            read_xml(xml, SCHEMAS)

    def test_rare_wait(self):
        samples = [{"at_ms": i, "state": "Running", "stack": [name]}
                   for i, name in enumerate(["layout", "build", "load", "__ulock_wait"])]
        data = {"events": [{"start_ms": 0, "duration_ms": 20}], "samples": samples}
        event = analyze(data)["incidents"][0]
        self.assertEqual(event["wait_frames"], ["__ulock_wait"])
        self.assertEqual(event["next_check"], "mixed_running_and_wait_evidence")

    def test_metric_tree_branches(self):
        branch = {"binaryName": "Demo", "sampleCount": 3,
                  "subFrames": [{"symbol": "A"}, {"symbol": "B"}]}
        item = {"diagnosticMetaData": {"hangDuration": "1,234 ms"},
                "callStackTree": {"callStacks": [{"threadAttributed": True, "callStackRootFrames": [branch]}]}}
        result = analyze({"hangDiagnostics": [item]})["incidents"][0]
        self.assertEqual(result["duration_ms"], 1234)
        self.assertEqual({p[-1]["symbol"] for p in result["paths"]}, {"A", "B"})
        self.assertEqual(duration("1.2 secs"), 1200)

    def test_ambiguous(self):
        item = {"callStackTree": {"callStacks": [{}]}, "hangDuration": "200 ms"}
        self.assertTrue(analyze(item)["incidents"][0]["warnings"])
        with self.assertRaises(ValueError):
            analyze({"callStackTree": {"callStacks": []}})

    def test_cycle_and_missing_samples(self):
        report = analyze({"events": [{"start_ms": 1, "duration_ms": 800,
                                      "waits_for": {"main": "worker", "worker": "main"}},
                                     {"start_ms": 900, "duration_ms": 10}]})
        first, second = report["incidents"]
        self.assertTrue(first["cycle_candidate"])
        self.assertEqual(first["dependency_chain"], ["main", "worker", "main"])
        self.assertEqual(second["next_check"], "insufficient_evidence")

    def test_boundary_and_wait(self):
        event = {"start_ms": 15, "duration_ms": 20}
        samples = [{"at_ms": 15, "stack": ["__ulock_wait", "save"]},
                   {"at_ms": 35, "state": "Running", "stack": ["load"]}]
        result = analyze({"events": [event], "samples": samples})["incidents"][0]
        self.assertEqual(result["main_samples"], 1)
        self.assertEqual(result["next_check"], "inspect_wait_owner")

    def test_xctrace_refs(self):
        xml = """<trace-query-result><node><schema name="potential-hangs"/>
        <row><start-time>1000000</start-time><duration>300000000</duration></row></node>
        <node><row><sample-time>1000000</sample-time><thread id="3" fmt="Main Thread"/>
        <thread-state fmt="Running"/><tagged-backtrace id="7"><frame name="work"/></tagged-backtrace></row>
        <row><sample-time>2000000</sample-time><thread ref="3"/>
        <tagged-backtrace ref="7"/></row></node></trace-query-result>"""
        item = analyze(read_xml(xml, SCHEMAS))["incidents"][0]
        self.assertEqual(item["duration_ms"], 300)
        self.assertEqual(item["top_stacks"], [{"stack": ["work"], "count": 2}])
        window = read_xml(xml, SCHEMAS, interval=(1, 2))
        self.assertEqual(analyze(window)["incidents"][0]["main_samples"], 1)

    def test_invalid(self):
        with self.assertRaises(ValueError):
            analyze({"events": [{"start_ms": 0, "duration_ms": -1}]})
        with self.assertRaises(ValueError):
            read_xml("<trace-query-result/>", SCHEMAS)
