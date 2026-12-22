"""KeyStudio RGB design engine. This module never communicates with hardware."""
import colorsys
import json
import math
import re
from pathlib import Path
from layout_x66 import KEY_MAP

# 66 logical keys; documented LED indices and geometry live in layout_x66.py.
ROWS = [
    [('Esc',1), *[(str(i),1) for i in [1,2,3,4,5,6,7,8,9,0]], ('-',1),('=',1),('Backspace',2)],
    [('Tab',1.5), *[(x,1) for x in 'QWERTYUIOP'], ('[',1),(']',1),('\\',1.5),('Del',1)],
    [('Caps',1.75), *[(x,1) for x in 'ASDFGHJKL'], (';',1),("'",1),('Enter',2.25),('PgUp',1)],
    [('Shift L',2.25), *[(x,1) for x in 'ZXCVBNM'], (',',1),('.',1),('/',1),('Shift R',1.75),('↑',1),('PgDn',1)],
    [('Ctrl L',1.25),('Win',1.25),('Alt L',1.25),('Space',6.25),('Alt R',1),('Fn',1),('←',1),('↓',1),('→',1)]
]
POSITIONS = {}
for rowid, row in enumerate(ROWS):
    x = 0
    for key, width in row:
        POSITIONS[key] = (x, rowid, width)
        x += width
POSITIONS = {k:((r[0]-26)/47,(r[1]-40)/47,(r[2]+12)/47) for k,(_,_,r) in KEY_MAP.items()}
KEYS = tuple(POSITIONS)
assert len(KEYS) == 66
EFFECTS = ('Fijo','Respiración','Pulso','Arcoíris','Transición','Cometa','Apagado')
RT_EFFECTS=tuple(f'RT fabricante {i}' for i in range(32))
EFFECTS += RT_EFFECTS
MODES = ('Personalizado','Fijo','Respiración','Ola arcoíris','Ciclo RGB','Cometa','Apagado')
OFFICIAL_NAMES = ('LED Off','Static','SingleOn','SingleOff','Glittering','Falling','Colourful','Breath','Spectrum','Outward','Scrolling','Rolling','Rotating','Explode','Launch','Ripples','Flowing','Pulsating','Tilt','Shuttle')
OFFICIAL_MODES = tuple('X66: '+name for name in OFFICIAL_NAMES)
MODES += OFFICIAL_MODES
HEX = re.compile(r'^#[0-9a-fA-F]{6}$')

def color(c):
    if not isinstance(c,str) or not HEX.fullmatch(c):
        raise ValueError('Color inválido: debe ser #RRGGBB.')
    return c.upper()

def rule(c='#55E0B9', secondary='#785BFF', effect='Fijo', speed=3, phase=0):
    if effect not in EFFECTS: raise ValueError('Efecto inválido')
    return {'color':color(c),'secondary':color(secondary),'effect':effect,
            'speed':max(1,min(5,int(speed))),'phase':max(0,min(360,int(phase)))}

def new_profile(name='Mi perfil'):
    return {'schema':1,'name':name,'mode':'Personalizado','brightness':5,'speed':3,
            'global_color':'#55E0B9','global_secondary':'#785BFF','direction':2,'colorful':True,'animation_palette':[],
            'keys':{k:rule() for k in KEYS}}

