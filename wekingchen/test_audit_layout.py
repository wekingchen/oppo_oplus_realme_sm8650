import struct
import unittest
from audit_layout import parse_btf, offsets

class LayoutTests(unittest.TestCase):
    def test_nested_kabi_union_and_duplicate_variants(self):
        types=[None,("task_struct",4,64,[("",2,32,0)]),
               ("",5,16,[("",3,0,0)]),("",4,16,[("scx",4,64,0)]),
               ("",2,0,[]),("task_struct",4,64,[("scx",4,96,0)])]
        self.assertEqual(offsets(types,"task_struct","scx"),12)
        self.assertIsNone(offsets(types,"task_struct","unknown"))
        types[-1]=("task_struct",4,64,[("scx",4,64,0)])
        with self.assertRaises(ValueError):
            offsets(types,"task_struct","scx")

    def test_parse_minimal_btf(self):
        strings=b"\0thing\0member\0"
        t=struct.pack("<III",1,(4<<24)|1,8)+struct.pack("<III",7,1,0)
        header=struct.pack("<HBBIIIII",0xeb9f,1,0,24,0,len(t),len(t),len(strings))
        types=parse_btf(header+t+strings)
        self.assertEqual(offsets(types,"thing","member"),0)
        with self.assertRaises(ValueError):
            parse_btf(header+t+strings[:-1])
