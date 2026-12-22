"""X66 music frames: derived from installed X66 DeviceDriver.exe v1.0.0.5,
function 0x432c10 (0B 1C, foreground/background/brightness, 21 bar heights),
layout row_count 6 col_count 16. No config table or firmware writes.
"""
import math,time
from wireless_rgb import checksum

COLS=16; ROWS=6
# Official X66 v1.0.0.5 GetCurData fields at 0x432c5b/0x432c6a.
# Foreground 1-5 verified via UI + t_musiclayer_data; green=11 verified.
# Background codes are the actual AddItem data (0x43af40..0x43b334).
RHYTHMS={'Verde / amarillo / rojo':1,'Rainbow':2,'Reverse Rainbow':3,'Gradient':4,'Spectrum Cycle':5,
         'Blanco':6,'Rojo':7,'Naranja':8,'Amarillo':9,'Verde':11,'Azul':10}
BACKGROUNDS={'Apagado':0,**{k:RHYTHMS[k] for k in ('Blanco','Rojo','Naranja','Amarillo','Verde','Azul')},
             **{k:RHYTHMS[k] for k in ('Verde / amarillo / rojo','Rainbow','Reverse Rainbow','Gradient','Spectrum Cycle')}}
DEFAULTS={'foreground':2,'background':0,'brightness':100,'amplitude':60}

def validate_settings(data):
    if not isinstance(data,dict):raise ValueError('Configuracion musical invalida.')
    result=dict(DEFAULTS)
    for k in DEFAULTS:
        v=data.get(k,result[k])
        if type(v) is not int:raise ValueError('Control musical invalido.')
        if k=='foreground' and v not in RHYTHMS.values():raise ValueError('Ritmo desconocido.')
        if k=='background' and v not in BACKGROUNDS.values():raise ValueError('Fondo desconocido.')
        if k in ('brightness','amplitude') and not 0<=v<=100:raise ValueError('Intensidad fuera de rango.')
        result[k]=v
    return result

def settings_path():
    from pathlib import Path
    # One real user path for UI and worker, including AppContainer launches.
    return Path.home()/'AppData/Local/KeyStudio/music_settings.json'

def load_settings(path=None,previous=None):
    import engine as E
    try:return validate_settings(E.read_json(path or settings_path()))
    except (OSError,ValueError,TypeError):return dict(previous if previous is not None else DEFAULTS)

def save_settings(data,path=None):
    import engine as E
    E.write_json(path or settings_path(),validate_settings(data))

def scale_levels(levels,amplitude):
    return [min(ROWS,max(0,round(v*amplitude/100))) for v in levels]


def effective_settings(cfg):
    cfg=validate_settings(cfg)
    # Firmware may interpret a zero brightness byte as its default. Explicitly
    # choose Off, not merely a zero brightness on a coloured background.
    if cfg['brightness']==0:cfg['background']=0
    return cfg

def packet(levels,foreground=2,background=0,brightness=100):
    validate_settings(dict(foreground=foreground,background=background,brightness=brightness))
    if len(levels)!=COLS or any(type(v) is not int or not 0<=v<=ROWS for v in levels):raise ValueError('Altura de barra fuera del mapa X66.')
    return checksum(bytes([0x0b,0x1c,0,foreground,background,brightness,*levels])+bytes(9))

def wave(t):
    return [round((.5+.5*math.sin(i*.53-t*6))*ROWS) for i in range(COLS)]

def send(radio,levels,foreground=2,background=0,brightness=100):
    p=packet(levels,foreground,background,brightness)
    a=radio.transmit(p)
    if a!=checksum(p[:3]+bytes(28)):raise OSError('Respuesta musical no confirmada.')
    return True

def demo(radio,seconds=6,clock=time.monotonic,sleep=time.sleep):
    start=clock();count=0
    while clock()-start<seconds:
        t=clock();send(radio,wave(t-start));count+=1;sleep(max(.015,.1-(clock()-t)))
    return count

