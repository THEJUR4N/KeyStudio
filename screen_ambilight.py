"""Low-resolution real-time desktop-to-X66 colour mapping, local RAM only.
No screenshot is written or sent over the network; only 66 RGB values go to X66.
"""
import ctypes as C
from ctypes import wintypes as W
import sys,time
import ambient as A

class BITMAPINFOHEADER(C.Structure):
    _fields_=[('biSize',W.DWORD),('biWidth',W.LONG),('biHeight',W.LONG),('biPlanes',W.WORD),('biBitCount',W.WORD),('biCompression',W.DWORD),('biSizeImage',W.DWORD),('biXPelsPerMeter',W.LONG),('biYPelsPerMeter',W.LONG),('biClrUsed',W.DWORD),('biClrImportant',W.DWORD)]

class BITMAPINFO(C.Structure):
    _fields_=[('bmiHeader',BITMAPINFOHEADER),('bmiColors',W.DWORD*1)]

def bgrx_pixels(raw):
    if len(raw)!=A.W*A.H*4:raise ValueError('Fotograma de pantalla incompleto.')
    return [(raw[i+2],raw[i+1],raw[i]) for i in range(0,len(raw),4)]

class ScreenSampler:
    def __init__(self):
        if sys.platform!='win32':raise RuntimeError('Ambilight disponible en Windows.')
        self.u=C.WinDLL('user32',use_last_error=True);self.g=C.WinDLL('gdi32',use_last_error=True)
        def sig(lib,name,args,ret):
            fn=getattr(lib,name);fn.argtypes=args;fn.restype=ret;return fn
        sig(self.u,'GetDC',[W.HWND],W.HDC);sig(self.u,'ReleaseDC',[W.HWND,W.HDC],C.c_int);sig(self.u,'GetSystemMetrics',[C.c_int],C.c_int)
        sig(self.g,'CreateCompatibleDC',[W.HDC],W.HDC)
        sig(self.g,'CreateDIBSection',[W.HDC,C.POINTER(BITMAPINFO),W.UINT,C.POINTER(C.c_void_p),W.HANDLE,W.DWORD],W.HBITMAP)
        sig(self.g,'SelectObject',[W.HDC,W.HANDLE],W.HANDLE);sig(self.g,'DeleteObject',[W.HANDLE],W.BOOL);sig(self.g,'DeleteDC',[W.HDC],W.BOOL)
        sig(self.g,'SetStretchBltMode',[W.HDC,C.c_int],C.c_int);sig(self.g,'SetBrushOrgEx',[W.HDC,C.c_int,C.c_int,C.c_void_p],W.BOOL)
        sig(self.g,'StretchBlt',[W.HDC,*([C.c_int]*4),W.HDC,*([C.c_int]*4),W.DWORD],W.BOOL);sig(self.g,'GdiFlush',[],W.BOOL)
        # This is a separate worker process; avoid scaled screen coordinates.
        try:
            awareness=self.u.SetThreadDpiAwarenessContext;awareness.argtypes=[C.c_void_p];awareness.restype=C.c_void_p
            self.previous_dpi=awareness(C.c_void_p(-4))
        except AttributeError:self.previous_dpi=None
        self.screen=None;self.mem=None;self.bitmap=None;self.old=None;self.ptr=C.c_void_p()
        try:
            self.screen=self.u.GetDC(None)
            if not self.screen:raise OSError('No se pudo acceder a la pantalla.')
            self.mem=self.g.CreateCompatibleDC(self.screen)
            if not self.mem:raise OSError('No se pudo obtener contexto de pantalla.')
            info=BITMAPINFO();info.bmiHeader.biSize=C.sizeof(BITMAPINFOHEADER);info.bmiHeader.biWidth=A.W;info.bmiHeader.biHeight=-A.H;info.bmiHeader.biPlanes=1;info.bmiHeader.biBitCount=32
            self.bitmap=self.g.CreateDIBSection(self.mem,C.byref(info),0,C.byref(self.ptr),None,0)
            if not self.bitmap or not self.ptr.value:raise OSError('No se pudo crear búfer ambiental.')
            self.old=self.g.SelectObject(self.mem,self.bitmap)
            if not self.old or self.old==C.c_void_p(-1).value:raise OSError('No se pudo seleccionar búfer ambiental.')
            self.g.SetStretchBltMode(self.mem,4);self.g.SetBrushOrgEx(self.mem,0,0,None)
        except BaseException:self.close();raise
    def frame(self):
        width,height=self.u.GetSystemMetrics(0),self.u.GetSystemMetrics(1)
        if width<=0 or height<=0 or not self.g.StretchBlt(self.mem,0,0,A.W,A.H,self.screen,0,0,width,height,0x00CC0020|0x40000000):
            raise OSError('La pantalla no está disponible para Ambilight.')
        if not self.g.GdiFlush():raise OSError('No se pudo sincronizar pantalla.')
        return A.palette(bgrx_pixels(C.string_at(self.ptr,A.W*A.H*4)),enhanced=False)
    def close(self):
        if self.mem and self.old and self.old!=C.c_void_p(-1).value:self.g.SelectObject(self.mem,self.old);self.old=None
        if self.bitmap:self.g.DeleteObject(self.bitmap);self.bitmap=None
        if self.mem:self.g.DeleteDC(self.mem);self.mem=None
        if self.screen:self.u.ReleaseDC(None,self.screen);self.screen=None
        if self.previous_dpi:
            self.u.SetThreadDpiAwarenessContext(self.previous_dpi);self.previous_dpi=None
    def __enter__(self):return self
    def __exit__(self,*_):self.close()

def stream(dev,should_stop,report=lambda n:None,limit=None,sampler_factory=ScreenSampler,clock=time.monotonic,sleep=time.sleep):
    if dev.radio:raise RuntimeError('Ambilight RGB por tecla requiere USB-C; no se reescriben tablas por radio.')
    start=clock();last=None;frames=0
    with sampler_factory() as src:
        while not should_stop() and (limit is None or clock()-start<limit):
            t=clock();colors=src.frame()
            if colors!=last:
                dev.send_live_frame({k:tuple(int(c[i:i+2],16) for i in (1,3,5)) for k,c in colors.items()});last=colors;frames+=1
            report(frames);sleep(max(.003,1/12-(clock()-t)))
    return frames
