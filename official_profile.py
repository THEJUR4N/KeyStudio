"""Read-only importer for the ATTACK SHARK X66 Windows driver cache."""
from pathlib import Path
from contextlib import closing
import colorsys
import math
import os
import sqlite3
import engine as E

NAMES = E.OFFICIAL_NAMES

def database():
    relative = Path('ATTACK SHARK X66 Driver Files') / 'db' / 'ATTACK SHARK X66_datav1.db'
    base = os.environ.get('LOCALAPPDATA')
    # Some launchers redirect LOCALAPPDATA even though the installed driver
    # writes to the normal user's AppData. Prefer the configured location.
    candidates = [Path(base) / relative] if base else []
    candidates.append(Path.home() / 'AppData' / 'Local' / relative)
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise FileNotFoundError('No se encontró el perfil oficial de ATTACK SHARK X66. Abre el software oficial al menos una vez o utiliza la lectura en vivo.')

def integer(value, lo, hi):
    if not isinstance(value, (int, str)) or not str(value).isascii() or not str(value).isdecimal():
        raise ValueError('El perfil oficial tiene valores no reconocidos.')
    result = int(value)
    if not lo <= result <= hi:
        raise ValueError('El perfil oficial tiene valores fuera de rango.')
    return result

def read(path=None):
    path = Path(path or database()).resolve(strict=True)
    # SQLite URI mode=ro honors the journal/WAL when the official app is open.
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro', uri=True, timeout=.6)) as db:
        db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN')
        profiles = db.execute('SELECT profile,name FROM t_profile_data WHERE status=1 LIMIT 2').fetchall()
        if len(profiles) != 1:
            raise ValueError('No hay un único perfil activo en el controlador oficial.')
        pid, name = profiles[0]
        config = dict(db.execute("SELECT key,value FROM t_config_data WHERE profile=? AND key IN ('lightmode','userlight','customlight','customlight_run')", (pid,)))
        if any(integer(config.get(k, '0'),0,65535) for k in ('userlight','customlight','customlight_run')):
            raise ValueError('El archivo indica iluminación personalizada o en tiempo real. No puedo identificar sus colores sin leer el dispositivo.')
        lights = db.execute('SELECT mode,brightness,speed,direction,colorful,color_value FROM t_light_data WHERE profile=? AND status=1 LIMIT 2', (pid,)).fetchall()
        if len(lights) != 1:
            raise ValueError('El archivo no identifica inequívocamente un efecto guardado.')
        mode,brightness,speed,direction,colorful,value = lights[0]
    mode = integer(mode,0,19)
    value = integer(value,0,0xffffff)
    return dict(name=str(name)[:80], mode=mode, effect=NAMES[mode],
                brightness=integer(brightness,0,5), speed=integer(speed,0,5),
                direction=integer(direction,0,3), colorful=bool(integer(colorful,0,1)),
                color='#%02X%02X%02X' % (value&255,(value>>8)&255,(value>>16)&255))

def read_realtime(customlight_id=1,path=None,name='JUR4N — Iluminación original'):
    """Copy only one explicit Real-time Lighting profile, preserving raw effect identifiers."""
    from layout_x66 import KEY_MAP
    path=Path(path or database()).resolve(strict=True)
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=.6)) as db:
        db.execute('PRAGMA query_only=ON');db.execute('BEGIN')
        info=db.execute('SELECT brightness,speed FROM t_customlight_data WHERE customlight_id=?',(customlight_id,)).fetchall()
        rows=db.execute('SELECT keycode,rgbvalue,light_mode,colortype,light_type FROM t_customrgb_data WHERE customlight_id=?',(customlight_id,)).fetchall()
    if len(info)!=1 or len(rows)!=66 or {r[0] for r in rows}!={v[0] for v in KEY_MAP.values()}:raise ValueError('Perfil de iluminación incompleto o incierto.')
    p=E.new_profile(name);p['vendor_rt']={'brightness':integer(info[0][0],0,255),'speed':integer(info[0][1],0,255)}
    by_code={r[0]:r[1:] for r in rows}
    for k,(code,_,_) in KEY_MAP.items():
        value,mode,ctype,ltype=by_code[code];value=integer(value,0,0xffffff);mode=integer(mode,0,31)
        c='#%02X%02X%02X'%(value&255,value>>8&255,value>>16&255)
        p['keys'][k]=E.rule(c,effect=E.RT_EFFECTS[mode]);p['keys'][k]['vendor_rt']={'light_mode':mode,'colortype':integer(ctype,0,255),'light_type':integer(ltype,0,255)}
    p['mode']='Personalizado';p['brightness']=5
    return E.validate_profile(p)

def colorref(value):
    value=integer(value,0,0xffffff)
    return '#%02X%02X%02X'%(value&255,(value>>8)&255,(value>>16)&255)

def preset_from_native(settings):
    p=E.new_profile(settings['name'])
    p.update(mode=E.OFFICIAL_MODES[settings['mode']],brightness=settings['brightness'],
             speed=max(1,settings['speed']),direction=settings['direction'],
             colorful=settings['colorful'],global_color=settings['color'])
    return E.validate_profile(p)

