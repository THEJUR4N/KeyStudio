"""ATTACK SHARK X66 USB-C SONiX RGB transport; no keyboard input collection.
Protocol observed on VID 0C45 PID 8006 bcdDevice 0103 MI_02 FF13 / usage 1.
Only captured RGB operations are allowed; no firmware operations."""
import time
import subprocess
import sys
from layout_x66 import KEY_MAP

def command(op, count=0):
    allowed = {(0x02,0),(0xf5,9),(0x18,0),(0x13,1),(0xf0,0),(0x23,9),(0x20,8)}
    if (op,count) not in allowed:
        raise ValueError("Comando no validado.")
    p=bytearray(65);p[1]=4;p[2]=op;p[9]=count
    return bytes(p)

def lighting_packet(mode,rgb,brightness=5,speed=None):
    # Mode and timing combinations from real captures.
    expected={1:3,4:5}
    if mode not in expected or brightness!=5 or (speed is not None and speed!=expected[mode]):
        raise ValueError("Solo Fijo (5/3) y Glittering (5/5) validados para escritura.")
    if len(rgb)!=3 or any(type(c) is not int or not 0<=c<=255 for c in rgb):
        raise ValueError("RGB no válido.")
    p=bytearray(65);p[1]=mode;p[2:5]=bytes(rgb);p[10]=5;p[11]=expected[mode];p[15:17]=b'\xaa\x55'
    return bytes(p)

# Exact 16-byte native mode headers observed on this X66; remaining bytes are zero.
NATIVE_HEADERS = {
    0: bytes.fromhex("00 00 00 00 00 00 00 00 00 00 00 00 00 00 aa 55"),
    1: bytes.fromhex("01 ff 00 00 00 00 00 00 00 05 03 00 00 00 aa 55"),
    2: bytes.fromhex("02 ff 00 00 00 00 00 00 01 05 03 00 00 00 aa 55"),
    3: bytes.fromhex("03 ff 00 00 00 00 00 00 01 05 03 00 00 00 aa 55"),
    4: bytes.fromhex("04 ff 80 00 00 00 00 00 00 05 05 00 00 00 aa 55"),
    5: bytes.fromhex("05 ff 00 00 00 00 00 00 01 05 03 00 00 00 aa 55"),
    6: bytes.fromhex("06 ff 00 00 00 00 00 00 01 05 03 00 00 00 aa 55"),
    7: bytes.fromhex("07 ff 00 00 00 00 00 00 01 05 03 00 00 00 aa 55"),
    8: bytes.fromhex("08 ff 00 00 00 00 00 00 01 05 03 00 00 00 aa 55"),
    9: bytes.fromhex("09 ff 00 00 00 00 00 00 01 05 03 00 00 00 aa 55"),
    10: bytes.fromhex("0a ff 00 00 00 00 00 00 01 05 03 00 00 00 aa 55"),
    11: bytes.fromhex("0b ff 00 00 00 00 00 00 01 05 03 00 00 00 aa 55"),
    12: bytes.fromhex("0c ff 00 00 00 00 00 00 01 05 03 00 00 00 aa 55"),
    13: bytes.fromhex("0d ff 00 00 00 00 00 00 01 05 03 00 00 00 aa 55"),
    14: bytes.fromhex("0e ff 00 00 00 00 00 00 01 05 03 00 00 00 aa 55"),
    15: bytes.fromhex("0f ff 00 00 00 00 00 00 01 05 03 00 00 00 aa 55"),
    16: bytes.fromhex("10 ff 00 00 00 00 00 00 01 05 03 00 00 00 aa 55"),
    17: bytes.fromhex("11 ff 00 00 00 00 00 00 01 05 03 00 00 00 aa 55"),
    18: bytes.fromhex("12 ff 00 00 00 00 00 00 01 05 03 00 00 00 aa 55"),
    19: bytes.fromhex("13 ff 00 00 00 00 00 00 01 05 03 00 00 00 aa 55"),
}

def native_packet(mode, rgb=None, brightness=None, speed=None, colorful=None, direction=None):
    if mode not in NATIVE_HEADERS:raise ValueError('Modo X66 no capturado.')
    p=bytearray(b'\0'+NATIVE_HEADERS[mode]+bytes(48))
    # Exact byte positions isolated by controlled driver captures. Bounds reflect
    # the official X66 layout (1..5). Off keeps its original zeroed packet.
    if mode==0 and any(v is not None for v in (rgb,brightness,speed,colorful,direction)):
        raise ValueError('LED Off no tiene ajustes.')
    if brightness is not None:
        if type(brightness) is not int or not 1<=brightness<=5:raise ValueError('Brillo 1–5.')
        p[10]=brightness
    if speed is not None:
        if mode==1 or type(speed) is not int or not 1<=speed<=5:raise ValueError('Velocidad 1–5 en efectos dinámicos.')
        p[11]=speed
    if colorful is not None:
        if mode!=10 or type(colorful) is not bool:raise ValueError('Colorful variable validado en Scrolling.')
        p[9]=int(colorful)
    if direction is not None:
        if mode!=10 or type(direction) is not int or direction not in (0,2,3):raise ValueError('Dirección no capturada.')
        p[12]=direction
    if rgb is not None:
        if mode not in (1,4,10):raise ValueError('Este efecto usa el preset cromático capturado.')
        if len(rgb)!=3 or any(type(c) is not int or not 0<=c<=255 for c in rgb):raise ValueError('RGB inválido.')
        p[2:5]=bytes(rgb)
    return bytes(p)

