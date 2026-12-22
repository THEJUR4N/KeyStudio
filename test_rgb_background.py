import unittest
from unittest.mock import Mock
import engine as E
import x66_rgb as X
import KeyStudio_RGB as B

class StreamTests(unittest.TestCase):
    def test_packets_and_sequence(self):
        colors={k:(i,1,2) for i,k in enumerate(X.KEY_MAP)}
        pages=X.live_pages(colors)
        self.assertEqual(len(pages),8)
        data=b"".join(x[1:] for x in pages)
        self.assertEqual(data[:264],b"".join(bytes((led,*colors[k])) for k,(_,led,_) in X.KEY_MAP.items()))
        self.assertEqual(data[264:],bytes(248))
        dev=X.X66(Mock());dev.request=Mock();dev.send=Mock()
        dev.send_live_frame(colors)
        self.assertEqual([c.args for c in dev.request.call_args_list],[(2,),(0x20,8)])
        self.assertTrue(dev.request.call_args_list[0].kwargs['allow_busy'])
        self.assertEqual([c.args[0] for c in dev.send.call_args_list],pages)
        self.assertEqual(X.command(0x20,8)[9],8)
        with self.assertRaises(ValueError):X.live_pages({})
    def test_static_deduplicated(self):
        dev=Mock();p=E.new_profile();clock=[0.]
        n=B.stream(dev,p,lambda:False,clock=lambda:clock[0],sleep=lambda s:clock.__setitem__(0,clock[0]+s),limit=1)
        self.assertEqual(n,1)
    def test_dynamic_bound(self):
        dev=Mock();p=E.new_profile();p['mode']='Ciclo RGB';clock=[0.]
        n=B.stream(dev,p,lambda:False,clock=lambda:clock[0],sleep=lambda s:clock.__setitem__(0,clock[0]+s),limit=1)
        self.assertGreaterEqual(n,10);self.assertLessEqual(n,15)
    def test_error_stops(self):
        dev=Mock();dev.send_live_frame.side_effect=OSError('no ACK')
        with self.assertRaises(OSError):B.stream(dev,E.new_profile(),lambda:False)
        self.assertEqual(dev.send_live_frame.call_count,1)

if __name__=='__main__':unittest.main()
