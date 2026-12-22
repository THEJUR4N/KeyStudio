import struct
import tempfile
import unittest
from pathlib import Path
import capture_rgb as C
from layout_x66 import KEY_MAP

def usb(irp,addr,stage,data,status=0,info=0,ep=0,typ=2):
    return struct.pack('<HQIHBHHBBI',28,irp,status,0,info,1,addr,ep,typ,len(data))+bytes([stage])+data

def setup(bm,req,val,idx,n):return struct.pack('<BBHHH',bm,req,val,idx,n)
def desc(vid,pid):
    return bytes([18,1,0,2,0,0,0,64])+struct.pack('<HHH',vid,pid,0x0103)+bytes([1,2,3,1])

def packets():
    payload=bytes(range(64));reply=b'\x04\x18\x00\x01'+bytes(60)
    return [
      usb(1,7,0,setup(0x80,6,0x100,0,18)),
      usb(1,7,3,desc(0x0c45,0x8006),info=1,ep=0x80),
      usb(2,7,0,setup(0x21,9,0x0300,2,64)+payload),
      usb(3,7,0,setup(0xa1,1,0x0300,2,64),ep=0x80),
      usb(3,7,3,reply,info=1,ep=0x80),
      usb(4,7,0,setup(0x21,9,0x0300,0,64)+b'SECRET'+bytes(58)),
      usb(5,8,0,setup(0x80,6,0x100,0,18)),
      usb(5,8,3,desc(0x1234,0x5678),info=1,ep=0x80),
      usb(6,8,0,setup(0x21,9,0x0300,2,64)+b'SECRET'+bytes(58)),
      usb(7,7,0,b'SECRET'+bytes(58),typ=1,ep=0x81),
      usb(8,7,0,setup(0x21,9,0x0200,2,64)+b'SECRET'+bytes(58)),
    ]

def pcap(ps):
    out=struct.pack('<IHHIIII',0xa1b2c3d4,2,4,0,0,65535,249)
    for i,p in enumerate(ps):
        out+=struct.pack('<IIII',100,i*1000,len(p),len(p))+p
    return out

def block(t,b):
    b+=bytes((-len(b))%4)
    return struct.pack('<II',t,len(b)+12)+b+struct.pack('<I',len(b)+12)

def pcapng(ps):
    out=block(0x0a0d0d0a,struct.pack('<IHHq',0x1a2b3c4d,1,0,-1))
    out+=block(1,struct.pack('<HHI',249,0,65535))
    for i,p in enumerate(ps):
        out+=block(6,struct.pack('<IIIII',0,0,100000+i*1000,len(p),len(p))+p)
    return out

class CaptureTests(unittest.TestCase):
    def run_extract(self,raw):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'test.pcap'
            p.write_bytes(raw)
            return C.extract(p)
    def test_pcap(self):
        r=self.run_extract(pcap(packets()))
        self.assertEqual(r['report_count'],2)
        self.assertEqual([x['direction'] for x in r['reports']],['SET','GET'])
        self.assertEqual(r['identity']['bcd_device'],'0103')
        self.assertEqual(r['reports'][0]['data'],bytes(range(64)).hex(' ').upper())
    def test_pcapng(self):
        r=self.run_extract(pcapng(packets()))
        self.assertEqual(r['report_count'],2)
        self.assertEqual(r['reports'][0]['t_ms'],0)
        self.assertEqual(r['reports'][1]['t_ms'],2)
    def test_missing_descriptor(self):
        with self.assertRaisesRegex(ValueError,'descriptor USB'):
            self.run_extract(pcap(packets()[2:5]))
    def test_legacy(self):
        ps=packets()[:2]+[usb(99,7,0,setup(0x21,9,0x0300,2,64)),usb(99,7,1,bytes([0xA5])*64)]
        self.assertEqual(self.run_extract(pcap(ps))['reports'][0]['data'],('A5 '*63)+'A5')
    def test_multi_match(self):
        ps=packets()+[usb(99,9,0,setup(0x80,6,0x100,0,18)),usb(99,9,3,desc(0x0c45,0x8006))]
        with self.assertRaisesRegex(ValueError,'Más de una dirección'):self.run_extract(pcap(ps))
    def test_truncated(self):
        with self.assertRaises(ValueError):self.run_extract(pcap(packets())[:-5])
    def test_layout_ids(self):
        self.assertEqual(len(KEY_MAP),66)
        self.assertEqual(len(set(v[1] for v in KEY_MAP.values())),66)
        self.assertEqual(KEY_MAP['W'][1],39)
        self.assertEqual(KEY_MAP['Space'][1],94)
        self.assertEqual(KEY_MAP['→'][1],102)

if __name__=='__main__':unittest.main()