def custom_mode_packet():
    p=bytearray(65);p[1]=0x80;p[10]=5;p[15:17]=b"\xaa\x55"
    return bytes(p)

def custom_pages(colors):
    """Exact captured sparse 9-page User Lighting format (66 physical LEDs)."""
    if set(colors)!=set(KEY_MAP):raise ValueError('Se requieren exactamente las 66 teclas.')
    p=bytearray(576)
    for k,(_,led,_) in KEY_MAP.items():
        rgb=colors[k]
        if len(rgb)!=3 or any(type(c) is not int or not 0<=c<=255 for c in rgb):raise ValueError('RGB inválido.')
        p[led*4:led*4+4]=bytes((led,*rgb))
    p[-2:]=b"\xaa\x55"
    return [b"\0"+bytes(p[i:i+64]) for i in range(0,len(p),64)]

def live_pages(colors):
    """Volatile 8-page stream, exact LED order captured from X66 official driver."""
    if set(colors)!=set(KEY_MAP):raise ValueError('Se requieren las 66 teclas.')
    data=bytearray()
    for key,(_,led,_) in KEY_MAP.items():
        rgb=colors[key]
        if len(rgb)!=3 or any(type(c) is not int or not 0<=c<=255 for c in rgb):
            raise ValueError('RGB invalido.')
        data.extend((led,*rgb))
    data.extend(bytes(512-len(data)))
    return [b'\0'+bytes(data[i:i+64]) for i in range(0,512,64)]

def decode_pages(pages):
    if len(pages)!=9:
        raise ValueError("Fotograma RGB incompleto.")
    colors={}
    for page_i,p in enumerate(pages):
        if len(p)!=65 or p[0]!=0:
            raise ValueError("Tamaño o ID incorrecto.")
        for i in range(16):
            offset=1+4*i;idx=p[offset]
            if idx!=page_i*16+i:
                raise ValueError("Índice LED inesperado.")
            colors[idx]='#'+p[offset+1:offset+4].hex().upper()
    return {key:colors[led] for key,(_,led,_) in KEY_MAP.items()}

def vendor_running():
    if sys.platform!='win32':return False
    p=subprocess.run(['tasklist','/FI','IMAGENAME eq DeviceDriver.exe','/FO','CSV','/NH'],capture_output=True,timeout=4,creationflags=0x08000000)
    if p.returncode: raise RuntimeError('No se pudo comprobar si el controlador oficial está cerrado.')
    return b'devicedriver.exe' in p.stdout.lower()

