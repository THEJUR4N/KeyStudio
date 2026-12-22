"""Read-only enumeration of this specific X66 VID/PID on Windows."""
import ctypes as c
import hashlib
import os
import re
import sys
from ctypes import wintypes as w
from pathlib import Path
from datetime import datetime, timezone

VID=0x0C45
PIDS={0x8006:'USB-C',0xFEFE:'Receptor 2.4 GHz'}
MATCH=re.compile(r'vid_0c45&pid_(8006|fefe)(?:&|#|$)',re.I)

class GUID(c.Structure):
    _fields_=[('Data1',c.c_uint32),('Data2',c.c_uint16),('Data3',c.c_uint16),('Data4',c.c_ubyte*8)]
class INTERFACE(c.Structure):
    _fields_=[('cbSize',w.DWORD),('InterfaceClassGuid',GUID),('Flags',w.DWORD),('Reserved',c.c_size_t)]
class ATTR(c.Structure):
    _fields_=[('Size',w.ULONG),('VendorID',w.USHORT),('ProductID',w.USHORT),('VersionNumber',w.USHORT)]
class CAPS(c.Structure):
    _fields_=[('Usage',w.USHORT),('UsagePage',w.USHORT),('InputReportByteLength',w.USHORT),
              ('OutputReportByteLength',w.USHORT),('FeatureReportByteLength',w.USHORT),('Reserved',w.USHORT*17),
              ('NumberLinkCollectionNodes',w.USHORT),
              ('NumberInputButtonCaps',w.USHORT),('NumberInputValueCaps',w.USHORT),('NumberInputDataIndices',w.USHORT),
              ('NumberOutputButtonCaps',w.USHORT),('NumberOutputValueCaps',w.USHORT),('NumberOutputDataIndices',w.USHORT),
              ('NumberFeatureButtonCaps',w.USHORT),('NumberFeatureValueCaps',w.USHORT),('NumberFeatureDataIndices',w.USHORT)]

def bind(dll,name,restype,args):
    fn=getattr(dll,name)
    fn.restype=restype
    fn.argtypes=args
    return fn

def identify(path):
    m=MATCH.search(path)
    if not m: return None
    pid=int(m.group(1),16)
    mi=re.search(r'&mi_([0-9a-f]{2})',path,re.I)
    col=re.search(r'&col([0-9a-f]{2})',path,re.I)
    return {'vid':'0C45','pid':f'{pid:04X}','connection':PIDS[pid],
            'interface':mi.group(1).upper() if mi else None,
            'collection':col.group(1).upper() if col else None}

def enumerate_x66():
    if sys.platform!='win32':
        return {'platform':sys.platform,'devices':[],'error':'La detección HID solo está disponible en Windows.'}
    hid=c.WinDLL('hid.dll',use_last_error=True)
    setup=c.WinDLL('setupapi.dll',use_last_error=True)
    kernel=c.WinDLL('kernel32.dll',use_last_error=True)
    H=w.HANDLE; D=w.DWORD; P=c.c_void_p; B=w.BOOL
    getguid=bind(hid,'HidD_GetHidGuid',None,[c.POINTER(GUID)])
    getlist=bind(setup,'SetupDiGetClassDevsW',H,[c.POINTER(GUID),w.LPCWSTR,H,D])
    enum=bind(setup,'SetupDiEnumDeviceInterfaces',B,[H,P,c.POINTER(GUID),D,c.POINTER(INTERFACE)])
    detail=bind(setup,'SetupDiGetDeviceInterfaceDetailW',B,[H,c.POINTER(INTERFACE),P,D,c.POINTER(D),P])
    destroy=bind(setup,'SetupDiDestroyDeviceInfoList',B,[H])
    openfile=bind(kernel,'CreateFileW',H,[w.LPCWSTR,D,D,P,D,D,H])
    close=bind(kernel,'CloseHandle',B,[H])
    attrs=bind(hid,'HidD_GetAttributes',c.c_ubyte,[H,c.POINTER(ATTR)])
    preparsed=bind(hid,'HidD_GetPreparsedData',c.c_ubyte,[H,c.POINTER(P)])
    free=bind(hid,'HidD_FreePreparsedData',c.c_ubyte,[P])
    getcaps=bind(hid,'HidP_GetCaps',c.c_long,[P,c.POINTER(CAPS)])
    product=bind(hid,'HidD_GetProductString',c.c_ubyte,[H,P,w.ULONG])
    invalid=c.c_void_p(-1).value
    guid=GUID(); getguid(c.byref(guid))
    devs=getlist(c.byref(guid),None,None,0x12) # PRESENT | DEVICEINTERFACE
    if devs==invalid or not devs: raise c.WinError(c.get_last_error())
    result=[]
    try:
        n=0
        while True:
            si=INTERFACE(); si.cbSize=c.sizeof(si)
            if not enum(devs,None,c.byref(guid),n,c.byref(si)):
                err=c.get_last_error()
                if err==259: break
                raise c.WinError(err)
            n+=1
            length=D()
            detail(devs,c.byref(si),None,0,c.byref(length),None)
            if not 6<=length.value<=65536: continue
            buf=c.create_string_buffer(length.value)
            c.cast(buf,c.POINTER(D))[0]=8 if c.sizeof(P)==8 else 6
            if not detail(devs,c.byref(si),buf,length.value,None,None): continue
            path=c.wstring_at(c.addressof(buf)+4)
            item=identify(path)
            if not item: continue
            result.append(item)
            # Zero requested access: descriptor queries only, no read/write access.
            handle=openfile(path,0,3,None,3,0,None)
            if not handle or handle==invalid:
                item['error']='No se pudo abrir para consultar metadatos: '+str(c.get_last_error())
                continue
            try:
                at=ATTR(); at.Size=c.sizeof(at)
                if attrs(handle,c.byref(at)):
                    item.update({'descriptor_vid':f'{at.VendorID:04X}','descriptor_pid':f'{at.ProductID:04X}',
                                 'device_version_bcd':f'{at.VersionNumber:04X}'})
                    if at.VendorID!=VID or at.ProductID not in PIDS:
                        item['error']='El descriptor no coincide con el identificador esperado'
                        continue
                pbuf=c.create_unicode_buffer(127)
                if product(handle,pbuf,c.sizeof(pbuf)): item['product']=pbuf.value
                pp=P()
                if preparsed(handle,c.byref(pp)):
                    try:
                        cap=CAPS()
                        if (getcaps(pp,c.byref(cap)) & 0xffffffff)==0x00110000:
                            item.update({'usage_page':f'{cap.UsagePage:04X}','usage':f'{cap.Usage:04X}',
                                         'input_bytes':cap.InputReportByteLength,'output_bytes':cap.OutputReportByteLength,
                                         'feature_bytes':cap.FeatureReportByteLength,'vendor_defined':cap.UsagePage>=0xFF00})
                        else: item['error']='HidP_GetCaps no devolvió éxito'
                    finally: free(pp)
                else: item['error']='No se obtuvieron capacidades HID'
            finally: close(handle)
    finally: destroy(devs)
    return {'platform':'Windows','devices':result,'error':None}