class AudioBands:
    """WASAPI default playback loopback only; samples are processed in RAM."""
    def __init__(self):
        import sys
        from pathlib import Path
        import numpy as np
        deps=Path(__file__).with_name('audio_deps')
        if deps.is_dir():sys.path.insert(0,str(deps))
        import pyaudiowpatch as pa
        self.np=np;self.pa=pa;self.api=pa.PyAudio();self.stream=None
        self.samples=None;self.timestamp=0;self.smooth=np.zeros(COLS);self.gain=.02
        try:
            d=self.api.get_default_wasapi_loopback()
            if not d.get('isLoopbackDevice'):raise RuntimeError('No se detecto la salida de audio WASAPI (no se usara microfono).')
            self.rate=int(d['defaultSampleRate']);self.channels=int(d['maxInputChannels']);self.chunk=2048
            if not 1<=self.channels<=16:raise RuntimeError('Configuracion de salida no compatible.')
            self.stream=self.api.open(format=pa.paInt16,channels=self.channels,rate=self.rate,input=True,input_device_index=int(d['index']),frames_per_buffer=self.chunk,stream_callback=self._callback,start=False)
            self.stream.start_stream()
        except BaseException:
            self.close();raise
    def _callback(self,data,frames,_timing,_flags):
        self.samples=data;self.timestamp=time.monotonic()
        return (None,self.pa.paContinue)
    def levels(self):
        np=self.np
        if self.samples is None or time.monotonic()-self.timestamp>.35:
            self.smooth*=.5;return [int(v) for v in self.smooth]
        samples=np.frombuffer(self.samples,dtype='<i2').astype(np.float32)
        if len(samples)%self.channels:return [0]*COLS
        samples=samples.reshape(-1,self.channels)
        return self.spectrum(samples,self.rate)
    def spectrum(self,samples,rate):
        np=self.np
        n=len(samples)
        if n<64:return [0]*COLS
        # RMS across channel spectra avoids cancellation in stereo audio.
        w=np.hanning(n)[:,None]; mag=np.sqrt(np.mean(np.abs(np.fft.rfft(samples*w,axis=0))**2,axis=1))/(32768*max(1,n/4))
        bounds=np.geomspace(45,min(14000,rate*.48),COLS+1)
        freq=np.fft.rfftfreq(n,1/rate)
        vals=np.array([max(mag[(freq>=a)&(freq<b)],default=0) for a,b in zip(bounds,bounds[1:])])
        peak=float(vals.max());self.gain=max(.012,peak,self.gain*.975)
        target=np.clip((vals/self.gain)**.6*ROWS,0,ROWS) if peak>.0008 else np.zeros(COLS)
        self.smooth=np.maximum(target,self.smooth*.62)
        return [int(round(v)) for v in self.smooth]
    def close(self):
        try:
            if self.stream:
                if self.stream.is_active():self.stream.stop_stream()
                self.stream.close();self.stream=None
        finally:self.api.terminate()


def stream(radio,kind,should_stop,report=lambda n:None,limit=None,settings_provider=None,on_applied=lambda cfg,frame,n:None):
    if kind not in ('wave','music'):raise ValueError('Efecto desconocido.')
    audio=AudioBands() if kind=='music' else None
    start=time.monotonic();count=0;last=None;last_cfg=None;cfg=dict(DEFAULTS)
    try:
        while not should_stop() and (limit is None or time.monotonic()-start<limit):
            t=time.monotonic();levels=audio.levels() if audio else wave(t-start)
            cfg=validate_settings(settings_provider() if settings_provider else load_settings(previous=cfg))
            effective=effective_settings(cfg)
            levels=scale_levels(levels,cfg['amplitude'])
            frame=(tuple(levels),effective['foreground'],effective['background'],effective['brightness'])
            if frame!=last or cfg!=last_cfg:
                send(radio,levels,*frame[1:]);last=frame;count+=1
                if cfg!=last_cfg:
                    last_cfg=dict(cfg);on_applied(dict(cfg),frame,count)
            report(count);time.sleep(max(.015,.1-(time.monotonic()-t)))
    finally:
        if audio:audio.close()
    return count
