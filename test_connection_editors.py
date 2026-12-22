import unittest
import engine as E
from KeyStudio import radio_profile

class ConnectionEditorTests(unittest.TestCase):
    def test_radio_draft_preserves_original(self):
        original=E.new_profile()
        original['mode']='Cometa'
        original['keys']['W']=E.rule('#123456','#ABCDEF','Pulso')
        original['animation_palette']=['#112233']
        radio=radio_profile(original)
        self.assertEqual(radio['mode'],'Personalizado')
        self.assertEqual(radio['keys']['W']['color'],'#123456')
        self.assertEqual(radio['keys']['W']['effect'],'Fijo')
        self.assertFalse(radio['animation_palette'])
        self.assertEqual(original['keys']['W']['effect'],'Pulso')
        self.assertEqual(original['animation_palette'],['#112233'])

    def test_radio_native_and_off(self):
        p=E.new_profile()
        p['mode']='X66: Scrolling'
        p['keys']['W']=E.rule('#000000','#FFFFFF','Apagado')
        result=radio_profile(p)
        self.assertEqual(result['mode'],'X66: Scrolling')
        self.assertEqual(result['keys']['W']['effect'],'Apagado')
