"""Read one image locally and adapt its colours to the physical X66 geometry."""
import colorsys, os, subprocess, sys
from pathlib import Path
import engine as E
from layout_x66 import KEY_MAP
W,H=80,24

def wallpaper_path():
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER,r'Control Panel\Desktop') as key:
        value=winreg.QueryValueEx(key,'Wallpaper')[0]
    p=Path(value) if value else None
    if p is not None and p.is_file():return p
    fallback=Path.home()/'AppData/Roaming/Microsoft/Windows/Themes/TranscodedWallpaper'
    if fallback.is_file():return fallback
    raise FileNotFoundError('Windows no tiene un fondo de imagen disponible.')

def read_pixels(path):
    path=Path(path).resolve(strict=True)
    if not path.is_file() or path.stat().st_size>32*1024*1024:raise ValueError('Imagen no valida o mayor de 32 MB.')
    env=dict(os.environ,KGP_IMAGE=str(path))
    script=r'''
$ErrorActionPreference='Stop';Add-Type -AssemblyName System.Drawing
$img=[Drawing.Image]::FromFile($env:KGP_IMAGE)
try {
 if ([long]$img.Width*$img.Height -gt 80000000){throw 'Imagen demasiado grande'}
 $b=New-Object Drawing.Bitmap(80,24)
 try {
  $g=[Drawing.Graphics]::FromImage($b)
  try {
   $g.Clear([Drawing.Color]::Black);$g.InterpolationMode=[Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
   $g.DrawImage($img,0,0,80,24)
  } finally {$g.Dispose()}
  $s=New-Object System.Text.StringBuilder
  for($y=0;$y -lt 24;$y++){for($x=0;$x -lt 80;$x++){$c=$b.GetPixel($x,$y);[void]$s.Append(('{0:X2}{1:X2}{2:X2}' -f $c.R,$c.G,$c.B))}}
  $s.ToString()
 } finally {$b.Dispose()}
} finally {$img.Dispose()}
'''
    exe=Path(os.environ.get('SystemRoot',r'C:\Windows'))/'System32/WindowsPowerShell/v1.0/powershell.exe'
    p=subprocess.run([str(exe),'-NoLogo','-NoProfile','-NonInteractive','-Command',script],env=env,capture_output=True,text=True,timeout=20,creationflags=0x08000000 if sys.platform=='win32' else 0)
    if p.returncode:raise ValueError('No se pudo leer la imagen: '+p.stderr.strip()[:240])
    raw=bytes.fromhex(p.stdout.strip())
    if len(raw)!=W*H*3:raise ValueError('Imagen incompleta.')
    return [tuple(raw[i:i+3]) for i in range(0,len(raw),3)]

def palette(pixels, enhanced=True):
    if len(pixels)!=W*H:raise ValueError('Imagen reducida incompleta.')
    x0=min(r[0] for _,_,r in KEY_MAP.values());x1=max(r[0]+r[2] for _,_,r in KEY_MAP.values())
    y0=min(r[1] for _,_,r in KEY_MAP.values());y1=max(r[1]+r[3] for _,_,r in KEY_MAP.values())
    out={}
    for k,(_,_,(x,y,w,h)) in KEY_MAP.items():
        left=max(0,int((x-x0)*W/(x1-x0)));right=min(W,max(left+1,round((x+w-x0)*W/(x1-x0))))
        top=max(0,int((y-y0)*H/(y1-y0)));bottom=min(H,max(top+1,round((y+h-y0)*H/(y1-y0))))
        region=[pixels[i*W+j] for i in range(top,bottom) for j in range(left,right)]
        rgb=tuple(sum(c[n] for c in region)/len(region)/255 for n in range(3))
        if enhanced:
            hue,sat,val=colorsys.rgb_to_hsv(*rgb)
            rgb=colorsys.hsv_to_rgb(hue,min(1,sat*1.35),val**.60)
        out[k]=E.hexrgb(rgb)
    return out

def image_profile(path,name='Ambiente',enhanced=True):
    p=E.new_profile(name);p['keys']={k:E.rule(c) for k,c in palette(read_pixels(path),enhanced).items()}
    return E.validate_profile(p)
