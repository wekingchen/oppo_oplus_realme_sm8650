import hashlib
import json
import struct
import unittest
from audit_layout import parse_btf, offsets, fingerprint_checks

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

    def test_member_fingerprint_detects_type_change_at_same_offset(self):
        variant=[{"bytes":8,"members":[{"name":"field","bit_offset":0,"type":{"kind":1,"name":"unsigned long","bytes":8}}]}]
        digest=hashlib.sha256(json.dumps(variant,sort_keys=True,separators=(",",":")).encode()).hexdigest()
        expected=[{"struct":"sample","bytes":8,"sha256":digest,"required_this_round":True}]
        self.assertTrue(fingerprint_checks({"sample":variant},expected)[0]["match"])
        variant[0]["members"][0]["type"]["name"]="long"
        self.assertFalse(fingerprint_checks({"sample":variant},expected)[0]["match"])
        self.assertFalse(fingerprint_checks({},expected)[0]["match"])

    def test_only_exact_sysvipc_member_can_be_excluded(self):
        field={"name":"base","bit_offset":0,"bit_width":0,"type":{"kind":1,"name":"long","bytes":8}}
        extra={"name":"sysvsem","bit_offset":64,"bit_width":0,"type":{"kind":4,"name":"sysv_sem","bytes":8}}
        v=[{"bytes":16,"members":[field]}]
        digest=hashlib.sha256(json.dumps(v,sort_keys=True,separators=(",",":")).encode()).hexdigest()
        expected=[{"struct":"sample","bytes":16,"sha256":digest,"required_this_round":True,"allowed_extra_members":[extra]}]
        self.assertTrue(fingerprint_checks({"sample":[{"bytes":16,"members":[field,extra]}]},expected)[0]["match"])
        self.assertFalse(fingerprint_checks({"sample":v},expected)[0]["match"])
        self.assertFalse(fingerprint_checks({"sample":[{"bytes":16,"members":[field,{**extra,"bit_offset":32}]}]},expected)[0]["match"])
        self.assertFalse(fingerprint_checks({"sample":[{"bytes":16,"members":[field,extra,extra]}]},expected)[0]["match"])
