import unittest
import hid_probe as H
class DiscoveryTests(unittest.TestCase):
    def test_exact_channels_independent_of_port(self):
        wire=dict(descriptor_vid='0C45',descriptor_pid='8006',device_version_bcd='0103',product='USB DEVICE',interface='02',usage_page='FF13',usage='0001',input_bytes=65,output_bytes=65,feature_bytes=65)
        radio=dict(descriptor_vid='0C45',descriptor_pid='FEFE',device_version_bcd='0138',product='X66 2.4G',interface='03',usage_page='FF60',usage='0061',input_bytes=33,output_bytes=33,feature_bytes=0)
        radio65=dict(radio,interface='04',usage_page='FF59',input_bytes=65,output_bytes=65)
        mouse=dict(radio,descriptor_vid='258A',descriptor_pid='0051',product='Wired Gaming Mouse')
        for path in ('USB(6)','USB(6)#USB(1)','USB(6)#USB(4)#USB(3)'):
            ds=[dict(wire,location=path),dict(radio,location=path),dict(radio65,location=path),mouse]
            self.assertEqual([n for n,d in H.rgb_channels(ds)],['USB-C RGB','2.4 GHz canal 33 B','2.4 GHz canal 65 B'])
    def test_unknown_revision_not_accepted(self):
        self.assertEqual(H.rgb_channels([{'descriptor_vid':'0C45','descriptor_pid':'FEFE'}]),[])
if __name__=='__main__':unittest.main()
