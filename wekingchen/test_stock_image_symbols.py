import gzip
import importlib.util
import struct
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

TOOLS=Path(__file__).parent/"tools"
sys.path.insert(0,str(TOOLS))
try:
    import stock_image_symbols as s
finally:
    sys.path.remove(str(TOOLS))

class StockImageSymbolsTests(unittest.TestCase):
    def fixture(self):
        # Synthetic table with the same generator format, not a device image.
        count=10019
        b=bytearray(4096)
        b[56:60]=b'ARMd'
        struct.pack_into('<Q',b,16,1<<24)
        def pad():
            b.extend(b'\0'*((-len(b))%8))
        b.extend(struct.pack('<%dI'%count,*range(count)))
        pad()
        b.extend(struct.pack('<Q',0xffffffc008000000))
        b.extend(struct.pack('<Q',count))
        names=[b'T_text']+[b'tfunc%05d'%i for i in range(count-1)]
        names_start=len(b)
        markers=[]
        for i,name in enumerate(names):
            if i%256==0:
                markers.append(len(b)-names_start)
            b.extend(bytes([len(name)])+name)
        pad()
        marker_start=len(b)
        b.extend(struct.pack('<%dI'%len(markers),*markers))
        pad()
        for i in sorted(range(count),key=lambda i:names[i][1:]):
            b.extend(i.to_bytes(3,'big'))
        pad()
        idx=[]
        start=len(b)
        for c in range(256):
            idx.append(len(b)-start)
            b.extend(bytes([c if 32<=c<127 else 113,0]))
        pad()
        b.extend(struct.pack('<256H',*idx))
        return bytes(b),marker_start,count

    def test_complete_table_and_corrupted_marker(self):
        data,marker,n=self.fixture()
        found=s.recover(data)
        self.assertEqual(len(found),n)
        self.assertEqual(found[0],('T','_text',0))
        self.assertEqual(found[-1],('t','func10017',10018))
        bad=bytearray(data)
        bad[marker+4]^=1
        with self.assertRaises(ValueError):
            s.recover(bytes(bad))

    def test_v4_boot_header_and_identity_guard(self):
        data,_,_=self.fixture()
        kernel=gzip.compress(data)
        boot=bytearray(4096)
        boot[:8]=b'ANDROID!'
        struct.pack_into('<I',boot,8,len(kernel))
        struct.pack_into('<I',boot,40,4)
        self.assertEqual(s.unpack_image(bytes(boot)+kernel),data)
        with self.assertRaises(ValueError):
            s.unpack_image(bytes(boot))
        with patch.object(s,'extract_btf',return_value=([], 'wrong')):
            with self.assertRaisesRegex(ValueError,'BTF fingerprint'):
                s.inspect(data)
            result=s.inspect(data,diagnostic=True)
            self.assertFalse(result['stock_btf_match'])
            self.assertFalse(result['flash_allowed'])
