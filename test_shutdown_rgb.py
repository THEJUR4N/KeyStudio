import unittest,tempfile
from pathlib import Path
from unittest.mock import patch,Mock
import shutdown_rgb as S
import engine as E

class ShutdownTests(unittest.TestCase):
    def test_pending_and_previous_profile(self):
        with tempfile.TemporaryDirectory() as d,patch.object(S,'STATE',Path(d)/'restore.json'):
            p=E.new_profile('Last saved');S.remember(p);self.assertIsNone(S.restoration_choice(p)[0]);S.mark_pending()
            chosen,source=S.restoration_choice(E.new_profile('Editor'))
            self.assertEqual(chosen['name'],'Last saved');self.assertIn('confirmado',source);S.clear_pending();self.assertIsNone(S.restoration_choice(p)[0])
    def test_official_left_alone(self):
        with patch.object(S,'stop_all') as stop,patch.object(S.X,'vendor_running',return_value=True),patch.object(S,'restore') as restore,patch.object(S,'clear_pending'):
            self.assertIn('oficial',S.full_shutdown(E.new_profile()));stop.assert_called_once();restore.assert_not_called()
    def test_restore_saved(self):
        p=E.new_profile()
        with patch.object(S,'stop_all'),patch.object(S.X,'vendor_running',return_value=False),patch.object(S,'restore') as restore:
            self.assertIn('confirmó',S.full_shutdown(p));restore.assert_called_once_with(p)
    def test_no_temporary_effect_no_hardware_write(self):
        with patch.object(S,'stop_all'),patch.object(S.X,'vendor_running',return_value=False),patch.object(S,'restore') as restore:
            S.full_shutdown(None);restore.assert_not_called()
    def test_no_unknown_processes(self):
        import psutil
        own=Mock();own.pid=1234;own.info={'cmdline':['pythonw.exe',str(S.ROOT/'KeyStudio_RGB.py'),'--worker','a'*32]}
        other=Mock();other.pid=5678;other.info={'cmdline':['pythonw.exe',str(S.ROOT/'something_else.py')]}
        with patch.object(psutil,'process_iter',return_value=[own,other]):
            self.assertEqual(S.owned_processes(),[(own,'worker','a'*32)])

if __name__=='__main__':unittest.main()
