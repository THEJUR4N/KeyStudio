import unittest
from unittest.mock import Mock
import ambient as A
import radio_spectrum as S
from layout_x66 import KEY_MAP

class AmbientTests(unittest.TestCase):
    def test_uniform(self):
        self.assertEqual(A.palette([(12,34,56)]*(A.W*A.H),False),dict.fromkeys(KEY_MAP,'#0C2238'))
    def test_spatial_mapping(self):
        pixels=[(255,0,0) if x<A.W//2 else (0,0,255) for y in range(A.H) for x in range(A.W)]
        p=A.palette(pixels,False)
        self.assertEqual(p['Esc'],'#FF0000');self.assertEqual(p['PgDn'],'#0000FF')
        self.assertEqual(set(p),set(KEY_MAP))
    def test_bad_size(self):
        with self.assertRaises(ValueError):A.palette([])

class SpectrumTests(unittest.TestCase):
    def test_packet(self):
        p=S.packet(list(range(6))*2+[0]*4)
        self.assertEqual(len(p),32);self.assertEqual(p[:6],bytes([11,28,0,2,0,100]));self.assertEqual(p[22:31],bytes(9));self.assertEqual(p[-1],sum(p[:-1])&255)
    def test_limits(self):
        for levels in ([0]*15,[7]*16,[-1]*16,[True]*16):
            with self.assertRaises(ValueError):S.packet(levels)
        with self.assertRaises(ValueError):S.packet([0]*16,foreground=99)
    def test_all_native_palette_combinations(self):
        for f in S.RHYTHMS.values():
            for b in S.BACKGROUNDS.values():
                for brightness in (0,37,100):
                    p=S.packet([3]*16,f,b,brightness)
                    self.assertEqual(p[:6],bytes([11,28,0,f,b,brightness]))
                    self.assertEqual(p[-1],sum(p[:-1])&255)
    def test_invalid_settings(self):
        for invalid in ({'foreground':0},{'background':12},{'brightness':101},{'amplitude':-1},{'amplitude':True}):
            with self.assertRaises(ValueError):S.validate_settings(invalid)
    def test_amplitude(self):
        self.assertEqual(S.scale_levels([3]*16,0),[0]*16)
        self.assertEqual(S.scale_levels([3]*16,60),[2]*16)
        self.assertEqual(S.scale_levels([3]*16,100),[3]*16)
    def test_zero_background_forces_off(self):
        self.assertEqual(S.effective_settings(dict(S.DEFAULTS,background=8,brightness=0))['background'],0)
        self.assertEqual(S.effective_settings(dict(S.DEFAULTS,background=8,brightness=1))['background'],8)
    def test_amplitude_linear_and_monotonic(self):
        self.assertEqual(S.scale_levels([6]*16,1),[0]*16)
        self.assertEqual(S.scale_levels([6]*16,50),[3]*16)
        self.assertEqual(S.scale_levels([6]*16,100),[6]*16)
        self.assertEqual(sorted(S.scale_levels([6],a)[0] for a in range(101)),[S.scale_levels([6],a)[0] for a in range(101)])
    def test_hot_zero_confirmed_even_if_quantized_levels_unchanged(self):
        from unittest.mock import patch
        radio=Mock();radio.transmit.side_effect=lambda p:S.checksum(p[:3]+bytes(28))
        t=[0.];acks=[]
        def cfg():return dict(S.DEFAULTS,background=8,brightness=100 if t[0]<.2 else 0,amplitude=0)
        with patch.object(S.time,'monotonic',lambda:t[0]),patch.object(S.time,'sleep',lambda dt:t.__setitem__(0,t[0]+dt)):
            S.stream(radio,'wave',lambda:False,limit=.5,settings_provider=cfg,on_applied=lambda c,f,n:acks.append((c,f)))
        self.assertEqual([c.args[0][4:6] for c in radio.transmit.call_args_list],[bytes((8,100)),bytes((0,0))])
        self.assertEqual(acks[-1][0]['brightness'],0)
        self.assertEqual(acks[-1][1][0],(0,)*16)
    def test_settings_round_trip(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'settings.json';data={'foreground':3,'background':7,'brightness':20,'amplitude':80}
            S.save_settings(data,path);self.assertEqual(S.load_settings(path),data)
    def test_send_new_palette(self):
        radio=Mock();radio.transmit.side_effect=lambda p:S.checksum(p[:3]+bytes(28))
        S.send(radio,[2]*16,3,8,22)
        self.assertEqual(radio.transmit.call_args.args[0][:6],bytes([11,28,0,3,8,22]))
    def test_live_setting_change(self):
        from unittest.mock import patch
        radio=Mock();radio.transmit.side_effect=lambda p:S.checksum(p[:3]+bytes(28))
        t=[0.];n=[0]
        def cfg():
            n[0]+=1;return dict(S.DEFAULTS,foreground=2 if n[0]==1 else 3)
        with patch.object(S.time,'monotonic',lambda:t[0]),patch.object(S.time,'sleep',lambda dt:t.__setitem__(0,t[0]+dt)),patch.object(S,'wave',lambda _: [2]*16):
            self.assertEqual(S.stream(radio,'wave',lambda:False,limit=.7,settings_provider=cfg),2)
        self.assertEqual([c.args[0][3] for c in radio.transmit.call_args_list],[2,3])
    def test_wave(self):
        for t in range(30):self.assertTrue(all(0<=x<=6 for x in S.wave(t/10)))
        self.assertNotEqual(S.wave(0),S.wave(.5))
    def test_sine_spectrum(self):
        import numpy as np
        obj=S.AudioBands.__new__(S.AudioBands);obj.np=np;obj.smooth=np.zeros(S.COLS);obj.gain=.02
        ts=np.arange(2048)/48000;wave=np.sin(2*np.pi*1000*ts)*12000
        levels=obj.spectrum(wave[:,None],48000)
        self.assertGreater(max(levels),2);self.assertLess(sum(levels),40)
        for _ in range(15):levels=obj.spectrum(np.zeros((2048,1)),48000)
        self.assertEqual(levels,[0]*S.COLS)
    def test_stream_stops(self):
        radio=Mock();radio.transmit.side_effect=lambda p:S.checksum(p[:3]+bytes(28))
        self.assertEqual(S.stream(radio,'wave',lambda:True),0);radio.transmit.assert_not_called()

if __name__=='__main__':unittest.main()