def read_export(path):
    """Import only the RGB section of an exported Shark XML, never execute it."""
    from xml.etree import ElementTree as ET
    from layout_x66 import KEY_MAP
    path=Path(path)
    if path.stat().st_size>2_000_000:raise ValueError('Archivo XML demasiado grande.')
    raw=path.read_bytes()
    try:content=raw.decode('utf-16' if raw[:2] in (b'\xff\xfe',b'\xfe\xff') else 'utf-8-sig')
    except UnicodeError as exc:raise ValueError('Codificación XML no reconocida.') from exc
    if '<!DOCTYPE' in content.upper() or '<!ENTITY' in content.upper():
        raise ValueError('El XML contiene una declaración no permitida.')
    try:root=ET.fromstring(raw)
    except ET.ParseError as exc:raise ValueError('El archivo exportado no es XML válido: '+str(exc)) from exc
    nodes=list(root.iter())
    if len(nodes)>10000:raise ValueError('Demasiados elementos en el XML.')
    def tag(node):return node.tag.rsplit('}',1)[-1].lower()
    def attrs(node):return {k.lower():v for k,v in node.attrib.items()}
    def entry_name(node):return attrs(node).get('name') or path.stem
    expected={code:k for k,(code,_,_) in KEY_MAP.items()}
    out=[]
    for section in nodes:
        kind=tag(section)
        if kind not in ('customlight','userlight'):continue
        rows=[]
        scope=section
        # The vendor also exports metadata and keyinfo as sibling elements
        # beneath lightinfo. Only accept this form when there is one preset.
        if len(list(section.iter()))==1 and tag(root)=='lightinfo' and sum(tag(n)==kind for n in nodes)==1:
            scope=root
        for node in scope.iter():
            a=attrs(node)
            if kind=='customlight' and {'keycode','rgbvalue','lightmode'}<=a.keys():rows.append(a)
            elif kind=='userlight' and {'key_code','key_rgb'}<=a.keys():rows.append(a)
        if not rows:continue
        by_code={}
        for a in rows:
            code=integer(a['keycode' if kind=='customlight' else 'key_code'],0,65535)
            if code not in expected or code in by_code:raise ValueError('El XML no coincide con el mapa de teclas del X66, o contiene duplicados.')
            by_code[code]=a
        if set(by_code)!=set(expected):raise ValueError(f'Perfil incompleto: {len(by_code)}/66 teclas.')
        p=E.new_profile(entry_name(section))
        settings=attrs(section)
        if kind=='customlight':
            p['vendor_rt']={k:integer(settings[k],0,255) for k in ('brightness','speed') if k in settings}
            for code,k in expected.items():
                a=by_code[code];m=integer(a['lightmode'],0,31)
                p['keys'][k]=E.rule(colorref(a['rgbvalue']),effect=E.RT_EFFECTS[m])
                meta={'light_mode':m}
                for field in ('colortype','light_type'):
                    if field in a:meta[field]=integer(a[field],0,255)
                if 'type' in a:meta['export_type']=integer(a['type'],0,255)
                p['keys'][k]['vendor_rt']=meta
        else:
            if 'brightness' in settings:p['brightness']=integer(settings['brightness'],0,5)
            for code,k in expected.items():p['keys'][k]=E.rule(colorref(by_code[code]['key_rgb']))
        out.append(E.validate_profile(p))
    if out:return out
    # Some full profile files contain a single native lighting record.
    required={'mode','brightness','speed','direction','colorful','color_value'}
    for node in nodes:
        a=attrs(node)
        if tag(node) not in ('light','lightmode','lightinfo') or not required<=a.keys():continue
        out.append(preset_from_native(dict(name=entry_name(node),mode=integer(a['mode'],0,19),brightness=integer(a['brightness'],0,5),speed=integer(a['speed'],0,5),direction=integer(a['direction'],0,3),colorful=bool(integer(a['colorful'],0,1)),color=colorref(a['color_value']))))
    if not out:raise ValueError('No se encontró una sección de iluminación X66 reconocida. Exporta el archivo desde Real-time Lighting; los XML de teclas y macros no contienen RGB importable.')
    return out

def frame(settings, seconds):
    """Visual interpretation of the cached effect; not firmware frame emulation."""
    m=settings['mode']; base=E.rgb(settings['color']); out={}
    t=max(0,seconds)*(.23+.22*settings['speed'])
    directions=((1,0),(-1,0),(0,-1),(0,1))
    dx,dy=directions[settings['direction']]
    for i,(k,(x,y,_)) in enumerate(E.POSITIONS.items()):
        x=(x-7.5)/7.5; y=(y-2)/2
        axis=(x*dx+y*dy+1)/2
        radius=math.hypot(x,y)
        turn=math.atan2(y,x)/math.tau
        phase=t
        a=1
        if m==0: a=0
        elif m in (2,3): a=.08 if m==2 else 1  # Reactive baseline; does not monitor physical key presses.
        elif m==4: a=.10+.9*max(0,math.sin(t*4+i*11.733))**8
        elif m==5: phase=t+y*.45+x*.19; a=.12+.88*max(0,math.sin(math.tau*phase))**4
        elif m==7: a=.05+.95*(1-math.cos(t*math.tau))/2
        elif m==9: phase=t-radius*.5; a=.12+.88*max(0,math.sin(math.tau*phase))
        elif m in (10,16,18,19):
            phase=t-(abs((axis*2)-1) if m==19 else axis*.66+(y*.24 if m==18 else 0))
            if m in (16,19): a=.12+.88*max(0,math.sin(math.tau*phase))**3
        elif m in (11,12): phase=t-turn
        elif m in (13,14,15): phase=t-(axis if m==14 else radius)*.85; a=.08+.92*max(0,math.sin(math.tau*phase))**5
        elif m==17: a=.2+.8*max(0,math.sin(t*math.tau))**4
        color=colorsys.hsv_to_rgb((phase+(i*.07 if m in (4,6) else 0))%1,.88,1) if settings['colorful'] and m not in (0,1) else base
        palette=settings.get('palette',[])
        if palette and m==10:
            n=len(palette);index=(phase%1)*n;lo=int(index)%n
            color=E.mix(E.rgb(palette[lo]),E.rgb(palette[(lo+1)%n]),index%1)
        out[k]=E.hexrgb(tuple(v*a*max(0,settings['brightness']-1)/4 for v in color))
    return out
