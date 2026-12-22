import unittest
from unittest.mock import Mock
import wireless_rgb as W
class WirelessTests(unittest.TestCase):
    def test_native_animation_radio_only(self):
        import KeyStudio as K
        from types import SimpleNamespace
        profile={'mode':'X66: Scrolling','animation_palette':[]}
        obj=SimpleNamespace(profile=profile,wireless_only=lambda:True)
        self.assertTrue(K.Studio.native_radio_animation(obj))
        profile['animation_palette']=['#FF0000']
        self.assertFalse(K.Studio.native_radio_animation(obj))
        profile['mode']='Personalizado'
        self.assertFalse(K.Studio.native_radio_animation(obj))
        profile['mode']='X66: Glittering'
        self.assertTrue(K.Studio.native_radio_animation(obj))
        obj.wireless_only=lambda:False
        self.assertFalse(K.Studio.native_radio_animation(obj))
    def test_captured_static(self):
        for rgb in ((255,0,0),(0,255,0),(0,0,255)):
            p=W.native_radio_packet(1,rgb,brightness=5)
            self.assertEqual(p[:7],bytes((5,16,0,1,*rgb)))
            self.assertEqual(p[-1],0x1c)
            self.assertEqual(len(p),32)
    def test_identification(self):
        d=Mock();d.write.return_value=33
        d.read.return_value=list(bytes.fromhex('02 00 00 40 00 30 00 45 0C 06 80 03 01 FF FF 01 00 33 01 00 00 00 00 00 00 00 00 00 00 00 00 80'))
        self.assertTrue(W.Radio(d).identify())
        d.write.assert_called_once_with(bytes(1)+W.query_packet())
        d.read.return_value=[]
        with self.assertRaises(OSError):W.Radio(d).identify()
    def test_ack(self):
        d=Mock();d.write.return_value=33
        d.read.return_value=list(W.checksum(bytes([5,16,0])+bytes(28)))
        self.assertTrue(W.Radio(d).set_native(1,(0,255,0),brightness=5))
    def test_delayed_ack_and_stale_report(self):
        d=Mock();d.write.return_value=33
        ack=W.checksum(bytes([5,16,0])+bytes(28))
        stale=W.checksum(bytes([0x14,28,3])+bytes(28))
        d.read.side_effect=[[],list(stale),[0]*12,list(ack[:-1]+bytes([ack[-1]^1])),list(bytes(1)+ack)]
        self.assertTrue(W.Radio(d).set_native(1,(0,255,0),brightness=5))
        self.assertEqual(d.write.call_count,1)
        self.assertEqual(d.read.call_count,5)
    def test_missing_ack_never_rewrites(self):
        d=Mock();d.write.return_value=33;d.read.return_value=[]
        with self.assertRaisesRegex(OSError,'modo RGB; sin respuesta: 5'):
            W.Radio(d).set_native(1,(0,255,0),brightness=5)
        self.assertEqual(d.write.call_count,1)
    def test_only_identity_retried(self):
        d=Mock();d.write.return_value=33
        identity=bytes.fromhex('02 00 00 40 00 30 00 45 0C 06 80 03 01 FF FF 01 00 33 01 00 00 00 00 00 00 00 00 00 00 00 00 80')
        d.read.side_effect=[[]]*5+[list(identity)]
        self.assertTrue(W.Radio(d).identify())
        self.assertEqual(d.write.call_count,2)
    def test_no_unverified_modes(self):
        for m in (0,3,4,7,19):
            with self.assertRaises(ValueError):W.native_radio_packet(m)
        with self.assertRaises(ValueError):W.native_radio_packet(1,(255,0,0),brightness=3)
    def test_known_rgb_battery_query(self):
        d=Mock();d.write.return_value=33
        d.read.return_value=list(W.checksum(bytes([0x20,1,0,85])+bytes(27)))
        self.assertEqual(W.Radio(d).battery(),85)
        d.write.assert_called_once_with(bytes(1)+W.checksum(bytes([0x20,1])+bytes(29)))
    def test_experimental_native_uses_only_known_rgb_envelope(self):
        import x66_rgb as X
        for m in range(20):
            p=W.native_radio_packet(m,allow_experimental=True)
            self.assertEqual(p[:3],bytes([5,16,0]))
            self.assertEqual(p[3:19],X.native_packet(m)[1:17])
        with self.assertRaises(ValueError):W.native_radio_packet(128,allow_experimental=True)
if __name__=='__main__':unittest.main()
