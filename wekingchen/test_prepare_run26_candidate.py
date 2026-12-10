import struct
import tempfile
import unittest
from pathlib import Path
from tools import prepare_run26_candidate as p

class Run26CandidateTests(unittest.TestCase):
    def setUp(self):
        self.stock=bytearray(4096)
        self.stock[:8]=b"ANDROID!"
        struct.pack_into("<4I",self.stock,8,64,0,469762474,1584)
        struct.pack_into("<I",self.stock,40,4)
        self.stock=bytes(self.stock)
        self.image=bytes(56)+b"ARMd"+bytes(8)
        header=bytearray(self.stock)
        struct.pack_into("<I",header,8,len(self.image))
        self.payload=bytes(header)+self.image+bytes((-len(self.image))%4096)

    def test_roundtrip_and_reject_modified_payload(self):
        p.verify_payload(self.payload,self.stock,self.image)
        for offset in (8,40,4096,4096+len(self.image)):
            damaged=bytearray(self.payload)
            damaged[offset]^=1
            with self.subTest(offset=offset),self.assertRaises(ValueError):
                p.verify_payload(bytes(damaged),self.stock,self.image)
        for damaged in (self.payload[:-1],self.payload+b"x"):
            with self.assertRaises(ValueError):
                p.verify_payload(damaged,self.stock,self.image)

    def test_refuse_unknown_stock_and_inputs(self):
        with self.assertRaises(ValueError):
            p.make_payload(self.stock,self.image)
        with tempfile.TemporaryDirectory() as d:
            a=Path(d)/"stock.zip";b=Path(d)/"run.zip"
            a.write_bytes(b"bad");b.write_bytes(b"bad")
            with self.assertRaisesRegex(ValueError,"input ZIP digest mismatch"):
                p.read_inputs(a,b)
