"""Synthetic fixtures plus a local Mach-O round trip on macOS."""
import base64
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from analyze import analyze
from reports import parse
from symbols import index_symbols, xcrun

UID = "12345678-1234-5678-9ABC-DEF012345678"
LOG = f"""Process: Demo [77]
Version: 3 (8)
Exception Type: EXC_BAD_ACCESS (SIGSEGV)
Exception Subtype: KERN_INVALID_ADDRESS at 0x00002000
Triggered by Thread: 7

Thread 0:
0 Demo 0x1050 unrelated + 9

Thread 7 Crashed:
0 libobjc.A.dylib 0x8000 objc_msgSend + 4
1 Demo 0x1020 0x1000 + 32

Thread 8:
0 Demo 0x1030 unrelated + 8

Thread 7 crashed with ARM Thread State (64-bit):
    x0: 0x2000 x1: 0x12
    pc: 0x8000 lr: 0x1020
   far: 0x2000 esr: 0x92000006 (Data Abort) byte read

Binary Images:
0x1000 - 0x1fff +Demo arm64 <{UID}> /Demo.app/Demo
"""


def sample():
    return {"procName": "Demo", "exception": {"type": "EXC_BAD_ACCESS", "rawCodes": [1, 32]},
            "threads": [{"frames": []}, {"triggered": True, "frames": [
                {"imageIndex": 1, "imageOffset": 8}], "threadState": {
                    "pc": {"value": 4104}, "esr": {"value": 0x92000046}, "far": {"value": 32}}}],
            "usedImages": [{}, {"name": "Demo", "uuid": UID, "base": 4096, "size": 256, "arch": "arm64"}]}


def run_one(data, catalog=None):
    return analyze(parse(data if isinstance(data, str) else json.dumps(data))[0], catalog or {})


