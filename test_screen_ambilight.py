import unittest
from unittest.mock import Mock
import screen_ambilight as S
import ambient as A
from layout_x66 import KEY_MAP

class FakeSource:
    def __init__(self,frames):self.frames=iter(frames);self.closed=False
    def __enter__(self):return self
    def __exit__(self,*_):self.closed=True
    def frame(self):return next(self.frames)

class ScreenTests(unittest.TestCase):
    def test_bgrx(self):
        self.assertEqual(S.bgrx_pixels(bytes([5,10,15,0])*(A.W*A.H))[0],(15,10,5))
        with self.assertRaises(ValueError):S.bgrx_pixels(b'')
    def test_corners(self):
        pixels=[((255,0,0) if y<A.H//2 else (0,255,0)) if x<A.W//2 else ((0,0,255) if y<A.H//2 else (255,255,0)) for y in range(A.H) for x in range(A.W)]
        c=A.palette(pixels,False)
        self.assertEqual(c['Esc'],'#FF0000');self.assertEqual(c['Backspace'],'#0000FF');self.assertEqual(c['Ctrl L'],'#00FF00');self.assertEqual(c['PgDn'],'#FFFF00');self.assertEqual(len(c),66)
    def test_frame_dedup_and_cleanup(self):
        p=dict.fromkeys(KEY_MAP,'#102030');q=dict.fromkeys(KEY_MAP,'#193BFE');src=FakeSource([p,p,q]);d=Mock();d.radio=None
        stops=iter([False,False,False,True]);n=S.stream(d,lambda:next(stops),sampler_factory=lambda:src,sleep=lambda _:None)
        self.assertEqual(n,2);self.assertTrue(src.closed);self.assertEqual(d.send_live_frame.call_args.args[0]['Esc'],(25,59,254))
    def test_radio_refused(self):
        d=Mock();d.radio=True;src=Mock()
        with self.assertRaises(RuntimeError):S.stream(d,lambda:False,sampler_factory=src)
        src.assert_not_called();d.send_live_frame.assert_not_called()
if __name__=='__main__':unittest.main()
