import unittest

from analyze import analyze, SCHEMAS
from trace_reader import read_xml


def run(frame, kind="cold"):
    return dict(device="Phone", os="18.4", configuration="Release", kind=kind,
                scenario="home", main_ms=20, first_frame_ms=frame)


class LaunchTests(unittest.TestCase):
    def test_separate_and_compare(self):
        data = {"runs": [run(100), run(120), run(130), run(30, "warm")]}
        result = analyze(data, {"runs": [run(150)]})
        rows = [r for r in result["metrics"] if r["metric"] == "to_first_frame"]
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["median_ms_change_pct"], -20)
        self.assertEqual(rows[0]["p90_ms_delta"], -20)
        self.assertTrue(rows[0]["current"]["small_sample"])
        self.assertNotIn("baseline", rows[1])

    def test_sparse_milestones(self):
        result = analyze({"runs": [dict(run(100), interactive_ms=300)]})
        row = next(m for m in result["metrics"] if m["metric"] == "first_frame_to_interactive")
        self.assertEqual(row["current"]["median_ms"], 200)

    def test_invalid_comparisons(self):
        with self.assertRaises(ValueError):
            analyze({"runs": [run(15)]})
        with self.assertRaises(ValueError):
            analyze({"runs": [run(25, "resume")]}, {"runs": [run(50)]})

    def test_xcresult(self):
        report = [{"testIdentifier": "testA", "testRuns": [{
            "testPlanConfiguration": {"configurationName": "Default"},
            "device": {"deviceId": "private-id"},
            "metrics": [{"displayName": "Application Launch", "unitOfMeasurement": "s",
                         "measurements": [.6, .8]}, {"displayName": "CPU", "unitOfMeasurement": "%"}]}]}]
        result = analyze(report)
        self.assertEqual(result["metrics"][0]["current"]["median_ms"], 700)
        self.assertNotIn("private-id", str(result))
        self.assertTrue(result["warnings"])

    def test_xcresult_os_mismatch(self):
        def result(os):
            return [{"testIdentifier": "test", "testRuns": [{
                "testPlanConfiguration": {"configurationName": "Release"},
                "device": {"deviceId": "A", "osVersion": os},
                "metrics": [{"displayName": "Launch", "unitOfMeasurement": "s", "measurements": [1]}]}]}]
        with self.assertRaisesRegex(ValueError, "No comparable"):
            analyze(result("18"), result("17"))

    def test_histogram(self):
        values = {"1": {"bucketStart": "1,000 ms", "bucketEnd": "2 s", "bucketCount": 3},
                  "0": {"bucketStart": "0 ms", "bucketEnd": "1 s", "bucketCount": 7}}
        data = {"applicationLaunchMetrics": {"histogrammedResumeTime": {"histogramValue": values}}}
        row = analyze(data)["metricKit"]["histogrammedResumeTime"]
        self.assertEqual(row["p50_range_ms"], [0, 1000])
        self.assertEqual(row["p90_range_ms"], [1000, 2000])
        with self.assertRaises(ValueError):
            analyze(data, data)

    def test_nested_intervals(self):
        xml = """<trace-query-result><node><schema name="dyld-activity-interval"/>
        <row><start-time>0</start-time><duration>40000000</duration></row>
        <row><start-time>1000000</start-time><duration>10000000</duration></row></node></trace-query-result>"""
        result = analyze(read_xml(xml, SCHEMAS))
        self.assertEqual(result["longest_intervals"][0]["duration_ms"], 40)
        self.assertNotIn("total_ms", result)
