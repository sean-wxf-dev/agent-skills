import unittest
from generate import select_seed, resolve, parse_symbol, parse_text_bounds, select_uuid

class OrderTests(unittest.TestCase):
    def test_seed_keeps_first_occurrence_and_only_defined_code(self):
        self.assertEqual(select_seed(['_b', '_missing', '_a', '_b'], {'_a','_b'}), ['_b','_a'])

    def test_trace_uses_return_address_minus_one_and_deduplicates(self):
        self.assertEqual(resolve([0x111, 0x120, 0x121, 0x111], [(0x100,'_a'),(0x120,'_b'),(0x140,'_end')]), ['_a','_b'])

    def test_localized_private_external_annotation_is_not_symbol(self):
        self.assertEqual(parse_symbol("0000000000000120 (__TEXT,__text) non-external (was a private external) _$s7Example4testyyF"), (0x120,"_$s7Example4testyyF"))
        self.assertEqual(parse_symbol("0000000000000130 (__TEXT,__text) weak external _weak"), (0x130,"_weak"))

    def test_collector_timer_is_excluded(self):
        self.assertEqual(resolve([0x111, 0x131], [(0x100,"_main"),(0x130,"___LOScheduleExport_block_invoke")]), ["_main"])

    def test_text_section_bounds(self):
        dump = "  sectname __text\n   segname __TEXT\n      addr 0x1000\n      size 0x0200\n  sectname __stubs\n   segname __TEXT\n      addr 0x1200\n      size 0x0040\n"
        self.assertEqual(parse_text_bounds(dump), (0x1000,0x1200))

    def test_architecture_specific_uuid(self):
        dump = "UUID: AAAA (arm64) /tmp/App\nUUID: BBBB (x86_64) /tmp/App"
        self.assertEqual(select_uuid(dump, "x86_64"), "BBBB")
        with self.assertRaises(ValueError):
            select_uuid(dump, "armv7")

    def test_text_range_rejects_non_code_address(self):
        with self.assertRaises(ValueError):
            resolve([0x301], [(0x100,"_a")], (0x100,0x200))

    def test_unknown_pc_fails(self):
        with self.assertRaises(ValueError):
            resolve([0x99], [(0x100,'_a')])

if __name__ == '__main__':
    unittest.main()
