"""KeyStudio RGB background worker. No GUI, network, input capture or autostart."""
import argparse
import ctypes
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid

import engine as E
import x66_rgb as X

BASE=Path.home()/'AppData'/'Local'/'KeyStudio'/'rgb_worker'
FPS=14
INTERVAL=1/FPS

def path(token,kind):
    if len(token)!=32 or any(c not in '0123456789abcdef' for c in token):
        raise ValueError('Sesion invalida.')
    return BASE/(token+'.'+kind+'.json')

def status():
    try:return E.read_json(BASE/'status.json')
    except (OSError,ValueError):return {}

def alive(pid):
    if not isinstance(pid,int) or pid<=0:return False
    if sys.platform=='win32':
        from ctypes import wintypes
        k=ctypes.WinDLL('kernel32',use_last_error=True)
        k.OpenProcess.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD]
        k.OpenProcess.restype=wintypes.HANDLE
        k.WaitForSingleObject.argtypes=[wintypes.HANDLE,wintypes.DWORD]
        k.CloseHandle.argtypes=[wintypes.HANDLE]
        h=k.OpenProcess(0x100000,False,pid)
        if not h:return False
        try:return k.WaitForSingleObject(h,0)==258
        finally:k.CloseHandle(h)
    try:os.kill(pid,0);return True
    except OSError:return False

def running(s=None):
    s=status() if s is None else s
    return s.get('state') in ('starting','running','stopping') and alive(s.get('pid'))

def start(profile,radio_effect=None,screen_effect=False):
    if running():raise RuntimeError('Ya existe una animacion activa. Detenla primero.')
    profile=E.validate_profile(profile)
    if radio_effect not in (None,'wave','music'):raise ValueError('Efecto de radio desconocido.')
    if radio_effect and screen_effect:raise ValueError('Solo un efecto activo.')
    if radio_effect:profile['_radio_effect']=radio_effect
    if screen_effect:profile['_screen_effect']=True
    token=uuid.uuid4().hex
    E.write_json(path(token,'profile'),profile)
    exe=Path(sys.executable).with_name('pythonw.exe')
    if not exe.exists():exe=Path(sys.executable)
    p=subprocess.Popen([str(exe),str(Path(__file__).resolve()),'--worker',token],
        stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
        creationflags=0x00000008|0x00000200 if sys.platform=='win32' else 0,
        close_fds=True)
    return p

def stop():
    s=status()
    if running(s):E.write_json(path(s['token'],'stop'),{'stop':True})

def stream(dev,profile,should_stop,report=lambda n:None,clock=time.monotonic,sleep=time.sleep,limit=None):
    begin=clock();last=None;n=0;frames=0
    while not should_stop() and (limit is None or clock()-begin<limit):
        t=clock()
        colors=E.frame(profile,t-begin)
        if colors!=last:
            dev.send_live_frame({k:tuple(int(c[i:i+2],16) for i in (1,3,5)) for k,c in colors.items()})
            last=colors;frames+=1
        n+=1
        report(frames)
        sleep(max(.002,INTERVAL-(clock()-t)))
    return frames

def worker(token,limit=None,device_factory=X.X66):
    raw=E.read_json(path(token,'profile'));profile=E.validate_profile(raw)
    radio_effect=raw.get('_radio_effect');screen_effect=raw.get('_screen_effect') is True
    if radio_effect and screen_effect:raise ValueError('Solo un efecto activo.')
    if radio_effect not in (None,'wave','music'):raise ValueError('Efecto de radio desconocido.')
    applied={}
    name=({'wave':'Onda de barras (radio)','music':'Musica PC (radio)'}.get(radio_effect) or ('Ambilight pantalla (USB-C)' if screen_effect else profile['name']));pid=os.getpid();last_report=0
    lock=BASE/'worker.lock'
    lock.parent.mkdir(parents=True,exist_ok=True)
    # Windows file lock prevents two workers even if the UI is opened twice.
    import msvcrt
    with lock.open('a+b') as f:
        f.seek(0);f.write(b'0');f.flush();f.seek(0)
        try:msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:return
        def publish(state,**kwargs):
            E.write_json(BASE/'status.json',dict(state=state,pid=pid,token=token,profile=name,**kwargs))
        try:
            if sys.platform=='win32':
                k=ctypes.WinDLL('kernel32',use_last_error=True)
                k.GetCurrentProcess.restype=ctypes.c_void_p
                k.SetPriorityClass.argtypes=[ctypes.c_void_p,ctypes.c_ulong]
                k.SetPriorityClass(k.GetCurrentProcess(),0x4000) # below normal; never real-time
            publish('starting')
            with device_factory() as dev:
                import shutdown_rgb as Shutdown
                Shutdown.mark_pending()
                def report(n):
                    nonlocal last_report
                    now=time.monotonic()
                    if now-last_report>=1:
                        publish('running',frames=n,**applied);last_report=now
                # Guard against the official app being reopened; only check periodically.
                next_check=time.monotonic()+5
                def stopped():
                    nonlocal next_check
                    if path(token,'stop').exists():return True
                    if time.monotonic()>=next_check:
                        next_check=time.monotonic()+5
                        if X.vendor_running():raise RuntimeError('Controlador oficial abierto; transmision detenida.')
                    return False
                if radio_effect:
                    if not dev.radio:raise RuntimeError('Se requiere el receptor X66 2.4 GHz.')
                    import radio_spectrum as S
                    dev.radio.battery()
                    def applied_settings(cfg,frame,n):
                        applied.update(music_settings=cfg,music_effective=dict(foreground=frame[1],background=frame[2],brightness=frame[3]),music_ack=True)
                        publish('running',frames=n,**applied)
                    frames=S.stream(dev.radio,radio_effect,stopped,report,limit=limit,on_applied=applied_settings)
                elif screen_effect:
                    import screen_ambilight as A
                    frames=A.stream(dev,stopped,report,limit=limit)
                else:frames=stream(dev,profile,stopped,report,limit=limit)
            publish('stopped',frames=frames)
        except Exception as ex:publish('error',message=str(ex))
        finally:
            for kind in ('profile','stop'):
                try:path(token,kind).unlink()
                except OSError:pass
            f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)

if __name__=='__main__':
    p=argparse.ArgumentParser(description='KeyStudio RGB background')
    p.add_argument('--worker',required=True)
    p.add_argument('--seconds',type=float,default=None)
    args=p.parse_args()
    worker(args.worker,args.seconds)
