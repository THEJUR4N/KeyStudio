"""Explicit full shutdown; only KeyStudio scripts and known X66 RGB writes."""
import os, time
from pathlib import Path
import engine as E
import x66_rgb as X
import official_profile as O
import KeyStudio_RGB as BG

ROOT=Path(__file__).resolve().parent
STATE=BG.BASE/'restore.json'

def read_state():
    try:return E.read_json(STATE)
    except (OSError,ValueError):return {}

def remember(profile,base_only=False,colors=None):
    p=E.validate_profile(profile)
    if base_only or colors is not None:
        p['mode']='Personalizado'
        for k,c in (colors if colors is not None else E.base_colors(profile)).items():p['keys'][k]=E.rule(c,effect='Fijo')
        p['brightness']=5
    E.write_json(STATE,{'profile':p,'pending':False,'source':'Último diseño confirmado por el X66'})

def mark_pending():
    state=read_state();state['pending']=True;E.write_json(STATE,state)

def clear_pending():
    state=read_state();state['pending']=False;E.write_json(STATE,state)

def restoration_choice(fallback):
    s=read_state()
    if 'pending' in s and not s['pending']:return None,'No hay un efecto temporal que restaurar.'
    old=BG.status()
    if not s.get('pending') and not (old.get('frames',0)>0 or BG.running(old)):return None,'No hay un efecto temporal que restaurar.'
    if s.get('profile'):
        try:return E.validate_profile(s['profile']),s.get('source','Último diseño confirmado')
        except (ValueError,TypeError):pass
    try:return O.preset_from_native(O.read()),'Perfil guardado por ATTACK SHARK (no es lectura física)'
    except (OSError,ValueError,TypeError):return E.validate_profile(fallback),'Diseño actual del editor (alternativa si no hay perfil guardado)'

def restore(profile):
    p=E.validate_profile(profile);mode=p['mode'];native=E.OFFICIAL_MODES.index(mode) if mode in E.OFFICIAL_MODES else None
    rgb=tuple(int(p['global_color'][i:i+2],16) for i in (1,3,5));b=p['brightness'];speed=p['speed']
    with X.X66() as dev:
        if native is not None:
            args={} if native==0 else ({'rgb':rgb,'brightness':b} if native==1 else ({'rgb':rgb,'brightness':b,'speed':speed,'colorful':p.get('colorful',True),'direction':p.get('direction',2)} if native==10 else {'rgb':rgb if native==4 else None,'brightness':b,'speed':speed}))
            dev.set_native(native,experimental_radio=bool(dev.radio),**args)
        else:
            colors=E.base_colors(p);dev.set_custom({k:tuple(int(c[i:i+2],16) for i in (1,3,5)) for k,c in colors.items()})
    remember(p,base_only=native is None)

def owned_processes():
    """Do not identify by python.exe alone; match exact script path."""
    try:import psutil
    except ImportError:return []
    result=[]
    for proc in psutil.process_iter(['pid','cmdline']):
        if proc.pid==os.getpid():continue
        try:
            cmd=proc.info['cmdline'] or []
            for i,arg in enumerate(cmd):
                if not str(arg).lower().endswith(('.py','.pyw')):continue
                if Path(arg).resolve()==ROOT/'KeyStudio_RGB.py' and i+2<len(cmd) and cmd[i+1]=='--worker':
                    token=cmd[i+2];BG.path(token,'stop');result.append((proc,'worker',token));break
                if Path(arg).resolve()==ROOT/'KeyStudio.py':result.append((proc,'ui',None));break
        except (OSError,ValueError,psutil.Error):continue
    return result

def stop_all(timeout=8):
    processes=owned_processes()
    # Graceful token-based stop even when a worker is still starting.
    for proc,kind,token in processes:
        if kind=='worker':E.write_json(BG.path(token,'stop'),{'stop':True})
        elif kind=='ui':
            try:proc.terminate()
            except Exception:pass
    BG.stop()
    deadline=time.monotonic()+timeout
    def living():
        active=[]
        for p,kind,token in processes:
            try:
                if p.is_running():active.append(p)
            except Exception:pass
        return active
    while (living() or BG.running()) and time.monotonic()<deadline:time.sleep(.1)
    for proc in living():
        # psutil's terminate checks PID reuse; these are exact own script paths.
        try:proc.terminate();proc.wait(timeout=2)
        except Exception:pass
    if living() or BG.running():raise RuntimeError('No se pudo confirmar el cierre del motor RGB.')

def full_shutdown(profile):
    stop_all()
    if X.vendor_running():
        clear_pending();return 'KeyStudio se detuvo. El controlador oficial permanece intacto.'
    if profile is None:return 'No había efecto temporal; iluminación conservada.'
    restore(profile)
    return 'El X66 confirmó la restauración de su iluminación guardada.'