def validate_profile(data):
    if not isinstance(data,dict) or data.get('schema')!=1: raise ValueError('Esquema no compatible')
    name=str(data.get('name','Perfil'))[:80].strip() or 'Perfil'
    p=new_profile(name)
    if data.get('mode') not in MODES: raise ValueError('Modo inválido')
    p['mode']=data['mode']
    p['brightness']=max(0,min(5,int(data['brightness'])))
    p['speed']=max(1,min(5,int(data['speed'])))
    p['global_color']=color(data['global_color'])
    p['global_secondary']=color(data['global_secondary'])
    p['direction']=data.get('direction',2) if data.get('direction',2) in (2,3) else 2
    p['colorful']=bool(data.get('colorful',True))
    palette=data.get('animation_palette',[])
    if not isinstance(palette,list) or len(palette)>12:raise ValueError('Paleta inválida.')
    p['animation_palette']=[color(c) for c in palette]
    for k in KEYS:
        r=data['keys'][k]
        p['keys'][k]=rule(r['color'],r['secondary'],r['effect'],r['speed'],r['phase'])
        if r['effect'] in RT_EFFECTS:
            raw=r.get('vendor_rt',{});mode=RT_EFFECTS.index(r['effect'])
            p['keys'][k]['vendor_rt']={'light_mode':mode,'colortype':int(raw.get('colortype',0)),'light_type':int(raw.get('light_type',0))}
            if 'export_type' in raw:p['keys'][k]['vendor_rt']['export_type']=max(0,min(255,int(raw['export_type'])))
    if isinstance(data.get('vendor_rt'),dict):
        meta=data['vendor_rt'];p['vendor_rt']={k:int(meta[k]) for k in ('brightness','speed') if k in meta}
    return p

def write_json(path,data):
    path=Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    # On Windows another process may be reading the file when replace runs.
    # Use a unique temp file and bounded retries; never corrupt the prior data.
    import tempfile,time
    with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=path.parent,prefix=path.name+'.',suffix='.tmp',delete=False) as f:
        temp=Path(f.name)
        json.dump(data,f,ensure_ascii=False,indent=2)
    try:
        for attempt in range(10):
            try:temp.replace(path);return
            except PermissionError:
                if attempt==9:raise
                time.sleep(.02)
    finally:
        try:temp.unlink(missing_ok=True)
        except OSError:pass

def read_json(path,max_bytes=2_000_000):
    path=Path(path)
    if path.stat().st_size>max_bytes: raise ValueError('Archivo demasiado grande')
    return json.loads(path.read_text(encoding='utf-8-sig'))

def rgb(c):
    return tuple(int(c[i:i+2],16)/255 for i in (1,3,5))

def hexrgb(r):
    return '#'+''.join(f'{max(0,min(255,round(v*255))):02X}' for v in r)

def mix(a,b,t):
    return tuple(x+(y-x)*t for x,y in zip(a,b))

def frame(profile,t):
    """Instantaneous preview colours; independent per-key phase/speed supported."""
    mode=profile['mode']
    if mode in OFFICIAL_MODES:
        import official_profile
        return official_profile.frame({'mode':OFFICIAL_MODES.index(mode),'color':profile['global_color'],'brightness':profile['brightness'],'speed':profile['speed'],'direction':profile.get('direction',2) if mode=='X66: Scrolling' else 0,'colorful':profile.get('colorful',True) if mode=='X66: Scrolling' else OFFICIAL_MODES.index(mode) not in (0,1,4),'palette':profile.get('animation_palette',[]) if mode=='X66: Scrolling' else []},t)
    brightness=profile['brightness']/5
    glob=rgb(profile['global_color'])
    alt=rgb(profile['global_secondary'])
    result={}
    for key,(x,y,w) in POSITIONS.items():
        r=profile['keys'][key]
        c=rgb(r['color'])
        s=rgb(r['secondary'])
        f=t*(0.13+r['speed']*0.21)+r['phase']/360
        e=r['effect']
        if mode!='Personalizado':
            c,s=glob,alt
            f=t*(0.13+profile['speed']*0.21)
            e={'Fijo':'Fijo','Respiración':'Respiración','Ola arcoíris':'Arcoíris',
               'Ciclo RGB':'Arcoíris','Cometa':'Cometa','Apagado':'Apagado'}[mode]
            if mode=='Ola arcoíris': f-=x/16
            if mode=='Cometa': f-=x/16
        amount=0.5-0.5*math.cos(2*math.pi*f)
        if e=='Respiración': c=tuple(v*(0.08+0.92*amount) for v in c)
        elif e=='Pulso': c=tuple(v*(1 if amount>0.72 else .12) for v in c)
        elif e=='Arcoíris': c=colorsys.hsv_to_rgb(f%1,.86,1)
        elif e=='Transición': c=mix(c,s,amount)
        elif e=='Cometa': c=mix(s,c,max(0,1-(f%1)*5))
        elif e=='RT fabricante 4':
            # Starlight: custom approximation, independent of original driver.
            star=(f+POSITIONS[key][0]*.173+POSITIONS[key][1]*.297)%1
            spark=max(0,1-abs(star-.5)*9)
            c=tuple(v*(.12+.88*spark) for v in c)
        elif e=='RT fabricante 7': c=tuple(v*(.08+.92*amount) for v in c)
        elif e=='Apagado': c=(0,0,0)
        result[key]=hexrgb(tuple(v*brightness for v in c))
    return result

