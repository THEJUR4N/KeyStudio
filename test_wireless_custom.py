import unittest
import wireless_rgb as W
import x66_rgb as X
from unittest.mock import Mock
class WirelessCustomTests(unittest.TestCase):
    def test_table_layout(self):
        colors={key:(i,255-i,100) for i,key in enumerate(X.KEY_MAP)}
        packets=W.custom_radio_packets(colors)
        self.assertEqual(len(packets),22)
        self.assertEqual(packets[0].hex(),'0510008000000000000000000500000000aa5500000000000000000000000099')
        self.assertEqual(b''.join(p[3:3+p[1]] for p in packets[1:]),b''.join(p[1:] for p in X.custom_pages(colors)))
        self.assertEqual(packets[-1][:3],bytes([0x14,16,20]))
    def test_failure_stops_table(self):
        d=Mock();r=W.Radio(d)
        r.transmit=Mock(side_effect=[W.checksum(bytes([5,16,0])+bytes(28)),bytes(32)])
        with self.assertRaises(OSError):r.set_custom({k:(0,0,0) for k in X.KEY_MAP})
        self.assertEqual(r.transmit.call_count,2)
if __name__=='__main__':unittest.main()
