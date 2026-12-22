import sqlite3
from contextlib import closing
import tempfile
import unittest
from pathlib import Path
import official_profile as p

class OfficialProfileTest(unittest.TestCase):
    def test_exported_light_xml(self):
        from layout_x66 import KEY_MAP
        from xml.etree import ElementTree as ET
        folder=tempfile.TemporaryDirectory();self.addCleanup(folder.cleanup)
        path=Path(folder.name)/'export.xml'
        root=ET.Element('lightinfo')
        section=ET.SubElement(root,'customlight',name='Mi diseño',speed='15',brightness='15')
        keys=ET.SubElement(section,'keyinfo')
        for key,(code,_,_) in KEY_MAP.items():
            ET.SubElement(keys,'item',keycode=str(code),lightmode='10' if key=='W' else '4',rgbvalue='255' if key=='W' else '65280',type='1')
        ET.ElementTree(root).write(path,encoding='utf-8',xml_declaration=True)
        before=path.read_bytes();result=p.read_export(path)[0]
        self.assertEqual(result['name'],'Mi diseño')
        self.assertEqual(result['keys']['W']['color'],'#FF0000')
        self.assertEqual(result['keys']['A']['color'],'#00FF00')
        self.assertEqual(result['keys']['W']['vendor_rt']['export_type'],1)
        self.assertEqual(result['vendor_rt'],{'brightness':15,'speed':15})
        self.assertEqual(result['keys']['W']['effect'],'RT fabricante 10')
        self.assertEqual(path.read_bytes(),before)
        section.remove(keys);root.append(keys)
        ET.ElementTree(root).write(path,encoding='utf-8')
        self.assertEqual(p.read_export(path)[0],result)
        keys.remove(keys[0]);ET.ElementTree(root).write(path,encoding='utf-8')
        with self.assertRaisesRegex(ValueError,'65/66'):p.read_export(path)

    def test_export_reject_unrelated_and_doctype(self):
        folder=tempfile.TemporaryDirectory();self.addCleanup(folder.cleanup)
        path=Path(folder.name)/'export.xml'
        path.write_text('<profile><keyitems><item key_code="26"/></keyitems></profile>')
        with self.assertRaises(ValueError):p.read_export(path)
        path.write_text('<!DOCTYPE a [<!ENTITY x "bad">]><a>&x;</a>')
        with self.assertRaisesRegex(ValueError,'declaración'):p.read_export(path)
    def fixture(self, mode=1):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        path=Path(self.tmp.name)/'profile.db'
        db=sqlite3.connect(path)
        db.executescript("""
            CREATE TABLE t_profile_data(profile, name, status);
            CREATE TABLE t_config_data(profile, key, value);
            CREATE TABLE t_light_data(profile,mode,brightness,speed,direction,colorful,color_value,status);
            INSERT INTO t_profile_data VALUES(1,'Test',1);
            INSERT INTO t_light_data VALUES(2,0,0,0,0,0,0,1);
        """)
        db.execute("INSERT INTO t_light_data VALUES(1,?,5,3,0,0,33023,1)",(mode,))
        db.commit();db.close()
        return path

    def test_profile_read_does_not_write_and_is_scoped(self):
        path=self.fixture(); before=path.read_bytes()
        settings=p.read(path)
        self.assertEqual(settings['effect'],'Static')
        self.assertEqual(set(p.frame(settings,500).values()),{'#FF8000'})
        self.assertEqual(path.read_bytes(),before)

    def test_off(self):
        self.assertEqual(set(p.frame(p.read(self.fixture(0)),0).values()),{'#000000'})

    def test_animated(self):
        settings=p.read(self.fixture(4))
        self.assertEqual(len(p.frame(settings,.1)),66)
        self.assertNotEqual(p.frame(settings,.1),p.frame(settings,.3))

    def test_unknown_mode(self):
        with self.assertRaises(ValueError):
            p.read(self.fixture(20))

    def test_ambiguous_profiles(self):
        path=self.fixture()
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("INSERT INTO t_profile_data VALUES(2,'Also selected',1)")
        with self.assertRaisesRegex(ValueError,'nico perfil'):
            p.read(path)

    def test_missing_profile_is_not_created(self):
        path=self.fixture().parent/'missing.db'
        with self.assertRaises(FileNotFoundError):
            p.read(path)
        self.assertFalse(path.exists())

    def test_custom_mode_is_not_assumed(self):
        path=self.fixture()
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("INSERT INTO t_config_data VALUES(1,'userlight','1')")
        with self.assertRaisesRegex(ValueError,'personalizada'):
            p.read(path)

    def test_realtime_import_preserves_every_key(self):
        from layout_x66 import KEY_MAP
        import engine
        path=self.fixture()
        with closing(sqlite3.connect(path)) as db,db:
            db.executescript('CREATE TABLE t_customlight_data(customlight_id,brightness,speed); CREATE TABLE t_customrgb_data(customlight_id,keycode,rgbvalue,light_mode,colortype,light_type); INSERT INTO t_customlight_data VALUES(1,15,15);')
            db.executemany('INSERT INTO t_customrgb_data VALUES(1,?,?,?,?,?)',[(code,255,9,0,0) for code,_,_ in KEY_MAP.values()])
        before=path.read_bytes();profile=p.read_realtime(1,path)
        self.assertEqual(len(profile['keys']),66);self.assertEqual(profile['vendor_rt'],{'brightness':15,'speed':15})
        self.assertEqual(profile['keys']['W']['color'],'#FF0000');self.assertEqual(profile['keys']['W']['vendor_rt']['light_mode'],9);self.assertEqual(engine.validate_profile(profile),profile);self.assertEqual(path.read_bytes(),before)