def base_colors(profile):
    """One static palette, not a sampled animation or a modified preset."""
    p=validate_profile(profile)
    gain=p['brightness']/5
    if p['mode']=='Personalizado':
        source={k:('#000000' if r['effect']=='Apagado' else r['color']) for k,r in p['keys'].items()}
    else:
        source={k:('#000000' if p['mode'] in ('Apagado','X66: LED Off') else p['global_color']) for k in KEYS}
    return {k:hexrgb(tuple(v*gain for v in rgb(c))) for k,c in source.items()}

def zone_keys(zone):
    if zone not in ('Izquierda','Centro','Derecha'):raise ValueError('Zona desconocida')
    return tuple(k for k,(_,_,r) in KEY_MAP.items() if ('Izquierda' if r[0]+r[2]/2<272 else 'Centro' if r[0]+r[2]/2<520 else 'Derecha')==zone)

def apply_gradient(profile, keys, first, last, axis='horizontal'):
    """A discrete gradient across selected physical key centers; no hardware writes."""
    if axis not in ('horizontal','vertical'):raise ValueError('Dirección no válida')
    chosen=set(keys)
    if not chosen or not chosen<=set(KEYS):raise ValueError('Selecciona teclas válidas')
    idx=0 if axis=='horizontal' else 1
    coord={k:KEY_MAP[k][2][idx]+KEY_MAP[k][2][idx+2]/2 for k in chosen}
    lo=min(coord.values());hi=max(coord.values());a,b=rgb(color(first)),rgb(color(last))
    for k,v in coord.items():profile['keys'][k]=rule(hexrgb(mix(a,b,(v-lo)/(hi-lo) if hi>lo else 0)))
    profile['mode']='Personalizado';profile['brightness']=5

def preset(profile,name):
    """Replace the current design with a named editable palette."""
    profile['mode']='Personalizado'
    for k,(x,y,w) in POSITIONS.items():
        if name=='RGB por zonas':
            r=KEY_MAP[k][2];center=r[0]+r[2]/2
            profile['keys'][k]=rule('#FF0000' if center<272 else '#00FF00' if center<520 else '#0000FF')
        elif name=='Nebulosa':
            c=hexrgb(colorsys.hsv_to_rgb((.67+x/90+y/80)%1,.68,1))
            profile['keys'][k]=rule(c,'#17EADB','Transición',2,int(x*15+y*25))
        elif name=='Gaming':
            c='#FF623E' if k in ('W','A','S','D','Space','Shift L','Ctrl L','←','↑','↓','→') else '#102945'
            profile['keys'][k]=rule(c)
        elif name=='Aurora':
            profile['keys'][k]=rule('#37E8B5','#5C68FF','Transición',2,int(x*12+y*18))
        elif name=='Arcoíris':
            profile['keys'][k]=rule('#FFFFFF','#000000','Arcoíris',2,int(x*20+y*15))
        else: profile['keys'][k]=rule()
