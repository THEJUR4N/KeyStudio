import unittest
from unittest.mock import Mock,patch
import troubleshoot as T

class TroubleshootTests(unittest.TestCase):
    def run_case(self,channels,dev=None,vendor=None,closer=None,dependency=None,active=False):
        factory=Mock()
        factory.return_value.__enter__=Mock(return_value=dev)
        factory.return_value.__exit__=Mock(return_value=None)
        with patch('troubleshoot.H.rgb_channels',return_value=[(n,{}) for n in channels]):
            result=T.solve(scan=lambda:{'devices':[]},vendor=vendor or (lambda:False),closer=closer or Mock(),
                           dependency=dependency or (lambda:False),factory=factory,background=lambda:active)
        return result,factory
    def test_closes_verified_driver_then_usb(self):
        state=[True]
        def close():state[0]=False
        dev=Mock(connection='USB-C',radio=None)
        r,f=self.run_case(['USB-C RGB'],dev,vendor=lambda:state[0],closer=close)
        self.assertTrue(r['ready']);self.assertEqual(r['connection'],'USB-C')
        dev.request.assert_called_once_with(2,allow_busy=True)
        self.assertFalse(state[0])
    def test_unresolved_driver_never_touches_hid(self):
        closer=Mock(side_effect=RuntimeError('Acceso denegado'))
        r,f=self.run_case(['USB-C RGB'],vendor=lambda:True,closer=closer)
        self.assertFalse(r['ready']);self.assertTrue(r['steps']);f.assert_not_called()
    def test_radio_battery_not_write(self):
        dev=Mock(connection='2.4 GHz');dev.radio.battery.return_value=85
        r,f=self.run_case(['2.4 GHz canal 33 B'],dev)
        self.assertTrue(r['ready']);self.assertEqual(r['connection'],'2.4 GHz')
        dev.radio.battery.assert_called_once();dev.set_custom.assert_not_called()
    def test_no_device_manual(self):
        r,f=self.run_case([])
        self.assertFalse(r['ready']);self.assertTrue(r['steps']);f.assert_not_called()
    def test_active_motor_never_opens_second_channel(self):
        r,f=self.run_case(['USB-C RGB'],active=True)
        self.assertTrue(r['ready']);self.assertTrue(r['active']);f.assert_not_called()
    def test_dependency_failure_manual(self):
        r,f=self.run_case(['USB-C RGB'],dependency=Mock(side_effect=RuntimeError('pip fallo')))
        self.assertFalse(r['ready']);self.assertIn('hidapi',r['steps'][1]);f.assert_not_called()
    def test_usb_failure_manual(self):
        dev=Mock(connection='USB-C',radio=None);dev.request.side_effect=OSError('sin ACK')
        r,f=self.run_case(['USB-C RGB'],dev)
        self.assertFalse(r['ready']);self.assertIn('sin ACK',r['notes']);self.assertTrue(r['steps'])

if __name__=='__main__':unittest.main()

