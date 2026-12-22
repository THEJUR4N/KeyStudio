import unittest
import engine as E
import x66_rgb as X
from KeyStudio import integrated_profile, STATIC_SWATCHES
class IntegratedStyleTests(unittest.TestCase):
    def test_captured_defaults(self):
        p=E.new_profile()
        p['animation_palette']=['#ABCDEF']
        for n,mode in enumerate(E.OFFICIAL_MODES):
            out=integrated_profile(p,mode)
            h=X.NATIVE_HEADERS[n]
            self.assertEqual(out['global_color'],'#'+h[1:4].hex().upper())
            self.assertEqual(out['brightness'],h[9])
            self.assertEqual(out['speed'],max(1,h[10]))
            self.assertEqual(out['colorful'],bool(h[8]))
            self.assertFalse(out['animation_palette'])
            self.assertEqual(out['mode'],mode)
        self.assertEqual(p['animation_palette'],['#ABCDEF'])
    def test_static_choices_preview(self):
        for name,c in STATIC_SWATCHES:
            p=integrated_profile(E.new_profile(),'X66: Static')
            p['global_color']=c
            self.assertEqual(set(E.frame(p,0).values()),{c})
