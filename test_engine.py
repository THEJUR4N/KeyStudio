import json
import tempfile
import unittest
from pathlib import Path
import engine as E
import hid_probe as H

class EngineTests(unittest.TestCase):
    def test_base_colors_preserve_animated_profile(self):
        p=E.new_profile()
        p['keys']['W']=E.rule('#FF0000',effect='RT fabricante 4')
        p['keys']['A']=E.rule('#00FF00',effect='Apagado')
        import copy
        original=copy.deepcopy(p)
        self.assertEqual(E.base_colors(p)['W'],'#FF0000')
        self.assertEqual(E.base_colors(p)['A'],'#000000')
        self.assertEqual(p,original)
        p['brightness']=1
        self.assertEqual(E.base_colors(p)['W'],'#330000')
    def test_layout(self):
        self.assertEqual(len(E.KEYS),66)
        self.assertEqual(len(set(E.KEYS)),66)
        self.assertTrue(all(sum(w for _,w in r)<=16 for r in E.ROWS))
    def test_roundtrip(self):
        p=E.new_profile('Prueba')
        E.preset(p,'Nebulosa')
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/'design.json'
            E.write_json(f,p)
            self.assertEqual(E.validate_profile(E.read_json(f)),p)
    def test_per_key(self):
        p=E.new_profile()
        p['keys']['W']=E.rule('#FF0000','#0000FF','Transición',2)
        p['keys']['A']=E.rule('#00FF00')
        first=E.frame(p,0)
        second=E.frame(p,.5)
        self.assertEqual(first['W'],'#FF0000')
        self.assertNotEqual(first['W'],second['W'])
        self.assertEqual(first['A'],second['A'])
        self.assertEqual(first['A'],'#00FF00')
    def test_brightness(self):
        p=E.new_profile()
        p['brightness']=0
        for mode in E.MODES:
            p['mode']=mode
            self.assertEqual(set(E.frame(p,.8).values()),{'#000000'})
    def test_all_modes_effects(self):
        p=E.new_profile()
        for fx in E.EFFECTS:
            p['keys']['A']=E.rule(effect=fx)
            for mode in E.MODES:
                p['mode']=mode
                f=E.frame(p,.85)
                self.assertEqual(set(f),set(E.KEYS))
                self.assertTrue(all(E.HEX.fullmatch(c) for c in f.values()))
    def test_phase(self):
        p=E.new_profile()
        p['keys']['A']=E.rule('#FFFFFF','#000000','Respiración',3,0)
        p['keys']['B']=E.rule('#FFFFFF','#000000','Respiración',3,180)
        f=E.frame(p,0)
        self.assertNotEqual(f['A'],f['B'])
    def test_invalid(self):
        with self.assertRaises(ValueError): E.rule('invalid')
        with self.assertRaises(ValueError): E.validate_profile({'schema':2})
    def test_presets(self):
        for name in ['Aurora','Nebulosa','Gaming','Arcoíris']:
            p=E.new_profile()
            E.preset(p,name)
            self.assertEqual(E.validate_profile(p),p)

class ProbeTests(unittest.TestCase):
    def test_filter(self):
        for pid,connection in [('8006','USB-C'),('FEFE','Receptor 2.4 GHz')]:
            p=H.identify(f'\\\\?\\hid#vid_0c45&pid_{pid}&mi_02&col01#1234#guid')
            self.assertEqual(p['connection'],connection)
            self.assertEqual(p['interface'],'02')
            self.assertEqual(p['collection'],'01')
            self.assertNotIn('1234',json.dumps(p))
        self.assertIsNone(H.identify('hid#vid_045e&pid_02e0'))
        self.assertIsNone(H.identify('hid#vid_0c45&pid_80060'))
    def test_factory_xml(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            (p/'layouts').mkdir()
            (p/'config.xml').write_text('<config/>')
            (p/'layouts'/'rgb-keyboard.xml').write_text('<layout/>')
            (p/'DeviceDriver.exe').write_bytes(b'mock data')
            (p/'passwords.txt').write_text('NOT TO READ')
            r=H.official_evidence(p)
            self.assertTrue(r['found'])
            self.assertEqual(set(r['files']),{'config.xml','layouts/rgb-keyboard.xml'})
            self.assertNotIn('NOT TO READ',json.dumps(r))
            self.assertEqual(len(r['driver_sha256']),64)
    def test_report(self):
        r=H.report()
        self.assertEqual(r['report_schema'],1)
        self.assertIsInstance(r['hardware']['devices'],list)
        self.assertIn('official_driver',r)

if __name__=='__main__':unittest.main()

class OfficialModesTest(unittest.TestCase):
    def test_all_twenty_official_mode_previews(self):
        import engine
        p=engine.new_profile()
        self.assertEqual(len(engine.OFFICIAL_MODES),20)
        for mode in engine.OFFICIAL_MODES:
            p['mode']=mode
            self.assertEqual(engine.validate_profile(p)['mode'],mode)
            self.assertEqual(set(engine.frame(p,1.2)),set(engine.KEYS))

class ZoneGradientTest(unittest.TestCase):
    def test_complete_zones(self):
        import engine as e
        zones=[set(e.zone_keys(n)) for n in ('Izquierda','Centro','Derecha')]
        self.assertEqual([len(z) for z in zones],[22,23,21])
        self.assertEqual(set.union(*zones),set(e.KEYS))
    def test_gradient_uses_physical_positions(self):
        import engine as e
        p=e.new_profile();before=p['keys']['D'].copy();e.apply_gradient(p,['Q','W','E'],'#FF0000','#0000FF')
        self.assertEqual(p['keys']['Q']['color'],'#FF0000');self.assertEqual(p['keys']['E']['color'],'#0000FF');self.assertEqual(p['keys']['W']['color'],'#800080');self.assertEqual(p['keys']['D'],before)