class Reports(unittest.TestCase):
    def test_nonmain(self):
        result = run_one(LOG)
        self.assertEqual(result["thread"], 7)
        self.assertEqual(len(result["frames"]), 2)
        self.assertEqual(result["frames"][1]["offset"], "0x20")
        self.assertEqual(result["frames"][1]["status"], "unresolved")
        self.assertEqual(result["saved_lr"][0]["offset"], "0x20")
        self.assertEqual(result["fault"]["access"], "data")
        self.assertIn("read", result["fault"]["signals"])
        self.assertIn("objc_lifetime_or_corruption", result["fault"]["signals"])
        self.assertEqual(result["fault"]["registers_equal_to_address"], ["x0"])
        self.assertNotIn("zombie_message", result["observations"])

    def test_exception_stack_separate(self):
        report = run_one("Last Exception Backtrace:\n(0x1031 0x1041)\n\n" + LOG)
        self.assertEqual(len(report["last_exception"]), 2)
        self.assertEqual(report["last_exception"][0]["offset"], "0x31")
        self.assertEqual(len(report["frames"]), 2)

    def test_missing_or_ambiguous_thread(self):
        for idx in (0, -1, 3):
            data = sample()
            data["faultingThread"] = idx
            data["threads"][1].pop("triggered")
            self.assertFalse(run_one(data)["frames"])
        result = run_one(LOG.replace("Thread: 7", "Thread: 0"))
        self.assertFalse(result["frames"])
        self.assertTrue(result["warnings"])

    def test_duplicate_modules_and_missing_load(self):
        result = run_one(LOG.replace("0x1000 + 32", "+ 0") +
                         f"0x3000 - 0x3fff Demo arm64 <{UID}> /Demo\n")
        self.assertEqual(result["frames"][1]["offset"], "0x20")
        self.assertFalse(result["frames"][1]["symbol"])

    def test_ips_header(self):
        result = run_one('{"app_version":"4.2"}\n' + json.dumps(sample()))
        self.assertEqual(result["version"], "4.2")
        self.assertEqual(result["frames"][0]["pc"], "0x1008")
        self.assertIn("write", result["fault"]["signals"])
        self.assertIn("low_address", result["fault"]["signals"])

    def test_arm64_effective_address(self):
        data = sample()
        state = data["threads"][1]["threadState"]
        state["x"] = [{"value": 0}, {"value": 16}]
        for word, esr, register, offset, direction in [
                (0xf9401002, 0x92000006, "x0", 32, "read"),   # ldr x2, [x0, #32]
                (0xb9001022, 0x92000046, "x1", 16, "write")]:  # str w2, [x1, #16]
            state["esr"]["value"] = esr
            data["instructionByteStream"] = {"atPC": base64.b64encode(word.to_bytes(4, "little")).decode()}
            result = run_one(data)
            operand = result["fault"]["operand"]
            self.assertTrue(operand["matches_exception"])
            self.assertEqual(operand["operation"], direction)
            self.assertEqual(operand["register"], register)
            self.assertEqual(operand["displacement"], offset)
            self.assertEqual("zero_base_operand" in result["fault"]["signals"], register == "x0")
            self.assertFalse(result["warnings"])
        state["x"][1]["value"] = 8
        self.assertTrue(run_one(data)["warnings"])
        data["usedImages"][1]["arch"] = "x86_64"
        self.assertIsNone(run_one(data)["fault"]["operand"])

    def test_unknown_instruction(self):
        data = sample()
        data["instructionByteStream"] = {"atPC": "HwAg1Q=="}  # nop
        self.assertIsNone(run_one(data)["fault"]["operand"])
        data["instructionByteStream"]["atPC"] = "bad!"
        result = run_one(data)
        self.assertTrue(result["warnings"])
        self.assertEqual(result["fault"]["access"], "data")

    def test_plain_thread_and_unindented_registers(self):
        data = LOG.replace("Thread 7 Crashed:", "Thread 7:").replace("    pc:", "pc:")
        result = run_one(data)
        self.assertEqual(result["fault"]["pc"], "0x8000")
        self.assertEqual(result["frames"][0]["module"], "libobjc.A.dylib")

    def test_legacy_asi(self):
        message = "Application Specific Information:\nFatal error: Index out of range\n\n"
        result = run_one(message + LOG)
        self.assertIn("bounds_trap", result["observations"])

    def test_jump(self):
        data = sample()
        data["exception"]["rawCodes"][1] = 4104
        data["threads"][1]["threadState"].pop("esr")
        result = run_one(data)
        self.assertEqual(result["fault"]["access"], "instruction_fetch")
        self.assertTrue(result["warnings"])

    def test_jump_with_lr_but_no_valid_pc_image(self):
        data = sample()
        thread = data["threads"][1]
        thread["threadState"] = {"pc": {"value": 32}, "lr": {"value": 4160}}
        thread["frames"] = [{"imageIndex": 0}]
        result = run_one(data)
        self.assertEqual(result["fault"]["access"], "instruction_fetch")
        self.assertEqual(result["saved_lr"][0]["offset"], "0x40")
        self.assertFalse(result["frames"][0]["module"])

    def test_double_free(self):
        report = run_one("ERROR: AddressSanitizer: attempting double-free on 0x123 in thread T0")
        self.assertEqual(report["category"], "asan_double_free")

    def test_pac(self):
        result = run_one(LOG.replace("at 0x00002000", "at 0xf1002000 -> 0x2000 (possible pointer authentication failure)"))
        self.assertEqual(result["fault"]["address"], "0xf1002000")
        self.assertIn("possible_pac_failure", result["fault"]["signals"])

    def test_invalid_index_and_offset(self):
        data = sample()
        data["threads"][1]["frames"] += [{"imageIndex": -1, "imageOffset": 1},
                                         {"imageIndex": 1, "imageOffset": 256}]
        result = run_one(data)
        self.assertIsNone(result["frames"][1]["uuid"])
        self.assertIsNone(result["frames"][2]["pc"])
        self.assertTrue(result["warnings"])

    def test_zombie_evidence(self):
        data = sample()
        data["asi"] = {"CoreFoundation": ["-[A run]: message sent to deallocated instance 0x91"]}
        self.assertIn("zombie_message", run_one(data)["observations"])

    def test_asan(self):
        log = """==42==ERROR: AddressSanitizer: heap-use-after-free on address 0x123
READ of size 8 at 0x123 thread T0
    #0 0x10 in consume
freed by thread T2 here:
    #0 0x20 in dispose
previously allocated by thread T0 here:
    #0 0x30 in create
Thread T2 created by T0 here:
    #0 0x40 in spawn
"""
        result = run_one(log)
        self.assertEqual(result["category"], "asan_heap_use_after_free")
        self.assertIn("T2", result["context"]["free"])
        self.assertFalse(result["missing_traces"])
        self.assertEqual(run_one(log.split("freed by")[0])["missing_traces"], ["free", "allocation"])
        for key, fn in zip(("access", "free", "allocation"), ("consume", "dispose", "create")):
            self.assertEqual(len(result["traces"][key]), 1)
            self.assertIn(fn, result["traces"][key][0])

    def test_jetsam(self):
        data = {"largestProcess": "Other", "memoryStatus": {"pageSize": 16384},
                "processes": [{"name": "Other", "rpages": 100}, {"name": "App", "reason": "vm-pageshortage", "rpages": 4}]}
        result = run_one(data)
        self.assertEqual(result["victims"][0]["bytes"], 65536)
        self.assertEqual(result["victims"][0]["process"], "App")
        del data["processes"][1]["reason"]
        self.assertFalse(run_one(data)["victims"])

    def test_metrickit(self):
        node = {"binaryName": "Demo", "binaryUUID": UID, "offsetIntoBinaryTextSegment": 8,
                "address": 4104, "subFrames": [{}, {}]}
        item = {"callStackTree": {"callStacks": [{"threadAttributed": True, "callStackRootFrames": [node]}]},
                "diagnosticMetaData": {"signal": 11}}
        result = run_one({"crashDiagnostics": [item]})
        self.assertEqual(result["frames"][0]["base"], "0x1000")
        self.assertTrue(result["warnings"])
        self.assertEqual(result["fault"]["access"], "unknown")

    def test_other_categories(self):
        for fields, category in [({"termination": {"code": 0x8badf00d}}, "watchdog"),
                                 ({"termination": {"namespace": "DYLD"}}, "dyld"),
                                 ({"asi": {"Swift": ["Fatal error: Index out of range"]}}, "bounds_trap"),
                                 ({"exception": {"type": "EXC_GUARD"}}, "guard"),
                                 ({"asi": ["malloc: double free"]}, "allocator_diagnostic")]:
            data = sample()
            data["exception"] = {"signal": "SIGABRT"}
            data.update(fields)
            self.assertEqual(run_one(data)["category"], category)

    def test_recursion_and_guard(self):
        data = sample()
        data["threads"][1]["frames"] *= 6
        data["vmRegionInfo"] = "---> STACK GUARD"
        result = run_one(data)
        self.assertIn("repeating_frames", result["observations"])
        self.assertIn("stack_guard", result["fault"]["signals"])

    def test_cli_partial_failure(self):
        with TemporaryDirectory() as tmp:
            file = Path(tmp) / "good.crash"
            file.write_text(LOG)
            result = subprocess.run([sys.executable, str(Path(__file__).with_name("analyze.py")), file, "-"],
                                    input='{"bug_type":"309"}\n{', capture_output=True, text=True)
            self.assertEqual(result.returncode, 1)
            good, bad = json.loads(result.stdout)
            self.assertIn("fault", good)
            self.assertIn("error", bad)

    @patch("symbols.xcrun")
    def test_never_lookup_wrong_build(self, tool):
        for uid, arch, error in (("0"*32, "arm64", "no_matching_uuid"),
                                 (UID.lower().replace("-", ""), "arm64e", "slice_mismatch")):
            result = run_one(sample(), {uid: {arch: Path("Example")}})
            self.assertEqual(result["frames"][0]["lookup"], error)
        tool.assert_not_called()

    @unittest.skipUnless(sys.platform == "darwin", "Mach-O tools require macOS")
    def test_real_macho(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "demo.c"
            src.write_text("int fixture_function(void) { return 42; }\nint main(void) { return fixture_function(); }\n")
            binary = str(root / "Demo")
            xcrun("clang", "-g", "-O0", str(src), "-o", binary)
            catalog = index_symbols([root])
            uid, slices = next(iter(catalog.items()))
            pc = int(re.search(r"^([a-fA-F0-9]+) T _fixture_function$", xcrun("nm", binary), re.M)[1], 16)
            base = int(re.search(r"segname __TEXT\s+vmaddr (0x\w+)", xcrun("otool", "-l", binary))[1], 16)
            data = sample()
            data["usedImages"][1].update(base=base+0x4000, size=pc-base+32, uuid=uid, arch=next(iter(slices)))
            data["threads"][1]["frames"][0]["imageOffset"] = pc-base
            resolved = run_one(data, catalog)["frames"][0]
            self.assertIn("fixture_function", resolved["resolved"])
            self.assertIn("demo.c:1", resolved["resolved"])
