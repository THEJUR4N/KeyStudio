import unittest
import capture_wireless as C
class WirelessCaptureTests(unittest.TestCase):
    def test_vendor_only_endpoints(self):
        cfg=bytes.fromhex('09 02 00 00 05 01 00 80 32 09 04 00 00 01 03 01 01 00 07 05 81 03 08 00 01 09 04 03 00 02 03 00 00 00 07 05 04 03 20 00 01 07 05 84 03 20 00 01 09 04 04 00 02 03 00 00 00 07 05 05 03 40 00 01 07 05 85 03 40 00 01')
        self.assertEqual(C.endpoint_map(cfg),{4:(3,32),132:(3,32),5:(4,64),133:(4,64)})
    def test_wrong_interface_size_rejected(self):
        self.assertEqual(C.endpoint_map(bytes.fromhex('09 02 00 00 05 01 00 80 32 09 04 03 00 01 03 00 00 00 07 05 84 03 08 00 01')), {})
if __name__=='__main__':unittest.main()
