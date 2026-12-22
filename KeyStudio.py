"""KeyStudio 0.1 — native Windows desktop editor and read-only HID diagnosis."""
import argparse
import math
import os
import queue
import sys
import threading
import time
from pathlib import Path
import tkinter as tk
from tkinter import ttk, colorchooser, filedialog, messagebox, simpledialog

import engine as E
import hid_probe as H
import capture_rgb as C
import official_profile as O
import x66_rgb as X
import KeyStudio_RGB as BG
import troubleshoot as T
import radio_spectrum as RS
import shutdown_rgb as Shutdown
from layout_x66 import KEY_MAP, DEVICE

VERSION='0.10.23'
BASE=Path(os.environ.get('LOCALAPPDATA') or (Path.home()/'.config'))/'KeyStudio'
SESSION=BASE/'session.json'
PREFS=BASE/'appearance.json'
SAVED_PRESETS=BASE/'presets.json'
INITIAL_PRESETS=Path(__file__).resolve().with_name('presets_initial.json')

THEMES={
    'Oscuro':{'bg':'#10141F','panel':'#191F2D','field':'#252D3C','muted':'#96A6BD','border':'#354052','text':'#EFF5FF','accent':'#55E0B9','icon':'#55E0B9','keyboard':'#0B0F17','key':'#242C39'},
    'Claro':{'bg':'#EAF0F5','panel':'#FFFFFF','field':'#E4EAF0','muted':'#526376','border':'#BCCAD5','text':'#172335','accent':'#197B68','icon':'#197B68','keyboard':'#CCD5E0','key':'#F4F7FB'}
}

def load_prefs():
    default={'theme':'Oscuro','text':None,'accent':None,'icon':None,'icons':True}
    try:
        d=E.read_json(PREFS)
        if d.get('theme') in THEMES: default['theme']=d['theme']
        for key in ('text','accent','icon'):
            if d.get(key): default[key]=E.color(d[key])
        default['icons']=bool(d.get('icons',True))
    except (OSError,ValueError,TypeError,AttributeError): pass
    return default

def load_named_presets():
    profiles={}
    for path in (INITIAL_PRESETS,SAVED_PRESETS):
        try:
            entries=E.read_json(path)
            for n,v in entries.items():profiles[str(n)[:80]]=E.validate_profile(v)
        except (OSError,ValueError,TypeError,KeyError,AttributeError):pass
    return profiles

def get_profile():
    try: return E.validate_profile(E.read_json(SESSION))
    except (OSError,ValueError,TypeError,KeyError,AttributeError,OverflowError): 
        p=E.new_profile()
        E.preset(p,'Aurora')
        return p

def radio_profile(profile):
    """Return a radio-compatible copy; original wired presets are not altered."""
    p=E.validate_profile(profile)
    if p['mode'] not in ('Personalizado','Fijo','Apagado')+E.OFFICIAL_MODES:
        p['mode']='Personalizado'
    p['animation_palette']=[]
    for k,r in p['keys'].items():
        p['keys'][k]=E.rule(r['color'],r['secondary'],'Apagado' if r['effect']=='Apagado' else 'Fijo')
    return p

def integrated_profile(profile, mode):
    """Use the exact captured native header and discard any custom palette."""
    p=E.validate_profile(profile)
    native=E.OFFICIAL_MODES.index(mode)
    header=X.NATIVE_HEADERS[native]
    p.update(mode=mode,global_color='#'+header[1:4].hex().upper(),
             brightness=header[9],speed=max(1,header[10]),
             colorful=bool(header[8]),direction=header[11] if header[11] in (2,3) else 2,
             animation_palette=[])
    return p

STATIC_SWATCHES=(('Blanco','#FFFFFF'),('Rojo','#FF0000'),('Naranja','#FF8000'),
                  ('Amarillo','#FFFF00'),('Verde','#00FF00'),('Cian','#00FFFF'),
                  ('Azul','#0000FF'),('Violeta','#8000FF'))

def contrast(c):
    r,g,b=E.rgb(c)
    return '#111820' if r*.299+g*.587+b*.114>.58 else '#F6F7FF'


# Neutral key artwork for the independent public distribution.
CAP_PATTERNS={}
def light_blend(base,color,amount):
    return '#'+''.join(f'{round(int(base[i:i+2],16)*(1-amount)+int(color[i:i+2],16)*amount):02x}' for i in (1,3,5))

class ColorDialog(simpledialog.Dialog):
    """HEX is shown only in this editing dialog, never as a color swatch label."""
    def __init__(self,parent,initial,title):
        self.initial=E.color(initial)
        super().__init__(parent,title)
    def body(self,parent):
        self.var=tk.StringVar(value=self.initial)
        self.preview=tk.Label(parent,text='Vista previa',width=22,height=3)
        self.preview.pack(fill='x',pady=6)
        row=ttk.Frame(parent);row.pack(fill='x',pady=5)
        ttk.Label(row,text='HEX').pack(side='left',padx=4)
        entry=ttk.Entry(row,textvariable=self.var,width=14);entry.pack(side='left',padx=5)
        ttk.Button(row,text='Paleta...',command=self.palette).pack(side='left')
        self.var.trace_add('write',lambda *_:self.refresh())
        self.refresh()
        return entry
    def refresh(self):
        try:c=E.color(self.var.get().strip())
        except ValueError:return
        self.preview.configure(bg=c,fg=contrast(c))
    def palette(self):
        try:initial=E.color(self.var.get().strip())
        except ValueError:initial=self.initial
        _,c=colorchooser.askcolor(initial,parent=self,title='Seleccionar color')
        if c:self.var.set(c.upper())
    def validate(self):
        try:self.result=E.color(self.var.get().strip());return True
        except ValueError:
            messagebox.showerror('HEX inválido','Escribe un color con el formato #RRGGBB.',parent=self)
            return False

