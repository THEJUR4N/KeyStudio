import unittest
from x66_rgb import command, lighting_packet, decode_pages, custom_pages, custom_mode_packet, native_packet, NATIVE_HEADERS
from layout_x66 import KEY_MAP

class RGBTransportTests(unittest.TestCase):
    def test_known_read_request(self):
        p=command(0xf5,9)
        self.assertEqual(len(p),65)
        self.assertEqual(p[:10],bytes.fromhex('00 04 F5 00 00 00 00 00 00 09'))
        with self.assertRaises(ValueError):command(0xf5,8)
    def test_captured_write_formats(self):
        for mode,rgb,speed in [(1,(255,0,0),3),(1,(0,255,0),3),(1,(0,0,255),3),(4,(255,128,0),5)]:
            p=lighting_packet(mode,rgb)
            self.assertEqual(p[:5],bytes([0,mode,*rgb]))
            self.assertEqual(p[10:12],bytes([5,speed]))
            self.assertEqual(p[15:17],bytes.fromhex('AA55'))
            self.assertEqual(len(p),65)
        with self.assertRaises(ValueError):lighting_packet(5,(0,0,255))
    def pages(self):
        return [b'\x00'+b''.join(bytes((i,10,20,30)) for i in range(page*16,page*16+16)) for page in range(9)]
    def test_led_decode(self):
        self.assertEqual(decode_pages(self.pages()),{k:'#0A141E' for k in KEY_MAP})
    def test_reject_malformed(self):
        with self.assertRaises(ValueError):decode_pages(self.pages()[:8])
        pages=self.pages()
        pages[1]=pages[0]
        with self.assertRaises(ValueError):decode_pages(pages)
    def test_custom_sparse(self):
        colors={k:(0,0,0) for k in KEY_MAP};colors['W']=(255,0,0)
        pages=custom_pages(colors);self.assertEqual(len(pages),9)
        raw=b''.join(p[1:] for p in pages)
        self.assertEqual(raw[39*4:39*4+4],bytes([39,255,0,0]))
        self.assertEqual({i for i in range(1,144) if raw[i*4]==i},{led for _,led,_ in KEY_MAP.values()})
        self.assertEqual(raw[-2:],b'\xaa\x55');self.assertEqual(custom_mode_packet()[1],0x80)
        with self.assertRaises(ValueError):custom_pages({'W':(0,0,0)})

    def test_twenty_native_modes(self):
        self.assertEqual(set(NATIVE_HEADERS),set(range(20)))
        for i in range(20):
            p=native_packet(i);self.assertEqual(len(p),65);self.assertEqual(p[1],i);self.assertEqual(p[15:17],b'\xaa\x55');self.assertEqual(p[17:],bytes(48))
        with self.assertRaises(ValueError):native_packet(20)
        with self.assertRaises(ValueError):native_packet(2,(1,2,3))

    def test_captured_parameters(self):
        p=native_packet(2,brightness=4,speed=3)
        self.assertEqual(p[10:12],bytes([4,3]))
        p=native_packet(10,(0,0,255),colorful=False,direction=2)
        self.assertEqual(p[1:17],bytes.fromhex('0a 00 00 ff 00 00 00 00 00 05 03 02 00 00 aa 55'))
        with self.assertRaises(ValueError):native_packet(2,brightness=6)
        with self.assertRaises(ValueError):native_packet(10,direction=1)