def rgb_channels(devices):
    """Descriptor-based channel selection, independent of hub/physical port."""
    identities={
        ('8006','0103','USB DEVICE','02','FF13','0001',65,65,65):'USB-C RGB',
        ('FEFE','0138','X66 2.4G','03','FF60','0061',33,33,0):'2.4 GHz canal 33 B',
        ('FEFE','0138','X66 2.4G','04','FF59','0061',65,65,0):'2.4 GHz canal 65 B',
    }
    keys=('descriptor_pid','device_version_bcd','product','interface','usage_page','usage','input_bytes','output_bytes','feature_bytes')
    return [(identities[signature],d) for d in devices
            if d.get('descriptor_vid')=='0C45' and (signature:=tuple(d.get(k) for k in keys)) in identities]

def safe_scan():
    try: return enumerate_x66()
    except Exception as exc: return {'platform':sys.platform,'devices':[],'error':str(exc)}

def official_evidence(explicit=None):
    """Only known config/layout files, never history, inputs, profiles, or serials."""
    roots=[]
    if explicit: roots.append(Path(explicit))
    home=Path.home()
    for key in ('ProgramFiles','ProgramFiles(x86)','LOCALAPPDATA'):
        if os.environ.get(key):
            base=Path(os.environ[key])
            roots += [base/'ATTACK SHARK X66 Driver',base/'ATTACKSHARK'/'X66']
    for root in roots:
        config=root/'config.xml'
        layout=root/'layouts'/'rgb-keyboard.xml'
        if config.is_file() and layout.is_file():
            out={'found':True,'files':{}}
            for path,label in [(config,'config.xml'),(layout,'layouts/rgb-keyboard.xml')]:
                if path.stat().st_size<=1_500_000:
                    data=path.read_bytes()
                    out['files'][label]={'sha256':hashlib.sha256(data).hexdigest(),
                                         'size_bytes':len(data)}
            exe=root/'DeviceDriver.exe'
            if exe.is_file() and exe.stat().st_size<=100_000_000:
                with exe.open('rb') as f:
                    h=hashlib.sha256()
                    for chunk in iter(lambda:f.read(65536),b''): h.update(chunk)
                out['driver_sha256']=h.hexdigest()
            return out
    return {'found':False,'files':{}}

def report(explicit=None):
    data=safe_scan()
    return {'report_schema':1,'generated_utc':datetime.now(timezone.utc).isoformat(),
            'hardware':data,'official_driver':official_evidence(explicit),
            'note':'Solo metadatos y archivos de configuración del fabricante. Sin informes HID enviados ni pulsaciones registradas.'}