class Studio:
    def __init__(self,root):
        self.root=root
        self.profile=get_profile()
        self.editor_kind='usb'
        self.editor_profiles={}
        for kind in ('usb','radio'):
            try: draft=E.validate_profile(E.read_json(BASE/('session_'+kind+'.json')))
            except (OSError,ValueError,TypeError,KeyError,AttributeError):draft=E.validate_profile(self.profile)
            self.editor_profiles[kind]=radio_profile(draft) if kind=='radio' else draft
        self.profile=self.editor_profiles['usb']
        self.music_save_job=None
        self.first_connection=True
        self.named_presets=load_named_presets()
        self.prefs=load_prefs()
        self.palette={}
        self.selected={'W'}
        self.elapsed=0
        self.official=None
        self.live_colors=None
        self.ack_colors=None
        self.live_stop=threading.Event()
        self.initial_sync_pending=True
        self.live_fallback=False
        self.hardware_busy=False
        self.repair_running=False
        self.shutdown_running=False
        self.repair_blocked=False
        self.repair_connection=None
        self.repair_error_token=None
        self.repair_result=None
        self.rgb_process=None
        self.last_tick=time.monotonic()
        self.last_draw=None
        self.playing=True
        self.pending=False
        self.in_sync=False
        self.scan_result={'devices':[],'error':None}
        self.queue=queue.Queue()
        self.driver_folder=None
        self.panels=[]
        self.labels=[]
        self.canvases=[]
        self.hit={}
        self.root.title('KeyStudio • ATTACK SHARK X66')
        self.root.geometry('1180x790')
        self.root.minsize(760,550)
        if sys.platform=='win32':self.root.state('zoomed')
        self.root.protocol('WM_DELETE_WINDOW',self.close)
        self.style=ttk.Style(root)
        self.style.theme_use('clam')
        self.build()
        self.apply_theme()
        self.sync_profile()
        self.refresh_devices()
        self.root.after(100,self.tick)
        self.root.after(200,self.poll)
        self.root.after(10000,self.auto_refresh)

    def label(self,parent,text='',size=10,muted=False,weight='normal',**kwargs):
        obj=tk.Label(parent,text=text,font=('Segoe UI',size,weight),anchor='w',**kwargs)
        self.labels.append((obj,'muted' if muted else 'text'))
        return obj

    def panel(self,parent,**kw):
        obj=tk.Frame(parent,**kw)
        self.panels.append(obj)
        return obj

    def button(self,p,text,fn,accent=False,**kwargs):
        return ttk.Button(p,text=text,command=fn,style='Accent.TButton' if accent else 'TButton',**kwargs)

    def color_button(self,p,label,value,fn,width=12):
        w=ttk.Button(p,text=label,command=fn,width=width)
        w._swatch_name='Swatch'+str(id(w))+'.TButton'
        w.configure(style=w._swatch_name)
        self.set_swatch(w,value)
        return w

    def set_swatch(self,w,value):
        value=E.color(value)
        fg=contrast(value)
        st=w._swatch_name
        self.style.configure(st,background=value,foreground=fg,bordercolor='#667384',padding=(7,5))
        self.style.map(st,background=[('disabled',value),('active',value),('pressed',value)],
                       foreground=[('disabled',fg),('active',fg),('pressed',fg)])

    def combobox(self,p,var,values,width=18):
        return ttk.Combobox(p,textvariable=var,values=values,width=width,state='readonly')

    def build(self):
        top=self.panel(self.root,padx=22,pady=13)
        top.pack(fill='x')
        self.logo=tk.Canvas(top,width=46,height=46,highlightthickness=0)
        self.logo.pack(side='left',padx=(0,13))
        title=self.panel(top)
        title.pack(side='left')
        self.label(title,'KeyStudio',22,weight='bold').pack(anchor='w')
        self.label(title,'STUDIO  /  ATTACK SHARK X66',10,muted=True).pack(anchor='w')
        info=self.panel(top)
        info.pack(side='right',padx=8)
        self.status=self.label(info,'Buscando teclado…',12,weight='bold')
        self.status.pack(anchor='e')
        self.status_detail=self.label(info,'Consulta HID de solo lectura',10,muted=True)
        self.status_detail.pack(anchor='e')
        self.button(top,'Detectar',self.refresh_devices).pack(side='right',padx=12)
        self.note=ttk.Notebook(self.root)
        self.note.pack(fill='both',expand=True,padx=18,pady=(8,0))
        self.tab_usb=self.panel(self.note,padx=14,pady=12)
        self.tab_radio=self.panel(self.note,padx=14,pady=12)
        self.tab_edit=self.tab_usb
        self.tab_appearance=self.panel(self.note,padx=23,pady=20)
        self.tab_diag=self.panel(self.note,padx=20,pady=15)
        self.note.add(self.tab_usb,text='USB-C · Iluminación')
        self.note.add(self.tab_radio,text='2.4 GHz · Iluminación')
        self.note.add(self.tab_appearance,text='Apariencia')
        self.note.add(self.tab_diag,text='Diagnóstico')
        self.build_edit()
        self.note.bind('<<NotebookTabChanged>>',self.editor_changed)
        self.note.bind('<Button-1>',self.connection_tab_click,add='+')
        self.root.after(300,self.background_status)
        self.build_appearance()
        self.build_diag()
        footer=self.panel(self.root,padx=20,pady=7)
        footer.pack(fill='x')
        self.label(footer,'Proyecto de JUR4N · desarrollo asistido por IA',9,muted=True).pack(side='left')
        self.footer=self.label(footer,'v'+VERSION+'  •  Editor y diagnóstico',9,muted=True)
        self.footer.pack(side='right')

    def connection_tabs(self):
        names={n for n,_ in H.rgb_channels(self.scan_result.get('devices',[]))}
        usb='USB-C RGB' in names
        radio=any(n.startswith('2.4 GHz') for n in names) and not usb
        return usb,radio

    def connection_tab_click(self,event):
        try:tab=self.note.index('@%d,%d'%(event.x,event.y))
        except tk.TclError:return
        if tab not in (0,1):return
        allowed=self.connection_tabs()[tab]
        if not allowed:
            name='USB-C' if tab==0 else '2.4 GHz (receptor USB)'
            messagebox.showinfo('Conexión necesaria','Conecta el X66 mediante '+name+' para acceder a esa sección.',parent=self.root)
            return 'break'

    def refresh_connection_tabs(self):
        usb,radio=self.connection_tabs()
        if self.hardware_busy or self.repair_running:return
        target=self.tab_usb if usb else (self.tab_radio if radio else self.tab_diag)
        for tab,enabled in ((self.tab_usb,usb),(self.tab_radio,radio)):
            if enabled:self.note.tab(tab,state='normal')
        current=self.note.select()
        if current in (str(self.tab_usb),str(self.tab_radio)) and current!=str(target):
            self.note.select(target)
            self.editor_changed()
        for tab,enabled in ((self.tab_usb,usb),(self.tab_radio,radio)):
            self.note.tab(tab,state='normal' if enabled else 'disabled')

    def editor_changed(self,event=None):
        tab=self.note.select()
        kind='usb' if tab==str(self.tab_usb) else ('radio' if tab==str(self.tab_radio) else None)
        if kind is None or kind==self.editor_kind:return
        if self.hardware_busy or self.repair_running:
            if not self.live_stop.is_set():self.stop_live()
            self.note.select(self.tab_edit)
            return
        if self.music_save_job is not None:self.save_music_settings()
        self.editor_profiles[self.editor_kind]=E.validate_profile(self.profile)
        self.autosave()
        self.stop_live()
        self.official=self.ack_colors=None
        for child in self.tab_edit.winfo_children():child.destroy()
        self.panels=[w for w in self.panels if w.winfo_exists()]
        self.labels=[(w,r) for w,r in self.labels if w.winfo_exists()]
        self.editor_kind=kind
        self.tab_edit=self.tab_usb if kind=='usb' else self.tab_radio
        self.profile=E.validate_profile(self.editor_profiles[kind])
        self.last_draw=None
        self._render_geometry=None
        self.elapsed=0
        self.build_edit()
        self.apply_theme()
        self.sync_profile()
        self.update_connection_banner()

    def connection_ready(self):
        names={n for n,_ in H.rgb_channels(self.scan_result.get('devices',[]))}
        return ('USB-C RGB' in names) if self.editor_kind=='usb' else self.wireless_only()

    def update_connection_banner(self):
        self.connection_banner.configure(text=('Conexión detectada. Editor listo.' if self.connection_ready() else
            ('Conecta el X66 por USB-C para aplicar estos diseños.' if self.editor_kind=='usb' else 'Conecta el receptor 2.4 GHz (sin USB-C) para aplicar estos diseños.')))

    def build_edit(self):
        # Keep the entire editor accessible at small window sizes and high DPI.
        # A single scroll surface avoids clipping the bottom controls or nesting
        # scrollbars inside the keyboard preview.
        host=self.tab_edit
        host.grid_rowconfigure(0,weight=1)
        host.grid_columnconfigure(0,weight=1)
        self.edit_scroll=tk.Canvas(host,highlightthickness=0,borderwidth=0)
        self.edit_scroll.grid(row=0,column=0,sticky='nsew')
        self.edit_vbar=ttk.Scrollbar(host,orient='vertical',command=self.edit_scroll.yview)
        self.edit_vbar.grid(row=0,column=1,sticky='ns')
        self.edit_hbar=ttk.Scrollbar(host,orient='horizontal',command=self.edit_scroll.xview)
        self.edit_hbar.grid(row=1,column=0,sticky='ew')
        self.edit_scroll.configure(yscrollcommand=self.edit_vbar.set,xscrollcommand=self.edit_hbar.set)
        p=self.panel(self.edit_scroll,padx=3,pady=2)
        self.edit_body=p
        self.edit_window=self.edit_scroll.create_window(0,0,window=p,anchor='nw')
        self.edit_scroll.bind('<Configure>',self.resize_editor)
        p.bind('<Configure>',lambda _:self.edit_scroll.configure(scrollregion=self.edit_scroll.bbox('all')))
        self.connection_banner=self.label(p,'USB-C · RGB individual y efectos en vivo' if self.editor_kind=='usb' else '2.4 GHz · colores fijos y efectos nativos',10,muted=True)
        self.connection_banner.pack(anchor='w',pady=(0,5))
        toolbar=self.panel(p)
        toolbar.pack(fill='x',pady=(0,10))
        self.name_var=tk.StringVar()
        self.label(toolbar,'Perfil',11,weight='bold').pack(side='left')
        entry=ttk.Entry(toolbar,textvariable=self.name_var,width=23)
        entry.pack(side='left',padx=(8,10))
        self.name_var.trace_add('write',lambda *_:self.update_name())
        self.button(toolbar,'Nuevo',self.new).pack(side='left',padx=3)
        self.button(toolbar,'Abrir',self.open_profile).pack(side='left',padx=3)
        self.button(toolbar,'Guardar en PC',self.save_profile,True).pack(side='left',padx=3)
        self.hw_save=self.button(toolbar,'Aplicar al teclado',self.write_fixed)
        self.hw_save.pack(side='right')
        official=self.panel(p)
        official.pack(fill='x',pady=(0,7))
        self.button(official,'Ver perfil oficial',self.import_official,True).pack(side='left')
        self.button(official,'Volver a mi diseño',self.exit_official).pack(side='left',padx=5)
        self.live_btn=self.button(official,'Sincronizar RGB actual',self.sync_current_rgb,True)
        if self.editor_kind=='usb':self.live_btn.pack(side='left',padx=5)
        self.official_status=self.label(p,'El perfil oficial se lee de Windows, no de la memoria del X66.' if self.editor_kind=='usb' else '2.4 GHz: vista del diseño; el receptor no devuelve una lectura física de LEDs.',9,muted=True,wraplength=770,justify='left')
        self.official_status.pack(anchor='w',pady=(0,7))
        bgrow=self.panel(p);bgrow.pack(fill='x',pady=(0,5))
        self.bg_start=self.button(bgrow,'Animar en segundo plano',self.activate_animation,True)
        if self.editor_kind=='usb':self.bg_start.pack(side='left',padx=(0,5))
        self.bg_stop=self.button(bgrow,'Detener animacion',self.stop_background)
        self.bg_stop.pack(side='left',padx=5)
        self.bg_status=self.label(bgrow,'Motor RGB detenido',9,muted=True)
        self.bg_status.pack(side='left',padx=8)
        modes=self.panel(p)
        modes.pack(fill='x',pady=(0,8))
        self.label(modes,'Diseño propio',10,weight='bold').pack(side='left')
        self.mode_var=tk.StringVar()
        self.design_var=tk.StringVar()
        self.native_var=tk.StringVar()
        mode=self.combobox(modes,self.design_var,tuple(m for m in E.MODES if m not in E.OFFICIAL_MODES) if self.editor_kind=='usb' else ('Personalizado','Fijo','Apagado'),18)
        mode.pack(side='left',padx=(6,10))
        mode.bind('<<ComboboxSelected>>',lambda _:self.choose_design())
        self.global_primary=self.color_button(modes,'Principal','#55E0B9',lambda:self.pick_global('global_color'),10)
        self.global_primary.pack(side='left',padx=3)
        self.global_secondary=self.color_button(modes,'Secundario','#785BFF',lambda:self.pick_global('global_secondary'),10)
        if self.editor_kind=='usb':self.global_secondary.pack(side='left',padx=3)
        self.label(modes,'Brillo',10).pack(side='left',padx=(12,2))
        self.brightness=tk.IntVar()
        br=ttk.Spinbox(modes,from_=0,to=5,textvariable=self.brightness,width=3,state='readonly',command=self.change_global)
        br.pack(side='left',padx=2);self.br_spin=br
        self.label(modes,'Vel.',10).pack(side='left',padx=(9,2))
        self.speed=tk.IntVar()
        sp=ttk.Spinbox(modes,from_=1,to=5,textvariable=self.speed,width=3,state='readonly',command=self.change_global)
        sp.pack(side='left',padx=2);self.sp_spin=sp
        self.play_button=self.button(modes,'Pausar',self.play)
        self.play_button.pack(side='right',padx=3)
        integrated=self.panel(p);integrated.pack(fill='x',pady=(6,4))
        self.label(integrated,'Estilo integrado del X66',12,weight='bold').pack(side='left')
        native=self.combobox(integrated,self.native_var,E.OFFICIAL_NAMES,18)
        native.pack(side='left',padx=8)
        native.bind('<<ComboboxSelected>>',lambda _:self.choose_integrated())
        self.button(integrated,'Restablecer estilo',self.choose_integrated).pack(side='left',padx=3)
        static=self.panel(p);static.pack(fill='x',pady=(0,4))
        self.label(static,'Colores fijos',10,muted=True).pack(side='left',padx=(0,7))
        for name,value in STATIC_SWATCHES:
            self.color_button(static,name,value,lambda value=value:self.choose_static(value),7).pack(side='left',padx=2)
        native_row=self.panel(p);native_row.pack(fill='x',pady=(0,5))
        self.colorful_var=tk.BooleanVar(value=True)
        self.colorful_cb=ttk.Checkbutton(native_row,text='Multicolor nativo',variable=self.colorful_var,command=self.change_global)
        self.colorful_cb.pack(side='left',padx=5)
        self.label(native_row,'Dirección',10).pack(side='left',padx=5)
        self.direction_var=tk.StringVar(value='Arriba')
        self.direction_cb=self.combobox(native_row,self.direction_var,('Arriba','Abajo'),12)
        self.direction_cb.pack(side='left',padx=3);self.direction_cb.bind('<<ComboboxSelected>>',lambda _:self.change_global())
        self.palette_btn=self.button(native_row,'Paleta personalizada',self.edit_animation_palette)
        if self.editor_kind=='usb':self.palette_btn.pack(side='left',padx=5)
        self.canvas=tk.Canvas(p,height=305,highlightthickness=0)
        self.canvas.pack(fill='x',pady=(0,10))
        self.canvas.bind('<Configure>',lambda _:self.draw(force=True))
        self.canvas.bind('<Button-1>',self.key_click)
        lower=self.panel(p)
        lower.pack(fill='x')
        lower.grid_columnconfigure(0,weight=5)
        lower.grid_columnconfigure(1,weight=4)
        edit=self.panel(lower,padx=9,pady=5)
        edit.grid(row=0,column=0,sticky='nsew',padx=(0,10))
        self.selection_label=self.label(edit,'Selección',13,weight='bold')
        self.selection_label.pack(anchor='w')
        select=self.panel(edit)
        select.pack(fill='x',pady=4)
        for name,keys in [('Todas',E.KEYS),('WASD','W A S D'.split()),('Flechas',['↑','←','↓','→']),('Ninguna',[])]:
            self.button(select,name,lambda keys=keys:self.select(keys)).pack(side='left',padx=(0,5))
        zones=self.panel(edit);zones.pack(fill='x',pady=2)
        for zone in ('Izquierda','Centro','Derecha'):
            self.button(zones,zone,lambda zone=zone:self.select(E.zone_keys(zone))).pack(side='left',padx=(0,4))
        opts=self.panel(edit)
        opts.pack(fill='x',pady=4)
        self.effect_var=tk.StringVar(value='Fijo')
        self.combobox(opts,self.effect_var,E.EFFECTS if self.editor_kind=='usb' else ('Fijo','Apagado'),15).pack(side='left',padx=(0,5))
        self.primary='#55E0B9';self.secondary='#785BFF'
        self.primary_button=self.color_button(opts,'Principal',self.primary,lambda:self.pick_rule('primary'),10)
        self.primary_button.pack(side='left',padx=3)
        self.secondary_button=self.color_button(opts,'Secundario',self.secondary,lambda:self.pick_rule('secondary'),10)
        self.secondary_button.pack(side='left',padx=3)
        timing=self.panel(edit)
        timing.pack(fill='x',pady=4)
        timing_details=self.panel(timing)
        if self.editor_kind=='usb':timing_details.pack(side='left')
        self.label(timing_details,'Velocidad',10).pack(side='left')
        self.rule_speed=tk.IntVar(value=3)
        ttk.Spinbox(timing_details,from_=1,to=5,textvariable=self.rule_speed,width=4,state='readonly').pack(side='left',padx=5)
        self.label(timing_details,'Fase (°)',10).pack(side='left',padx=(9,0))
        self.phase=tk.IntVar(value=0)
        ttk.Spinbox(timing_details,from_=0,to=360,increment=15,textvariable=self.phase,width=5).pack(side='left',padx=5)
        self.button(timing,'Aplicar a selección',self.apply_selection,True).pack(side='right',padx=2)
        gradient_row=self.panel(edit);gradient_row.pack(fill='x',pady=2)
        self.button(gradient_row,'Gradiente horizontal',lambda:self.gradient('horizontal')).pack(side='left',padx=2)
        self.button(gradient_row,'Gradiente vertical',lambda:self.gradient('vertical')).pack(side='left',padx=2)
        self.label(edit,'Clic: una tecla  •  Ctrl + clic: multiselección',9,muted=True).pack(anchor='w')
        right=self.panel(lower,padx=9,pady=5)
        right.grid(row=0,column=1,sticky='nsew')
        self.label(right,'Presets de diseño',13,weight='bold').pack(anchor='w')
        if self.editor_kind=='radio':self.label(right,'Los presets personalizados se adaptan a colores fijos; se conserva el original.',9,muted=True,wraplength=390,justify='left').pack(anchor='w')
        self.named_var=tk.StringVar(value=next(iter(self.named_presets),''))
        presetrow=self.panel(right);presetrow.pack(fill='x',pady=3)
        self.named_combo=self.combobox(presetrow,self.named_var,tuple(self.named_presets),22);self.named_combo.pack(side='left',fill='x',expand=True)
        self.button(presetrow,'Cargar',self.load_named).pack(side='left',padx=3)
        self.button(right,'Guardar diseño como preset',self.save_named).pack(fill='x',pady=3)
        self.button(right,'Importar perfil de ATTACK SHARK (.xml)',self.import_shark,True).pack(fill='x',pady=3)
        for n,items in enumerate([('Aurora','Nebulosa'),('Gaming','Arcoíris'),('RGB por zonas',)]):
            row=self.panel(right)
            row.pack(fill='x',pady=3)
            for name in items:
                self.button(row,name,lambda name=name:self.set_preset(name)).pack(side='left',fill='x',expand=True,padx=3)
        self.label(right,'Iluminación ambiental',13,weight='bold').pack(anchor='w',pady=(12,3))
        self.button(right,'Colores del fondo de Windows',lambda:self.ambient_image(True),True).pack(fill='x',pady=3)
        self.button(right,'Diseño desde una imagen',lambda:self.ambient_image(False)).pack(fill='x',pady=3)
        self.ambilight_button=self.button(right,'Ambilight · pantalla en tiempo real (USB-C)',self.start_ambilight,True)
        if self.editor_kind=='usb':self.ambilight_button.pack(fill='x',pady=3)
        if self.editor_kind=='usb':self.label(right,'Las 66 teclas reflejan sus regiones de la pantalla principal. Necesita USB-C para colores individuales en vivo; no guarda imágenes ni reescribe memoria.',9,muted=True,wraplength=390,justify='left').pack(anchor='w',pady=3)
        if self.editor_kind=='radio':self.label(right,'Paleta de 66 colores: se prepara en el editor; pulsa Aplicar al teclado para guardarla. Compatible con 2.4 GHz.',9,muted=True,wraplength=390,justify='left').pack(anchor='w',pady=3)
        music_panel=self.panel(right)
        if self.editor_kind=='radio':music_panel.pack(fill='x')
        self.label(music_panel,'Animaciones inalámbricas · barras',12,weight='bold').pack(anchor='w',pady=(8,3))
        cfg=RS.load_settings()
        fg_names={v:k for k,v in RS.RHYTHMS.items()};bg_names={v:k for k,v in RS.BACKGROUNDS.items()}
        self.music_ritmo=tk.StringVar(value=fg_names[cfg['foreground']])
        self.music_fondo=tk.StringVar(value=bg_names[cfg['background']])
        self.music_amplitud=tk.IntVar(value=cfg['amplitude'])
        self.music_brillo=tk.IntVar(value=cfg['brightness'])
        self.music_save_job=None
        for label,var,choices in [('Ritmo musical',self.music_ritmo,tuple(RS.RHYTHMS)),('Color / efecto de fondo',self.music_fondo,tuple(RS.BACKGROUNDS))]:
            self.label(music_panel,label,10).pack(anchor='w',pady=(5,0))
            combo=self.combobox(music_panel,var,choices,22);combo.pack(fill='x',pady=(0,3))
            combo.bind('<<ComboboxSelected>>',lambda event:self.schedule_music_settings())
        for label,var in [('Amplitud musical',self.music_amplitud),('Brillo del fondo',self.music_brillo)]:
            row=self.panel(music_panel);row.pack(fill='x',pady=(5,0))
            self.label(row,label,10).pack(side='left')
            value=self.label(row,f'{var.get()}%',10);value.pack(side='right')
            def change(v,var=var,value=value):
                n=round(float(v));var.set(n);value.configure(text=f'{n}%');self.schedule_music_settings()
            slider=ttk.Scale(music_panel,from_=0,to=100,orient='horizontal',variable=var,command=change)
            slider.pack(fill='x',pady=(0,3))
        self.music_ack_label=self.label(music_panel,'Ajustes listos para el motor.',9,muted=True,wraplength=390,justify='left');self.music_ack_label.pack(anchor='w',pady=3)
        self.label(music_panel,'Amplitud = altura de las barras (6 niveles físicos); brillo = fondo. 0% desactiva su parte. El brillo 1–100% puede tener la misma intensidad física; el firmware limita este ajuste.',9,muted=True,wraplength=390,justify='left').pack(anchor='w',pady=3)
        self.radio_wave=self.button(music_panel,'Onda de barras por 2.4 GHz',lambda:self.start_radio_ambient('wave'))
        self.radio_wave.pack(fill='x',pady=3)
        self.radio_music=self.button(music_panel,'Música del PC por 2.4 GHz',lambda:self.start_radio_ambient('music'))
        self.radio_music.pack(fill='x',pady=3)
        self.label(music_panel,'Onda y reacción al audio por 2.4 GHz. Detén el motor y vuelve a aplicar tu preset para restaurarlo.',9,muted=True,wraplength=390,justify='left').pack(anchor='w',pady=3)

        def bind_wheel(w):
            if not isinstance(w,(ttk.Combobox,ttk.Spinbox,ttk.Entry)):
                w.bind('<MouseWheel>',self.scroll_editor,add='+')
            for child in w.winfo_children():bind_wheel(child)
        bind_wheel(host)

    def ambient_image(self,desktop):
        from ambient import wallpaper_path,image_profile
        try:
            if desktop:path=wallpaper_path()
            else:
                path=filedialog.askopenfilename(title='Seleccionar una imagen',filetypes=[('Imágenes','*.png *.jpg *.jpeg *.bmp *.gif'),('Todos','*.*')],parent=self.root)
                if not path:return
            profile=image_profile(path,'Ambiente de Windows' if desktop else 'Ambiente · '+Path(path).stem[:60])
        except Exception as exc:messagebox.showerror('Iluminación ambiental',str(exc),parent=self.root);return
        self.profile=profile;self.sync_profile();self.autosave()
        self.official_status.configure(text='66 colores preparados desde la imagen. Aplica al X66 o guarda como preset; no se ha escrito aún.')

    def start_ambilight(self):
        if self.editor_kind!='usb' or not self.connection_ready():return
        if self.hardware_busy or self.background_active() or self.repair_running or self.repair_blocked:return
        if self.wireless_only():
            messagebox.showinfo('Ambilight','La coincidencia RGB individual en vivo requiere USB-C. El receptor solo ha confirmado colores fijos y alturas de barras en vivo.',parent=self.root);return
        if not messagebox.askyesno('Ambilight','¿Reflejar la pantalla principal en el teclado por USB-C? Solo se procesan colores en memoria; no se graban imágenes ni se envían fuera de tu PC. El motor permanece al cerrar la ventana; pulsa Detener animación para terminar.',parent=self.root):return
        try:
            self.exit_official();self.rgb_process=BG.start(self.profile,screen_effect=True)
            self.bg_status.configure(text='Iniciando Ambilight...')
        except Exception as ex:messagebox.showerror('Ambilight',str(ex),parent=self.root)

    def current_music_settings(self):
        return dict(foreground=RS.RHYTHMS[self.music_ritmo.get()],background=RS.BACKGROUNDS[self.music_fondo.get()],amplitude=self.music_amplitud.get(),brightness=self.music_brillo.get())

    def schedule_music_settings(self):
        # Throttle rather than debounce: dragging publishes intermediate values.
        if hasattr(self,'music_ack_label'):self.music_ack_label.configure(text='Actualizando ajustes...')
        if self.music_save_job is None:self.music_save_job=self.root.after(50,self.save_music_settings)

    def save_music_settings(self):
        if self.music_save_job is not None:
            self.root.after_cancel(self.music_save_job);self.music_save_job=None
        try:RS.save_settings(self.current_music_settings())
        except OSError:
            self.music_save_job=self.root.after(100,self.save_music_settings)

    def start_radio_ambient(self,kind):
        if self.editor_kind!='radio' or not self.connection_ready():return
        if self.hardware_busy or self.background_active() or self.repair_running or self.repair_blocked:return
        if not self.wireless_only():
            messagebox.showinfo('Laboratorio 2.4 GHz','Conecta el receptor X66 y despierta el teclado.',parent=self.root);return
        audio='Lee solo el audio de salida WASAPI, en memoria, sin micrófono, sin grabar ni enviar sonido. ' if kind=='music' else ''
        if not messagebox.askyesno('Laboratorio 2.4 GHz',audio+'Canal musical del X66 con los ajustes seleccionados. No escribe tablas persistentes ni firmware. ¿Activar el motor? Puedes detenerlo aquí y volver a aplicar tu preset.',parent=self.root):return
        try:
            self.save_music_settings();self.exit_official();self.rgb_process=BG.start(self.profile,radio_effect=kind)
            self.bg_status.configure(text='Iniciando laboratorio 2.4 GHz...')
        except Exception as exc:messagebox.showerror('Laboratorio 2.4 GHz',str(exc),parent=self.root)

    def resize_editor(self,event):
        width=max(event.width,self.edit_body.winfo_reqwidth())
        self.edit_scroll.itemconfigure(self.edit_window,width=width)
        self.canvas.configure(height=max(270,min(375,round(width*.32))))
        self.edit_scroll.configure(scrollregion=self.edit_scroll.bbox('all'))

    def scroll_editor(self,event):
        if event.delta:
            steps=max(1,abs(event.delta)//120)
            self.edit_scroll.yview_scroll(-steps if event.delta>0 else steps,'units')
            return 'break'

    def import_official(self,silent=False,reason=''):
        self.stop_live()
        self.ack_colors=None
        try:
            settings=O.read()
        except (OSError,ValueError,O.sqlite3.Error) as exc:
            self.official_status.configure(text=(reason+' ' if reason else '')+'No se pudo recuperar el perfil guardado: '+str(exc))
            if not silent:messagebox.showerror('Perfil oficial',str(exc),parent=self.root)
            return
        self.official=settings
        self.elapsed=0
        flavor='multicolor' if settings['colorful'] else 'color fijo'
        self.official_status.configure(text=(reason+' ' if reason else '')+f"Perfil guardado en Windows: {settings['effect']} · {flavor} · brillo {settings['brightness']}/5 · velocidad {settings['speed']}/5. Vista aproximada; no es lectura en vivo.")
        self.draw(force=True)

    def exit_official(self):
        self.initial_sync_pending=False
        self.stop_live()
        self.official=None
        self.ack_colors=None
        self.official_status.configure(text='Editando tu diseño. Los cambios de esta vista no se envían al teclado.')
        self.draw(force=True)

    def stop_live(self):
        self.live_stop.set()
        self.live_fallback=False
        self.live_colors=None
        self.live_btn.configure(text='Sincronizar RGB actual')

    def sync_current_rgb(self,automatic=False):
        """Read the device if supported; never present a stored effect as measured RGB."""
        if self.repair_running:return
        if self.hardware_busy:
            if not automatic and not self.live_stop.is_set():self.stop_live()
            return
        names={name for name,_ in H.rgb_channels(self.scan_result.get('devices',[]))}
        if self.editor_kind=='usb' and 'USB-C RGB' in names and not self.background_active():
            self.live_fallback=True
            self.toggle_live()
        elif self.editor_kind=='radio' and self.wireless_only():
            self.import_official(silent=automatic,reason='2.4 GHz: lectura física de LEDs no disponible.')
        elif self.background_active():
            self.official_status.configure(text='Motor RGB activo; se muestra el diseño, no una lectura del firmware.')
        else:
            self.official_status.configure(text='X66 sin canal de lectura RGB detectado. Se muestra el diseño editable.')

    def wireless_only(self):
        names={name for name,_ in H.rgb_channels(self.scan_result.get('devices',[]))}
        return any(n.startswith('2.4 GHz') for n in names) and 'USB-C RGB' not in names

    def background_active(self):
        return BG.running() or (self.rgb_process is not None and self.rgb_process.poll() is None)

    def native_radio_animation(self):
        mode=self.profile['mode']
        return self.wireless_only() and mode in E.OFFICIAL_MODES[2:] and not (mode=='X66: Scrolling' and self.profile.get('animation_palette'))

    def activate_animation(self):
        if self.native_radio_animation():
            # The firmware itself animates wirelessly after one configuration.
            # Never emulate a live stream by repeatedly storing RGB tables.
            self.write_fixed()
        else:self.start_background()

    def start_background(self):
        if self.editor_kind!='usb' or not self.connection_ready():return
        if self.hardware_busy or self.background_active() or self.repair_running or self.repair_blocked:return
        if self.wireless_only():
            messagebox.showinfo('Motor RGB','La animacion personalizada en vivo requiere USB-C. Por 2.4 GHz puedes guardar colores por tecla.',parent=self.root);return
        if self.official is not None or self.live_colors is not None or self.ack_colors is not None:self.exit_official()
        unknown=any(r['effect'] in E.RT_EFFECTS for r in self.profile['keys'].values()) and self.profile['mode']=='Personalizado'
        notice='Los efectos importados del fabricante aun no identificados se muestran con su color base. ' if unknown else ''
        if not messagebox.askyesno('Motor RGB',notice+'Enviar el diseno por USB-C sin modificar firmware? Se mantiene al cerrar la ventana. Puedes detenerlo al volver a abrir KeyStudio. No inicia con Windows.',parent=self.root):return
        try:
            self.rgb_process=BG.start(self.profile)
            self.bg_start.state(['disabled']);self.bg_status.configure(text='Iniciando motor RGB...')
        except Exception as ex:messagebox.showerror('Motor RGB',str(ex),parent=self.root)

    def stop_background(self):
        try:BG.stop()
        except Exception as ex:messagebox.showerror('Motor RGB',str(ex),parent=self.root)

    def background_status(self):
        s=BG.status();active=self.background_active()
        if not active:self.rgb_process=None
        if BG.running(s):
            label=('Conectando' if s.get('state')=='starting' else 'Activo')+' | PID '+str(s.get('pid'))+' | '+str(s.get('profile',''))
        elif active:label='Iniciando motor RGB...'
        elif s.get('state')=='error' and s.get('token')!=self.repair_error_token:label='Detenido: '+str(s.get('message','error'))
        elif self.wireless_only():label='2.4 GHz: efectos nativos y colores fijos; animación por tecla requiere USB-C'
        else:label='Motor RGB detenido'
        self.bg_status.configure(text=label[:95])
        if hasattr(self,'music_ack_label'):
            current=self.current_music_settings()
            applied=s.get('music_settings')
            if active and s.get('music_ack') and applied==current:
                msg=f"X66 confirmó: amplitud {current['amplitude']}% | fondo {current['brightness']}%"
                if current['brightness']==0:msg+=' (fondo apagado)'
            elif active and 'radio)' in str(s.get('profile','')):msg='Esperando confirmación de los ajustes del X66...'
            else:msg='Ajustes listos para el motor.'
            self.music_ack_label.configure(text=msg)
        blocked=self.repair_running or self.repair_blocked
        radio_native=self.native_radio_animation()
        self.bg_start.configure(text='Activar efecto 2.4 GHz' if radio_native else 'Animar en segundo plano')
        self.bg_start.state(['disabled'] if not self.connection_ready() or active or self.hardware_busy or (self.wireless_only() and not radio_native) or blocked else ['!disabled'])
        self.bg_stop.state(['!disabled'] if active else ['disabled'])
        if hasattr(self,'radio_wave'):
            state=['!disabled'] if self.wireless_only() and not active and not self.hardware_busy and not blocked else ['disabled']
            self.radio_wave.state(state);self.radio_music.state(state)
        if hasattr(self,'ambilight_button'):
            usb=any(n=='USB-C RGB' for n,_ in H.rgb_channels(self.scan_result.get('devices',[])))
            self.ambilight_button.state(['!disabled'] if usb and not active and not self.hardware_busy and not blocked else ['disabled'])
        # Existing I/O operations also use the cross-process RGB mutex.
        if not self.hardware_busy:
            self.hw_save.state(['disabled'] if not self.connection_ready() or active or blocked else ['!disabled'])
            self.live_btn.state(['disabled'] if not self.connection_ready() or active else ['!disabled'])
        if hasattr(self,'repair_enable'):
            ok=bool(self.repair_result and self.repair_result.get('ready')) and not blocked and not active and not self.hardware_busy
            self.repair_enable.state(['!disabled'] if ok else ['disabled'])
        self.root.after(200,self.background_status)

    def toggle_live(self):
        if self.background_active() or self.repair_running:return
        if self.hardware_busy:
            self.stop_live()
            return
        self.official=None
        self.ack_colors=None
        self.hardware_busy=True
        self.live_stop.clear()
        self.live_btn.configure(text='Detener lectura')
        self.hw_save.state(['disabled'])
        self.official_status.configure(text='Conectando al X66 por USB-C… Cierra el driver oficial también en segundo plano.')
        def worker():
            error=None
            try:
                with X.X66() as dev:
                    while not self.live_stop.is_set():
                        frame=dev.read()
                        if not self.live_stop.is_set():self.queue.put(('live_rgb',frame))
                        if self.live_stop.wait(.12):break
            except Exception as exc:error=exc
            finally:self.queue.put(('live_done',error))
        threading.Thread(target=worker,daemon=True).start()

    def write_fixed(self):
        if not self.connection_ready():return
        expected='USB-C' if self.editor_kind=='usb' else '2.4 GHz'
        if self.hardware_busy or self.background_active() or self.repair_running or self.repair_blocked:return
        applied_profile=E.validate_profile(self.profile)
        mode=self.profile['mode']; native=E.OFFICIAL_MODES.index(mode) if mode in E.OFFICIAL_MODES else None
        animated=(native is None and mode not in ('Fijo','Personalizado','Apagado')) or (mode=='Personalizado' and any(r['effect'] not in ('Fijo','Apagado') for r in self.profile['keys'].values())) or (native==10 and bool(self.profile.get('animation_palette')))
        base_only=False
        if animated:
            if not messagebox.askyesno('Guardar sin animaciones','Este diseño utiliza animaciones propias. El X66 acepta sus colores base por 2.4 GHz sin cable. ¿Guardar SOLO los colores fijos, conservando las animaciones en tu preset de PC? No se enviarán las animaciones individuales.',parent=self.root):return
            native=None
            base_only=True
        brightness=self.profile['brightness'];speed=self.profile['speed'];colorful=self.profile.get('colorful',True);direction=self.profile.get('direction',2)
        colors=E.base_colors(self.profile) if base_only or native is None else E.frame(self.profile,0)
        targets={k:tuple(int(c[i:i+2],16) for i in (1,3,5)) for k,c in colors.items()}
        rgb=tuple(int(self.profile['global_color'][i:i+2],16) for i in (1,3,5))
        label='Colores base (sin animación)' if base_only else (mode if native is None else E.OFFICIAL_NAMES[native]+' (ajustes nativos capturados)')
        args={} if native==0 else ({'rgb':rgb,'brightness':brightness} if native==1 else ({'rgb':rgb,'brightness':brightness,'speed':speed,'colorful':colorful,'direction':direction} if native==10 else {'rgb':rgb if native==4 else None,'brightness':brightness,'speed':speed}))
        experimental=False
        if native is not None and self.wireless_only():
            import wireless_rgb as W
            try:W.native_radio_packet(native,**args)
            except ValueError:
                # Only reuse the existing, validated X66 lighting command
                # with a known native effect; require explicit trial consent.
                try:W.native_radio_packet(native,allow_experimental=True,**args)
                except ValueError as exc:
                    messagebox.showwarning('Modo no compatible',str(exc),parent=self.root);return
                experimental=True
        warning='\n\nEste ajuste nativo aún no se ha verificado por radio. Se enviará una sola configuración RGB conocida, sin modificar firmware. Comprueba visualmente el resultado.' if experimental else ''
        if not base_only and not messagebox.askyesno('Cambiar iluminación',f'¿Aplicar {label} al X66 por {expected}? El efecto anterior se reemplazará. No se modifica el firmware.'+warning,parent=self.root):return
        self.exit_official();self.hardware_busy=True
        self.hw_save.state(['disabled']);self.live_btn.state(['disabled'])
        self.official_status.configure(text='Aplicando iluminación; comprobando respuesta del X66.')
        def worker():
            try:
                with X.X66() as dev:
                    if dev.connection!=expected:raise RuntimeError('La conexión cambió. Selecciona la pestaña correcta y vuelve a detectar.')
                    if native is not None:dev.set_native(native,experimental_radio=experimental,**args)
                    elif mode=='Fijo' and brightness==5 and not base_only:dev.set_verified(1,rgb)
                    else:dev.set_custom(targets)
                    if dev.connection=='2.4 GHz':
                        Shutdown.remember(applied_profile,base_only=base_only,colors=colors if native is None else None)
                        self.queue.put(('write_done',('radio_ack',label,colors if native is None else None)))
                        return
                    time.sleep(.45);frame=dev.read()
                    if native not in (None,0,1):
                        # Reactive modes can be dark or steady until a physical key is pressed.
                        second=dev.read();result=('animated',second,E.OFFICIAL_NAMES[native],second!=frame)
                    else:
                        if native==0:targets_to_check={k:(0,0,0) for k in E.KEYS}
                        elif native==1:targets_to_check={k:tuple(round(v*max(0,brightness-1)/4) for v in rgb) for k in E.KEYS}
                        else:targets_to_check=targets
                        if not all(all(abs(int(frame[k][i:i+2],16)-v)<=5 for i,v in zip((1,3,5),v_rgb)) for k,v_rgb in targets_to_check.items()):raise RuntimeError('No se pudo confirmar el diseño íntegro en las 66 teclas.')
                        result=frame
                Shutdown.remember(applied_profile,base_only=base_only,colors=colors if native is None else None)
                self.queue.put(('write_done',result))
            except Exception as exc:self.queue.put(('write_done',exc))
        threading.Thread(target=worker,daemon=True).start()

    def build_appearance(self):
        p=self.tab_appearance
        self.label(p,'Personaliza tu espacio',21,weight='bold').pack(anchor='w')
        self.label(p,'Cambia el tema y los colores de KeyStudio. Se guardan al instante.',11,muted=True).pack(anchor='w',pady=(4,20))
        row=self.panel(p)
        row.pack(fill='x',pady=8)
        self.label(row,'Tema',12,weight='bold',width=18).pack(side='left')
        self.theme_var=tk.StringVar(value=self.prefs['theme'])
        cb=self.combobox(row,self.theme_var,tuple(THEMES),20)
        cb.pack(side='left')
        cb.bind('<<ComboboxSelected>>',self.theme_changed)
        self.theme_buttons={}
        for key,name in [('text','Texto'),('accent','Color de acento'),('icon','Icono')]:
            row=self.panel(p)
            row.pack(fill='x',pady=8)
            self.label(row,name,12,weight='bold',width=18).pack(side='left')
            b=self.color_button(row,'Elegir color',THEMES[self.prefs['theme']][key],lambda key=key:self.pick_appearance(key))
            b.pack(side='left')
            self.theme_buttons[key]=b
        self.icon_var=tk.BooleanVar(value=self.prefs['icons'])
        ttk.Checkbutton(p,text='Mostrar icono en la cabecera',variable=self.icon_var,command=self.icons_changed).pack(anchor='w',pady=12)
        self.button(p,'Restaurar apariencia del tema',self.reset_appearance,True).pack(anchor='w',pady=14)

    def build_diag(self):
        p=self.tab_diag
        self.label(p,'Conexión y diagnóstico HID',21,weight='bold').pack(anchor='w')
        self.label(p,'USB-C 0C45:8006  •  receptor 2.4 GHz 0C45:FEFE  •  Bluetooth aún no identificado',10,muted=True).pack(anchor='w',pady=(5,10))
        row=self.panel(p);row.pack(fill='x',pady=5)
        self.button(row,'Volver a detectar',self.refresh_devices).pack(side='left',padx=(0,5))
        self.button(row,'Carpeta del driver extraído…',self.choose_driver).pack(side='left',padx=5)
        self.button(row,'Guardar diagnóstico JSON',self.export_diagnostic,True).pack(side='left',padx=5)
        repair_row=self.panel(p);repair_row.pack(fill='x',pady=(5,3))
        self.repair_btn=self.button(repair_row,'Solucionar problemas',self.start_troubleshoot,True)
        self.repair_btn.pack(side='left',padx=(0,5))
        self.repair_enable=self.button(repair_row,'Habilitar animación',self.repair_enable_action)
        self.repair_enable.pack(side='left',padx=5);self.repair_enable.state(['disabled'])
        self.shutdown_button=self.button(repair_row,'Apagar KeyStudio por completo',self.full_shutdown,True)
        self.shutdown_button.pack(side='left',padx=5)
        self.repair_status=self.label(p,'Solucionador: comprueba dependencias, controlador oficial y enlace RGB sin modificar firmware.',9,muted=True,wraplength=800,justify='left')
        self.repair_status.pack(anchor='w',pady=(0,4))
        capture_row=self.panel(p);capture_row.pack(fill='x',pady=3)
        self.button(capture_row,'Importar captura RGB (Wireshark)',self.import_capture,True).pack(side='left')
        self.button(capture_row,'Guía de captura',self.capture_help).pack(side='left',padx=5)
        self.driver_label=self.label(p,'Mapa oficial: 66 teclas y sus índices LED. Se buscarán los XML conocidos.',10,muted=True)
        self.driver_label.pack(anchor='w',pady=5)
        columns=('connection','id','interface','usage','in','out','feature')
        self.tree=ttk.Treeview(p,columns=columns,show='headings',height=10)
        for col,name,width in zip(columns,['Conexión','VID:PID','Interfaz / colección','Usage Page','Entrada','Salida','Feature'],[130,110,140,100,70,70,70]):
            self.tree.heading(col,text=name)
            self.tree.column(col,width=width,minwidth=52,anchor='center')
        self.tree.pack(fill='both',expand=True,pady=(8,10))
        self.diag_details=self.label(p,'Aún no hay resultados.',10,muted=True,wraplength=800,justify='left')
        self.diag_details.pack(anchor='w')
        self.label(p,'Seguridad: consulta de descriptores sin permisos de escritura. No se registran teclas ni se actualiza firmware.',10,muted=True,wraplength=800,justify='left').pack(anchor='w',pady=7)

    def full_shutdown(self):
        if self.shutdown_running or self.repair_running:return
        if self.hardware_busy and self.live_stop.is_set():
            messagebox.showinfo('Apagado completo','Espera a que termine la escritura RGB.',parent=self.root);return
        chosen,source=Shutdown.restoration_choice(self.profile)
        text='Se detendrán todos los procesos propios de KeyStudio, sin cerrar Spotify ni otras aplicaciones.\n\n'
        text+=('Al detener el efecto temporal se restaurará: '+source+'. Si el controlador oficial está abierto, lo dejaremos intacto.' if chosen else source)
        if not messagebox.askyesno('Apagar KeyStudio por completo',text,parent=self.root):return
        self.shutdown_running=True;self.repair_running=True
        self.shutdown_button.state(['disabled']);self.repair_btn.state(['disabled'])
        self.repair_status.configure(text='Deteniendo motor y restaurando iluminación…')
        self.live_stop.set();self.autosave()
        if self.music_save_job is not None:self.save_music_settings()
        def wait_read(deadline):
            if self.hardware_busy and time.monotonic()<deadline:
                self.root.after(100,lambda:wait_read(deadline));return
            def run():
                try:result=Shutdown.full_shutdown(chosen)
                except Exception as exc:result=exc
                self.queue.put(('shutdown_done',result))
            threading.Thread(target=run,daemon=True).start()
        wait_read(time.monotonic()+5)

    def start_troubleshoot(self):
        if self.repair_running:return
        if self.hardware_busy and self.live_stop.is_set():
            messagebox.showinfo('Solucionar problemas','Espera a que termine la escritura RGB y vuelve a intentarlo.',parent=self.root);return
        if not messagebox.askyesno('Solucionar problemas','Se comprobarán las dependencias y el enlace RGB. Si ATTACK SHARK X66 está bloqueando el canal, se cerrará ese proceso identificado (puede perder cambios no guardados del programa oficial). Si falta hidapi, se intentará instalar desde PyPI. No se modificará el firmware ni se cerrarán otras aplicaciones. ¿Continuar?',parent=self.root):return
        self.repair_running=True;self.repair_result=None
        self.repair_btn.state(['disabled']);self.repair_enable.state(['disabled'])
        self.bg_start.state(['disabled']);self.hw_save.state(['disabled'])
        self.repair_status.configure(text='Solucionador: comprobando y reparando...')
        if self.hardware_busy:self.stop_live()
        self._wait_repair(time.monotonic()+8)

    def _wait_repair(self,deadline):
        if self.hardware_busy:
            if time.monotonic()<deadline:self.root.after(150,lambda:self._wait_repair(deadline));return
            self.queue.put(('repair_done',{'ready':False,'connection':None,'notes':['Canal RGB todavía ocupado.'],'steps':['Espera a que termine la lectura o escritura.','Cierra y reabre KeyStudio si persiste.']}));return
        def run():
            try:result=T.solve()
            except Exception as exc:result={'ready':False,'connection':None,'notes':[str(exc)],'steps':['Reabre KeyStudio e inténtalo de nuevo.']}
            self.queue.put(('repair_done',result))
        threading.Thread(target=run,daemon=True).start()

    def finish_repair(self,result):
        self.repair_running=False;self.repair_result=result
        self.repair_blocked=not result.get('ready')
        self.repair_connection=result.get('connection')
        self.repair_btn.state(['!disabled'])
        heading='SOLUCIONADO: canal RGB comprobado.' if not self.repair_blocked else 'NO SOLUCIONADO: requiere intervención.'
        lines=[heading]+result.get('notes',[])
        if result.get('steps'):lines+=['Pasos manuales:']+[f'{i}. {s}' for i,s in enumerate(result['steps'],1)]
        self.repair_status.configure(text=heading+' '+(result.get('notes') or [''])[-1])
        if not self.repair_blocked:
            self.repair_error_token=BG.status().get('token')
            self.repair_enable.configure(text='Aplicar al teclado' if self.repair_connection=='2.4 GHz' else 'Habilitar animación')
        self.refresh_devices(silent=True)
        messagebox.showinfo('Resultado del solucionador','\n'.join(lines),parent=self.root)

    def repair_enable_action(self):
        if self.repair_blocked or self.repair_running or not self.repair_result:return
        self.note.select(self.tab_radio if self.repair_connection=='2.4 GHz' else self.tab_usb)
        self.editor_changed()
        if self.repair_connection=='2.4 GHz':self.write_fixed()
        else:self.start_background()

    def apply_theme(self):
        P=dict(THEMES[self.prefs['theme']])
        for key in ('text','accent','icon'):
            if self.prefs[key]: P[key]=self.prefs[key]
        self.palette=P
        self.root.configure(bg=P['bg'])
        for w in self.panels: w.configure(bg=P['panel'])
        for widget,role in self.labels:
            widget.configure(bg=P['panel'],fg=P[role])
        self.style.configure('.',font=('Segoe UI',10),background=P['panel'],foreground=P['text'])
        self.style.configure('TButton',background=P['field'],foreground=P['text'],bordercolor=P['border'],padding=(9,6))
        self.style.map('TButton',background=[('active',P['border']),('disabled',P['panel'])],foreground=[('disabled',P['muted'])])
        self.style.configure('Accent.TButton',background=P['accent'],foreground=contrast(P['accent']),padding=(9,6),borderwidth=0)
        self.style.map('Accent.TButton',background=[('active',P['accent']),('disabled',P['field'])],foreground=[('disabled',P['muted'])])
        for st in ('TCombobox','TEntry','TSpinbox'):
            self.style.configure(st,fieldbackground=P['field'],background=P['field'],foreground=P['text'],arrowcolor=P['text'],insertcolor=P['text'],bordercolor=P['border'])
            self.style.map(st,fieldbackground=[('readonly',P['field'])],foreground=[('readonly',P['text'])],selectbackground=[('readonly',P['field'])],selectforeground=[('readonly',P['text'])])
        self.root.option_add('*TCombobox*Listbox.background',P['field'])
        self.root.option_add('*TCombobox*Listbox.foreground',P['text'])
        self.style.configure('TCheckbutton',background=P['panel'],foreground=P['text'])
        self.style.map('TCheckbutton',background=[('active',P['panel'])],foreground=[('active',P['text'])])
        self.style.configure('TNotebook',background=P['bg'],borderwidth=0)
        self.style.configure('TNotebook.Tab',background=P['field'],foreground=P['muted'],padding=(18,9))
        self.style.map('TNotebook.Tab',background=[('selected',P['panel'])],foreground=[('selected',P['accent'])])
        self.style.configure('Treeview',background=P['field'],fieldbackground=P['field'],foreground=P['text'],rowheight=30)
        self.style.configure('Treeview.Heading',background=P['panel'],foreground=P['text'])
        self.style.map('Treeview',background=[('selected',P['accent'])],foreground=[('selected',contrast(P['accent']))])
        self.logo.configure(bg=P['panel'])
        self.logo.delete('all')
        logo_file=Path(__file__).resolve().with_name('KeyStudio_logo_48.png')
        if self.prefs['icons'] and not self.prefs.get('icon') and logo_file.is_file():
            self.header_logo=tk.PhotoImage(file=str(logo_file))
            self.logo.create_image(23,23,image=self.header_logo)
        elif self.prefs['icons']:
            self.logo.create_rectangle(3,11,43,35,fill=P['icon'],outline='')
            for x in range(8,40,7):
                for y in (16,22):
                    self.logo.create_rectangle(x,y,x+4,y+3,fill=contrast(P['icon']),outline='')
            self.logo.create_rectangle(14,29,32,31,fill=contrast(P['icon']),outline='')
        else:
            self.logo.create_text(23,23,text='K',fill=P['icon'],font=('Segoe UI',20,'bold'))
        # Real window icon, independent of the header's visibility.
        icon=tk.PhotoImage(width=32,height=32)
        icon.put(P['icon'],to=(2,8,30,25))
        for x in range(5,28,5):
            for y in (11,16): icon.put(contrast(P['icon']),to=(x,y,x+3,y+3))
        icon.put(contrast(P['icon']),to=(10,21,22,23))
        logo_path=Path(__file__).resolve().with_name('KeyStudio_logo_256.png')
        if logo_path.is_file():
            self.window_icon=tk.PhotoImage(file=str(logo_path))
        else:self.window_icon=icon
        self.root.iconphoto(True,self.window_icon)
        ico=Path(__file__).resolve().with_name('KeyStudio.ico')
        if sys.platform=='win32' and ico.is_file():
            try:self.root.iconbitmap(default=str(ico))
            except tk.TclError:pass
        for key,button in self.theme_buttons.items(): self.set_swatch(button,P[key])
        self.canvas.configure(bg=P['keyboard'])
        self.edit_scroll.configure(bg=P['panel'])
        self.draw(force=True)

    def theme_changed(self,_):
        self.prefs.update({'theme':self.theme_var.get(),'text':None,'accent':None,'icon':None})
        self.persist_theme()
    def icons_changed(self):
        self.prefs['icons']=self.icon_var.get()
        self.persist_theme()
    def reset_appearance(self):
        self.prefs.update({'text':None,'accent':None,'icon':None,'icons':True})
        self.icon_var.set(True)
        self.persist_theme()
    def pick_appearance(self,key):
        chosen=ColorDialog(self.root,self.palette[key],'Editar color de '+key).result
        if chosen:
            self.prefs[key]=E.color(chosen)
            self.persist_theme()
    def persist_theme(self):
        try: E.write_json(PREFS,self.prefs)
        except OSError as exc: messagebox.showerror('Apariencia',str(exc),parent=self.root)
        self.apply_theme()

    def sync_profile(self):
        if self.editor_kind=='radio':self.profile=radio_profile(self.profile)
        if self.official or self.live_colors is not None or self.ack_colors is not None: self.exit_official()
        self.in_sync=True
        self.name_var.set(self.profile['name'])
        self.mode_var.set(self.profile['mode'])
        self.brightness.set(self.profile['brightness'])
        self.speed.set(self.profile['speed'])
        self.colorful_var.set(self.profile.get('colorful',True));self.direction_var.set('Arriba' if self.profile.get('direction',2)==2 else 'Abajo')
        self.set_swatch(self.global_primary,self.profile['global_color'])
        self.set_swatch(self.global_secondary,self.profile['global_secondary'])
        self.in_sync=False
        self.native_controls()
        self.sync_selection()
        self.draw(force=True)

    def update_name(self):
        if not self.in_sync:
            self.profile['name']=self.name_var.get().strip()[:80] or 'Mi perfil'

    def select(self,keys):
        self.selected=set(keys)
        self.sync_selection()
        self.draw(force=True)

    def sync_selection(self):
        if self.selected:
            ordered=[key for key in E.KEYS if key in self.selected]
            label=', '.join(ordered[:5])+('…' if len(ordered)>5 else '')
            if len(ordered)==1: label+=f'  ·  LED {KEY_MAP[ordered[0]][1]}'
            self.selection_label.configure(text=f'{len(ordered)} seleccionada(s)  •  {label}')
            rules=[self.profile['keys'][k] for k in ordered]
            r=rules[0]
            self.effect_var.set(r['effect'])
            self.primary=r['color']; self.secondary=r['secondary']
            self.rule_speed.set(r['speed']); self.phase.set(r['phase'])
        else:
            self.selection_label.configure(text='Sin selección')
        self.set_swatch(self.primary_button,self.primary)
        self.set_swatch(self.secondary_button,self.secondary)

    def pick_rule(self,which):
        c=ColorDialog(self.root,getattr(self,which),'Editar color de tecla').result
        if c:
            setattr(self,which,E.color(c))
            self.set_swatch(getattr(self,which+'_button'),E.color(c))

    def apply_selection(self):
        if self.official or self.live_colors is not None or self.ack_colors is not None: self.exit_official()
        if not self.selected:
            messagebox.showinfo('Selecciona teclas','Selecciona una o varias teclas primero.',parent=self.root)
            return
        try: r=E.rule(self.primary,self.secondary,self.effect_var.get(),self.rule_speed.get(),self.phase.get())
        except (ValueError,tk.TclError) as exc:
            messagebox.showerror('Efecto inválido',str(exc),parent=self.root);return
        for k in self.selected: self.profile['keys'][k]=dict(r)
        self.profile['mode']='Personalizado'
        if self.profile['brightness']==0:self.profile['brightness']=5
        self.sync_profile()
        self.autosave()

    def load_named(self):
        name=self.named_var.get()
        if name not in self.named_presets:return
        self.profile=E.validate_profile(self.named_presets[name]);self.sync_profile();self.autosave()
        if any(r['effect'] in E.RT_EFFECTS for r in self.profile['keys'].values()):self.official_status.configure(text='Perfil original importado: colores y códigos reales preservados. Nombres/animaciones RT pendientes de verificar; la vista muestra colores base.')

    def save_named(self):
        name=simpledialog.askstring('Guardar preset','Nombre del preset',initialvalue=self.profile['name'],parent=self.root)
        if not name or not name.strip():return
        name=name.strip()[:80]
        if name in self.named_presets and not messagebox.askyesno('Reemplazar preset','¿Sobrescribir '+name+'?',parent=self.root):return
        design=E.validate_profile(self.profile);design['name']=name;self.named_presets[name]=design
        try:E.write_json(SAVED_PRESETS,self.named_presets)
        except OSError as ex:messagebox.showerror('Guardar preset',str(ex),parent=self.root);return
        self.named_combo.configure(values=tuple(self.named_presets));self.named_var.set(name)

    def import_shark(self):
        paths=filedialog.askopenfilenames(title='Importar iluminación exportada de ATTACK SHARK X66',filetypes=[('Perfiles de iluminación Shark XML','*.xml'),('Todos los archivos','*.*')],parent=self.root)
        if not paths:return
        staged=dict(self.named_presets)
        added=[];errors=[]
        for path in paths:
            try:
                for profile in O.read_export(path):
                    raw=profile['name'][:80];name=raw;n=2
                    while name in staged:
                        suffix=f' ({n})';name=raw[:80-len(suffix)]+suffix;n+=1
                    profile['name']=name;staged[name]=profile;added.append(name)
            except (OSError,ValueError,TypeError,KeyError) as exc:errors.append(Path(path).name+': '+str(exc))
        if not added:
            messagebox.showerror('Importar Shark','\n'.join(errors),parent=self.root);return
        try:E.write_json(SAVED_PRESETS,staged)
        except OSError as exc:messagebox.showerror('Importar Shark',str(exc),parent=self.root);return
        self.named_presets=staged
        self.named_combo.configure(values=tuple(self.named_presets));self.named_var.set(added[0])
        self.load_named()
        msg=f'{len(added)} preset(s) importado(s), sin escribir en el teclado. Los diseños anteriores se conservaron.'
        if errors:msg+='\n\nNo importados:\n'+'\n'.join(errors)
        messagebox.showinfo('Importar Shark',msg,parent=self.root)

    def gradient(self,axis):
        if not self.selected:return
        if self.official or self.live_colors is not None or self.ack_colors is not None:self.exit_official()
        E.apply_gradient(self.profile,self.selected,self.primary,self.secondary,axis)
        self.sync_profile();self.autosave()

    def set_preset(self,name):
        if self.official or self.live_colors is not None or self.ack_colors is not None: self.exit_official()
        E.preset(self.profile,name)
        self.profile['brightness']=5
        self.sync_profile(); self.autosave()

    def pick_global(self,key):
        c=ColorDialog(self.root,self.profile[key],'Editar color global').result
        if c:
            self.profile[key]=E.color(c)
            self.sync_profile(); self.autosave()

    def choose_design(self):
        mode=self.design_var.get()
        if not mode:return
        self.mode_var.set(mode)
        self.change_global()

    def choose_integrated(self):
        name=self.native_var.get()
        if name not in E.OFFICIAL_NAMES:return
        self.profile=integrated_profile(self.profile,'X66: '+name)
        self.sync_profile()
        self.autosave()

    def choose_static(self,value):
        self.profile=integrated_profile(self.profile,'X66: Static')
        self.profile['global_color']=value
        self.sync_profile()
        self.autosave()

    def native_controls(self):
        mode=self.profile['mode'];native=E.OFFICIAL_MODES.index(mode) if mode in E.OFFICIAL_MODES else None
        self.design_var.set(mode if native is None else '')
        self.native_var.set(E.OFFICIAL_NAMES[native] if native is not None else '')
        enabled=native==10
        self.colorful_cb.state(['!disabled'] if enabled else ['disabled'])
        self.direction_cb.configure(state='readonly' if enabled else 'disabled')
        self.palette_btn.state(['!disabled'] if enabled and self.editor_kind=='usb' else ['disabled'])
        if native is None:
            self.br_spin.configure(state='readonly',from_=0);self.sp_spin.configure(state='readonly')
            self.global_primary.state(['!disabled']);self.global_secondary.state(['!disabled']);return
        header=X.NATIVE_HEADERS[native]
        self.profile['brightness']=0 if native==0 else max(1,min(5,self.profile['brightness']))
        self.profile['speed']=max(1,min(5,self.profile['speed']))
        if native not in (1,4,10):self.profile['global_color']='#'+header[1:4].hex().upper()
        self.brightness.set(self.profile['brightness']);self.speed.set(self.profile['speed'])
        self.set_swatch(self.global_primary,self.profile['global_color'])
        self.br_spin.configure(state='disabled' if native==0 else 'readonly',from_=1)
        self.sp_spin.configure(state='disabled' if native in (0,1) else 'readonly')
        self.global_primary.state(['!disabled'] if native in (1,4) or (native==10 and not self.profile.get('colorful',True)) else ['disabled']);self.global_secondary.state(['disabled'])
        self.official_status.configure(text='Modo X66 nativo; brillo y velocidad según el modo. Scrolling: multicolor y dirección.'+(' Paletas personalizadas: motor en segundo plano.' if self.editor_kind=='usb' else ' Aplica el efecto al teclado.'))

    def change_global(self):
        if self.in_sync:return
        if self.official or self.live_colors is not None or self.ack_colors is not None:self.exit_official()
        newmode=self.mode_var.get();oldmode=self.profile['mode']
        self.profile.update(mode=newmode,brightness=self.brightness.get(),speed=self.speed.get(),colorful=self.colorful_var.get(),direction=2 if self.direction_var.get()=='Arriba' else 3)
        if newmode in E.OFFICIAL_MODES and newmode!=oldmode:
            header=X.NATIVE_HEADERS[E.OFFICIAL_MODES.index(newmode)];self.profile['global_color']='#'+header[1:4].hex().upper();self.profile['brightness']=header[9];self.profile['speed']=max(1,header[10]);self.profile['colorful']=bool(header[8]);self.profile['direction']=2
            self.in_sync=True;self.colorful_var.set(self.profile['colorful']);self.direction_var.set('Arriba');self.in_sync=False
        self.native_controls();self.draw(force=True);self.autosave()

    def edit_animation_palette(self):
        if self.profile['mode']!='X66: Scrolling':return
        top=tk.Toplevel(self.root);top.title('Paleta de animación personalizada');top.geometry('420x340');top.transient(self.root);top.grab_set()
        colors=list(self.profile.get('animation_palette',[]))
        tk.Label(top,text='Usa Animar en segundo plano para enviarla. No se guarda en la memoria del X66.',wraplength=380,justify='left').pack(pady=8)
        lb=tk.Listbox(top,height=8);lb.pack(fill='both',expand=True,padx=10)
        def refresh():
            lb.delete(0,'end')
            for n,c in enumerate(colors,1):lb.insert('end','Color '+str(n));lb.itemconfig('end',background=c,foreground=contrast(c))
        def add():
            if len(colors)>=12:return
            c=ColorDialog(top,'#FFFFFF','Añadir color').result
            if c:colors.append(E.color(c));refresh()
        def remove():
            if lb.curselection():colors.pop(lb.curselection()[0]);refresh()
        def save():
            self.exit_official();self.profile['animation_palette']=colors;self.draw(force=True);self.autosave();top.destroy()
        row=ttk.Frame(top);row.pack(pady=8)
        ttk.Button(row,text='Añadir',command=add).pack(side='left');ttk.Button(row,text='Eliminar',command=remove).pack(side='left');ttk.Button(row,text='Guardar',command=save).pack(side='left');refresh()

    def play(self):
        self.playing=not self.playing
        self.play_button.configure(text='Pausar' if self.playing else 'Reproducir')
        self.last_tick=time.monotonic()

    def key_click(self,event):
        for k,(x,y,x1,y1) in self.hit.items():
            if x<=event.x<=x1 and y<=event.y<=y1:
                if event.state & 0x4:
                    if k in self.selected:self.selected.remove(k)
                    else: self.selected.add(k)
                else:self.selected={k}
                self.sync_selection();self.draw(force=True)
                break

    def rounded(self,x0,y0,x1,y1,r,**kwargs):
        points=[x0+r,y0,x1-r,y0,x1,y0,x1,y0+r,x1,y1-r,x1,y1,x1-r,y1,x0+r,y1,x0,y1,x0,y1-r,x0,y0+r,x0,y0]
        return self.canvas.create_polygon(points,smooth=True,splinesteps=12,**kwargs)

    def draw(self,force=False):
        c=self.canvas
        if not self.palette or c.winfo_width()<50:return
        colors=self.live_colors if self.live_colors is not None else (self.ack_colors if self.ack_colors is not None else (O.frame(self.official,self.elapsed) if self.official else E.frame(self.profile,self.elapsed)))
        source='LECTURA REAL DEL X66' if self.live_colors is not None else ('COLORES ENVIADOS · ACK 2.4 GHz' if self.ack_colors is not None else ('PERFIL OFICIAL · SIMULACIÓN' if self.official else 'DISEÑO EDITABLE · VISTA PREVIA'))
        geometry=(c.winfo_width(),c.winfo_height(),tuple(sorted(self.selected)),tuple(self.palette.items()),source)
        signature=(geometry,tuple(colors[k] for k in KEY_MAP))
        if not force and signature==self.last_draw:return
        if getattr(self,'_render_geometry',None)==geometry and hasattr(self,'_led_items'):
            for k,shade in colors.items():
                if self._drawn_colors.get(k)==shade:continue
                outer,inner,legend=self._led_items[k]
                c.itemconfigure(outer,fill=light_blend('#15171a',shade,.40))
                c.itemconfigure(inner,fill=light_blend('#17191c',shade,.88))
                c.itemconfigure(legend,fill=light_blend('#73787d',shade,.86))
            self._drawn_colors=dict(colors)
            self.last_draw=signature
            return
        self.last_draw=signature
        c.delete('all')
        P=self.palette
        W,H=c.winfo_width(),c.winfo_height()
        scale=min((W-24)/772,(H-34)/254)
        if scale<=0:return
        left=(W-742*scale)/2;top=22+(H-34-254*scale)/2+12*scale
        self.hit={}
        self._led_items={}
        self._render_geometry=geometry
        self._drawn_colors=dict(colors)
        self.rounded(left-13*scale,top-12*scale,left+755*scale,top+239*scale,12*scale,fill='#15171a',outline='#45494c',width=max(1,2*scale))
        self.rounded(left-6*scale,top-6*scale,left+748*scale,top+232*scale,7*scale,fill='#080a0d',outline='#24272a',width=1)
        for k,(_,_,(x,y,w,h)) in KEY_MAP.items():
            x0=left+(x-26)*scale;y0=top+(y-40)*scale
            x1=x0+(w+5)*scale;y1=y0+(h+6)*scale
            self.hit[k]=(x0-2*scale,y0-2*scale,x1+2*scale,y1+2*scale)
            shade=colors[k]
            outer=self.rounded(x0-3*scale,y0-3*scale,x1+3*scale,y1+3*scale,5*scale,fill=light_blend('#15171a',shade,.40),outline='')
            inner=self.rounded(x0-1.3*scale,y0-1.3*scale,x1+1.3*scale,y1+1.3*scale,4*scale,fill=light_blend('#17191c',shade,.88),outline='')
            patterned=k in CAP_PATTERNS
            face='#262729' if patterned else ('#afb1b1' if y==40 else '#878b8e' if y==88 else '#5e6469')
            self.rounded(x0,y0,x1,y1,4*scale,fill='#25272a' if patterned else '#4a4d50',outline='#25282b',width=1)
            fx0=x0+2.2*scale;fx1=x1-2.2*scale;fy0=y0+1.7*scale;fy1=y1-10*scale
            self.rounded(fx0,fy0,fx1,fy1,3.5*scale,fill=face,outline=light_blend(face,'#FFFFFF',.16),width=1)
            for curve in CAP_PATTERNS.get(k,()):
                pts=[v for px,py in curve for v in (fx0+2*scale+px*(fx1-fx0-4*scale),fy0+1*scale+py*(fy1-fy0-2*scale))]
                c.create_line(*pts,fill='#a7a9ab',width=max(1,1.15*scale),smooth=True,splinesteps=10,capstyle='round')
            label={'Space':'','Backspace':'←','Shift L':'Shift','Shift R':'Shift','Ctrl L':'Ctrl','Alt L':'Alt','Alt R':'Alt','Caps':'Caps','Win':'⊞'}.get(k,k)
            legend=c.create_text((x0+x1)/2,y1-4.7*scale,text=label,fill=light_blend('#73787d',shade,.86),font=('Segoe UI',-max(7,round(9.5*scale)),'bold'))
            if k in self.selected:self.rounded(x0-1.5*scale,y0-1.5*scale,x1+1.5*scale,y1+1.5*scale,4*scale,fill='',outline=P['accent'],width=max(2,round(2*scale)))
            self._led_items[k]=(outer,inner,legend)
        x=left+(750-26)*scale;y=top+20*scale;rad=19*scale
        c.create_oval(x-rad,y-rad,x+rad,y+rad,fill='#aaaeb1',outline='#d9dbdc',width=max(1,2*scale))
        c.create_oval(x-rad+4*scale,y-rad+4*scale,x+rad-4*scale,y+rad-4*scale,fill='#25282b',outline='#777b7f',width=1)
        c.create_text(left+1,6,text=source+'  ·  66 TECLAS X66',fill=P['muted'],anchor='nw',font=('Segoe UI',9,'bold'))

    def tick(self):
        now=time.monotonic()
        if self.playing:self.elapsed+=min(.2,now-self.last_tick)
        self.last_tick=now
        if self.note.select()==str(self.tab_edit): self.draw()
        self.root.after(50,self.tick)

    def auto_refresh(self):
        self.refresh_devices(silent=True)
        self.root.after(10000,self.auto_refresh)

    def refresh_devices(self,silent=False):
        if self.pending:return
        self.pending=True
        if not silent:self.status.configure(text='Buscando X66…')
        threading.Thread(target=lambda:self.queue.put(('scan',H.safe_scan())),daemon=True).start()

    def poll(self):
        try:
            while True:
                kind,result=self.queue.get_nowait()
                if kind=='scan':
                    self.pending=False;self.scan_result=result
                    self.render_scan()
                    if self.first_connection and result.get('devices'):
                        self.first_connection=False
                        if self.wireless_only() and self.editor_kind!='radio':
                            self.note.select(self.tab_radio);self.editor_changed()
                            self.initial_sync_pending=True
                    self.refresh_connection_tabs()
                    self.update_connection_banner()
                    if self.initial_sync_pending and result.get('devices'):
                        self.initial_sync_pending=False
                        self.sync_current_rgb(automatic=True)
                elif kind=='live_rgb':
                    if not self.live_stop.is_set():
                        self.live_colors=result
                        self.official_status.configure(text='En vivo: colores reales de 66 LEDs, leídos del firmware. No es una simulación.')
                elif kind=='live_done':
                    self.hardware_busy=False
                    self.refresh_connection_tabs()
                    self.live_btn.configure(text='Sincronizar RGB actual')
                    self.hw_save.state(['!disabled'])
                    if result is not None:
                        self.live_colors=None
                        fallback=self.live_fallback
                        self.live_fallback=False
                        if fallback:self.import_official(silent=True,reason='Lectura USB-C no disponible: '+str(result)+'.')
                        else:self.official_status.configure(text='Lectura detenida: '+str(result))
                elif kind=='write_done':
                    self.hardware_busy=False
                    self.hw_save.state(['!disabled']);self.live_btn.state(['!disabled'])
                    if isinstance(result,Exception):
                        self.official_status.configure(text='Escritura no confirmada: '+str(result))
                        messagebox.showerror('RGB físico',str(result),parent=self.root)
                    else:
                        if isinstance(result,tuple) and result[0]=='radio_ack':
                            self.live_colors=None
                            self.ack_colors=result[2] if len(result)>2 else None
                            self.official_status.configure(text='2.4 GHz: receptor confirmo '+result[1]+'. Verifica visualmente los LEDs; lectura fisica no disponible por radio.')
                        elif isinstance(result,tuple):
                            self.live_colors=result[1]
                            self.official_status.configure(text=f'{result[2]}: X66 confirmó el comando; '+('cambio dinámico leído.' if result[3] else 'LEDs leídos; puede requerir pulsación o más tiempo.'))
                        else:
                            self.live_colors=result
                            self.official_status.configure(text='Color aplicado y comprobado en 66 teclas.')
                elif kind=='capture':
                    if isinstance(result,Exception):
                        messagebox.showerror('Captura RGB',str(result),parent=self.root)
                    else:
                        file,count=result
                        messagebox.showinfo('Captura filtrada',f'{count} informes del canal MI_02. Comparte únicamente este JSON:\n{file}',parent=self.root)
                elif kind=='shutdown_done':
                    if isinstance(result,Exception):
                        if BG.running():
                            self.shutdown_running=False;self.repair_running=False;self.shutdown_button.state(['!disabled']);self.repair_btn.state(['!disabled'])
                            messagebox.showerror('Apagado incompleto',str(result),parent=self.root);continue
                        messagebox.showwarning('Motor detenido','No se pudo confirmar la restauración RGB: '+str(result)+'. KeyStudio se cerrará.',parent=self.root)
                    self.root.destroy();return
                elif kind=='repair_done':
                    self.finish_repair(result)
                elif kind=='report':
                    if isinstance(result,Exception):
                        messagebox.showerror('Diagnóstico',str(result),parent=self.root)
                    else:
                        messagebox.showinfo('Diagnóstico guardado',f'Archivo listo para compartir: {result}',parent=self.root)
        except queue.Empty:pass
        self.root.after(200,self.poll)

    def render_scan(self):
        d=self.scan_result; devices=d.get('devices',[])
        for iid in self.tree.get_children():self.tree.delete(iid)
        for item in devices:
            self.tree.insert('', 'end',values=(item['connection'],item['vid']+':'+item['pid'],
                'MI '+(item['interface'] or '—')+' / COL '+(item['collection'] or '—'),
                item.get('usage_page','—'),item.get('input_bytes','—'),item.get('output_bytes','—'),item.get('feature_bytes','—')))
        connections=sorted({x['connection'] for x in devices})
        if devices:
            self.status.configure(text='X66 / '+', '.join(connections))
            channels=H.rgb_channels(devices)
            names=[n for n,_ in channels]
            self.status_detail.configure(text=f'{len(devices)} colecciones HID; '+(', '.join(names) if names else 'canal RGB sin confirmar'))
            details=[]
            if 'USB-C RGB' in names:details.append('USB-C: canal RGB verificado (MI_02 / FF13), lectura y escritura disponibles.')
            if any(n.startswith('2.4 GHz') for n in names):details.append('Receptor X66 2.4 GHz: canales del fabricante detectados sin depender del puerto USB. Colores fijos individuales y globales; animacion en vivo y lectura LED requieren USB-C.')
            self.diag_details.configure(text=' '.join(details) if details else 'Identificadores detectados, pero las capacidades del canal RGB no estan confirmadas. Escritura bloqueada.')
        else:
            self.status.configure(text='X66 no detectado' if not d.get('error') else 'Diagnóstico no disponible')
            self.status_detail.configure(text='Conecta por USB-C en modo cable y pulsa Detectar')
            self.diag_details.configure(text=d.get('error') or 'No hay interfaces con los identificadores conocidos. Bluetooth aún no tiene un identificador validado.')

    def choose_driver(self):
        folder=filedialog.askdirectory(title='Carpeta que contiene config.xml y layouts',parent=self.root)
        if folder:
            self.driver_folder=folder
            self.driver_label.configure(text='Carpeta seleccionada. Se exportarán solo los dos XML conocidos y el hash del ejecutable.')

    def export_diagnostic(self):
        file=filedialog.asksaveasfilename(title='Guardar informe de diagnóstico',defaultextension='.json',
                    filetypes=[('Diagnóstico JSON','*.json')],initialfile='KeyStudio_Diagnostico.json',parent=self.root)
        if not file:return
        def run():
            try:E.write_json(file,H.report(self.driver_folder));self.queue.put(('report',file))
            except Exception as exc:self.queue.put(('report',exc))
        threading.Thread(target=run,daemon=True).start()

    def capture_help(self):
        messagebox.showinfo('Capturar RGB (sin escritura de KeyStudio)',
            '1. Abre Wireshark y el software oficial del X66.\n'
            '2. Selecciona la interfaz USBPcap donde está el X66. Si es posible, limita la captura solo a ese dispositivo.\n'
            '3. Inicia la captura; reconecta el X66 por USB-C UNA vez.\n'
            '4. Con el ratón selecciona el modo fijo y los colores rojo, verde y azul, dejando 2 segundos entre cambios. No escribas contraseñas ni uses el teclado mientras capturas.\n'
            '5. Detén la captura en Wireshark y guárdala como PCAPNG.\n'
            '6. Pulsa Importar captura RGB y comparte solo el JSON filtrado, no la captura original.\n'
            'No es necesario reinstalar controladores ni cambiar el firmware.',
            parent=self.root)

    def import_capture(self):
        source=filedialog.askopenfilename(title='Abrir captura local USBPcap',filetypes=[('Captura USBPcap','*.pcap *.pcapng'),('Todos','*.*')],parent=self.root)
        if not source:return
        dest=filedialog.asksaveasfilename(title='Exportar solo informes MI_02',defaultextension='.json',initialfile='KeyStudio_Comandos_RGB.json',filetypes=[('JSON','*.json')],parent=self.root)
        if not dest:return
        if Path(source).resolve()==Path(dest).resolve():
            messagebox.showerror('Captura RGB','Selecciona un archivo de salida diferente del original.',parent=self.root);return
        def run():
            try:self.queue.put(('capture',(dest,C.export(source,dest))))
            except Exception as exc:self.queue.put(('capture',exc))
        threading.Thread(target=run,daemon=True).start()

    def autosave(self):
        self.initial_sync_pending=False
        try:E.write_json(BASE/('session_'+self.editor_kind+'.json'),self.profile)
        except OSError: self.footer.configure(text='No se pudo guardar la sesión local')

    def new(self):
        if not messagebox.askyesno('Nuevo perfil','¿Reemplazar el diseño actual? Guarda un perfil en PC antes si deseas conservarlo.',parent=self.root):return
        self.profile=E.new_profile()
        self.sync_profile();self.autosave()

    def open_profile(self):
        f=filedialog.askopenfilename(title='Abrir perfil KeyStudio',filetypes=[('Perfil JSON','*.json')],parent=self.root)
        if not f:return
        try: p=E.validate_profile(E.read_json(f))
        except (OSError,ValueError,KeyError,TypeError,OverflowError,AttributeError) as exc:
            messagebox.showerror('Perfil inválido',str(exc),parent=self.root);return
        self.profile=p;self.sync_profile();self.autosave()

    def save_profile(self):
        f=filedialog.asksaveasfilename(title='Guardar perfil en PC',defaultextension='.json',initialfile='KeyStudio_Perfil.json',filetypes=[('Perfil JSON','*.json')],parent=self.root)
        if f:
            try:E.write_json(f,self.profile);self.autosave();self.footer.configure(text='Perfil guardado en PC')
            except OSError as exc:messagebox.showerror('Guardar perfil',str(exc),parent=self.root)

    def close(self):
        if self.repair_running:
            messagebox.showinfo('Solucionador','Espera a que termine la reparación.',parent=self.root);return
        if self.hardware_busy and self.live_stop.is_set():
            messagebox.showinfo('Iluminación','Espera a que termine la escritura en el teclado.',parent=self.root);return
        self.live_stop.set()
        if self.music_save_job is not None:self.save_music_settings()
        self.autosave()
        self.root.destroy()

def main():
    parser=argparse.ArgumentParser(description='KeyStudio')
    parser.add_argument('--scan',metavar='JSON',help='Exportar un diagnóstico sin abrir GUI')
    parser.add_argument('--driver',metavar='CARPETA',help='Ruta del software oficial extraído para el diagnóstico')
    args=parser.parse_args()
    if args.scan:
        E.write_json(args.scan,H.report(args.driver))
        print('Diagnóstico guardado:',args.scan)
        return
    if sys.platform=='win32':
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('JUR4N.KeyStudio.Studio')
        except Exception:pass
    root=tk.Tk()
    Studio(root)
    root.mainloop()

if __name__=='__main__':main()