class X66:
    def __init__(self, device=None):
        self.d=device
        self._mutex=None
        self.radio=None
        self.connection='USB-C'
    def __enter__(self):
        if self.d is not None:return self
        if sys.platform=='win32':
            import ctypes
            from ctypes import wintypes
            k=ctypes.WinDLL('kernel32',use_last_error=True)
            k.CreateMutexW.argtypes=[ctypes.c_void_p,wintypes.BOOL,wintypes.LPCWSTR]
            k.CreateMutexW.restype=wintypes.HANDLE
            k.WaitForSingleObject.argtypes=[wintypes.HANDLE,wintypes.DWORD]
            k.ReleaseMutex.argtypes=[wintypes.HANDLE]
            k.CloseHandle.argtypes=[wintypes.HANDLE]
            h=k.CreateMutexW(None,False,'Local\\KeyboardGPT_X66_RGB_v1') # legacy interop ID: share the lock with older private builds
            if not h:raise OSError('No se pudo bloquear el canal RGB.')
            if k.WaitForSingleObject(h,0) not in (0,0x80):
                k.CloseHandle(h);raise RuntimeError('El canal RGB ya esta en uso por KeyStudio.')
            self._mutex=(k,h)
        try:return self._connect()
        except BaseException:
            self.__exit__();raise
    def _connect(self):
        if vendor_running():raise RuntimeError('Cierra el controlador oficial (también en la bandeja) antes de conectar.')
        try:import hid
        except ImportError as exc:raise RuntimeError('Falta hidapi. Instala la dependencia desde PyPI: python -m pip install hidapi.') from exc
        ds=[x for x in hid.enumerate(0x0c45,0x8006)
            if x.get('interface_number')==2 and x.get('usage_page')==0xff13
            and x.get('usage')==1 and x.get('release_number')==0x0103
            and x.get('product_string')=='USB DEVICE']
        if len(ds)>1:raise RuntimeError('Hay mas de un X66 USB-C conectado.')
        if not ds:
            import wireless_rgb as W
            ds=[x for x in hid.enumerate(0x0c45,0xfefe) if W.matches(x)]
            if len(ds)!=1:raise RuntimeError('No se encontro exactamente un X66 USB-C o receptor 2.4 GHz validado.')
            self.connection='2.4 GHz'
        self.d=hid.device()
        try:self.d.open_path(ds[0]['path'])
        except Exception:self.d.close();self.d=None;raise
        if self.connection=='2.4 GHz':
            import wireless_rgb as W
            self.radio=W.Radio(self.d)
            self.radio.identify()
        return self
    def __exit__(self,*_):
        try:
            if self.d:self.d.close();self.d=None
        finally:
            if self._mutex:
                k,h=self._mutex;self._mutex=None;k.ReleaseMutex(h);k.CloseHandle(h)
    def send(self,data,delay=.035):
        if self.d.send_feature_report(data)!=65:raise OSError('No se pudo enviar el informe RGB.')
        time.sleep(delay)
    def get(self):
        a=bytes(self.d.get_feature_report(0,65))
        if len(a)!=65 or a[0]!=0:raise OSError('Respuesta HID incompleta.')
        return a
    def request(self,op,count=0,delay=.035,allow_busy=False):
        self.send(command(op,count),delay); a=self.get()
        # Feature replies can lag behind a preceding live frame. Poll the
        # existing response before considering another command.
        for _ in range(3):
            if a[:4]==bytes([0,4,op,0]):break
            time.sleep(.015);a=self.get()
        if a[:4]==bytes([0,4,op,0]) and a[4]==255 and not allow_busy:
            time.sleep(.04);self.send(command(op,count),delay);a=self.get()
        if a[:4]!=bytes([0,4,op,0]) or a[4] not in ((1,255) if allow_busy else (1,)):
            raise OSError(f'USB-C: operación RGB 04 {op:02X} sin confirmar (respuesta {a[:5].hex(" ").upper()}). Comprueba que el teclado siga en modo cable.')
        return a
    def send_live_frame(self, colors):
        if self.radio:raise RuntimeError('Animacion en vivo por 2.4 GHz no confirmada; usa USB-C.')
        pages=live_pages(colors)
        # Only observed RAM streaming operations. No flash / persistent commit.
        # 04 02 queries the previous transfer. FF is observed before the
        # first volatile frame; it must not prevent opening 04 20, whose
        # own success ACK is still mandatory.
        self.request(2,delay=.020,allow_busy=True)
        self.request(0x20,8,delay=.020)
        for page in pages:self.send(page,.006)

    def read(self):
        if self.radio:raise RuntimeError('Lectura de LEDs en vivo no disponible por 2.4 GHz.')
        self.request(2,allow_busy=True);time.sleep(.025)
        self.request(0xf5,9,delay=.009)
        pages=[]
        for _ in range(9):
            time.sleep(.006);pages.append(self.get())
        time.sleep(.04)
        return decode_pages(pages)
    def set_verified(self,mode,rgb):
        if self.radio:
            self.radio.battery()
            return self.radio.set_native(mode,rgb,brightness=5)
        packet=lighting_packet(mode,rgb)
        self.request(0x18);time.sleep(.035)
        self.request(0x13,1);time.sleep(.035)
        self.send(packet)
        self.request(2);time.sleep(.035)
        self.send(command(0xf0),.05)
    def set_native(self, mode, rgb=None, experimental_radio=False, **settings):
        if self.radio:
            self.radio.battery()
            return self.radio.set_native(mode,rgb,allow_experimental=experimental_radio,**settings)
        packet=native_packet(mode,rgb,**settings)
        self.request(0x18,delay=.075);time.sleep(.035)
        self.request(0x13,1,delay=.075);time.sleep(.035)
        self.send(packet,.035)
        self.request(2,delay=.035);time.sleep(.035)
        self.request(0xf0,delay=.035)

    def set_custom(self, colors):
        if self.radio:
            self.radio.battery()
            return self.radio.set_custom(colors)
        # Build and validate every packet before any write. All commands, timings,
        # index slots and marker have been verified against five driver captures.
        pages=custom_pages(colors)
        self.request(0x18,delay=.075);time.sleep(.035)
        self.request(0x13,1,delay=.075);time.sleep(.035)
        self.send(custom_mode_packet(),.035)
        self.request(2,delay=.035);time.sleep(.035)
        self.send(command(0xf0),.035)
        self.request(0x18,delay=.075);time.sleep(.035)
        self.request(0x23,9,delay=.075);time.sleep(.035)
        for packet in pages:self.send(packet,.047)
        time.sleep(.035)
        self.request(2,delay=.035);time.sleep(.035)
        self.request(0xf0,delay=.035)
