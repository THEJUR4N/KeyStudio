"""Non-destructive hardware diagnosis and bounded repair for KeyStudio.
Only the explicitly identified vendor RGB driver may be closed.
No firmware changes, device resets, registry edits or arbitrary process kills.
"""
import importlib.metadata
from pathlib import Path
import subprocess
import sys
import time

import hid_probe as H
import x66_rgb as X
import KeyStudio_RGB as BG

HIDDEN=0x08000000 if sys.platform=='win32' else 0

def close_official():
    if sys.platform!='win32':raise RuntimeError('Cierra manualmente el software oficial.')
    script=r'''
$ErrorActionPreference='Stop'
$roots=@(${env:ProgramFiles(x86)},$env:ProgramFiles)|Where-Object {$_}
$allowed=@($roots|ForEach-Object {[IO.Path]::GetFullPath((Join-Path $_ 'ATTACK SHARK X66\DeviceDriver.exe'))})
foreach($p in @(Get-Process -Name DeviceDriver -ErrorAction SilentlyContinue)){
 if(-not $p.Path -or $allowed -notcontains [IO.Path]::GetFullPath($p.Path)){throw 'No se pudo verificar que el proceso sea ATTACK SHARK X66.'}
 $id=$p.Id;$exe=$p.Path
 [void]$p.CloseMainWindow()
 if(-not $p.WaitForExit(1800)){
  $q=Get-Process -Id $id -ErrorAction SilentlyContinue
  if($q){
   if($q.Path -ne $exe -or $allowed -notcontains [IO.Path]::GetFullPath($q.Path)){throw 'Identidad del proceso no confirmada.'}
   Stop-Process -InputObject $q -ErrorAction Stop
   if(-not $q.WaitForExit(3000)){throw 'El controlador no se cerro.'}
  }
 }
}
'''
    p=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',script],capture_output=True,text=True,errors='replace',timeout=15,creationflags=HIDDEN)
    if p.returncode:raise RuntimeError((p.stderr or 'Windows impidio el cierre del controlador.').strip()[:300])
    if X.vendor_running():raise RuntimeError('El controlador oficial sigue abierto.')

def repair_dependency():
    try:
        ver=importlib.metadata.version('hidapi')
        parts=tuple(int(x) for x in ver.split('.')[:3])
        old=parts<(0,15,0)
    except (importlib.metadata.PackageNotFoundError,ValueError):old=True
    if old and 'hid' in sys.modules:raise RuntimeError('hidapi desactualizado y en uso: cierra KeyStudio antes de actualizarlo.')
    if not old:
        try:
            import hid
            if callable(getattr(hid,'device',None)) and callable(getattr(hid,'enumerate',None)):return False
        except ImportError:pass
    exe=Path(sys.executable).with_name('python.exe')
    if not exe.is_file():raise RuntimeError('No se encontro el interprete Python.')
    p=subprocess.run([str(exe),'-m','pip','--isolated','--disable-pip-version-check','install','--upgrade','--index-url','https://pypi.org/simple','--only-binary=:all:','hidapi==0.15.0'],capture_output=True,text=True,timeout=55,creationflags=HIDDEN)
    if p.returncode:raise RuntimeError('No se pudo instalar hidapi desde PyPI.')
    importlib.invalidate_caches()
    import hid
    if not callable(getattr(hid,'device',None)) or not callable(getattr(hid,'enumerate',None)):raise RuntimeError('La API HID instalada no es compatible.')
    return True

def solve(scan=H.safe_scan, vendor=X.vendor_running, closer=close_official, dependency=repair_dependency,
          factory=X.X66, background=BG.running):
    notes=[];steps=[];connection=None;ready=False
    try:
        if dependency():notes.append('Dependencia hidapi reparada.')
        else:notes.append('Dependencia HID compatible.')
    except Exception as exc:
        return dict(ready=False,connection=None,notes=[str(exc)],steps=['Cierra KeyStudio.','Abre PowerShell y ejecuta: python -m pip install --upgrade --only-binary=:all: hidapi==0.15.0','Reabre KeyStudio y repite el diagnostico.'])
    try:
        if vendor():
            closer()
            if vendor():raise RuntimeError('El controlador oficial sigue ejecutandose.')
            notes.append('Controlador oficial bloqueante cerrado y verificado.')
        else:notes.append('No se detecto el controlador oficial activo.')
    except Exception as exc:
        return dict(ready=False,connection=None,notes=notes+[str(exc)],steps=['Cierra ATTACK SHARK X66 desde el icono de la bandeja y pulsa Exit/Salir.','Si sigue activo, abre Administrador de tareas, verifica DeviceDriver.exe del X66 y finaliza ese proceso.','Pulsa Solucionar problemas de nuevo.'])
    try:
        found=scan()
        channels=[n for n,_ in H.rgb_channels(found.get('devices',[]))]
        if not channels:
            return dict(ready=False,connection=None,notes=notes+[found.get('error') or 'No se encontro una interfaz RGB X66 validada.'],steps=['Despierta el teclado y selecciona el modo USB-C o 2.4 GHz.','Si usas el receptor, reconectalo al puerto o concentrador USB.','Pulsa Solucionar problemas. Si sigue sin reconocerlo, verifica el controlador del dispositivo en Windows.'])
        if background():
            return dict(ready=True,connection='USB-C',active=True,notes=notes+['El motor RGB ya esta activo; no se abrio un segundo canal.'],steps=[])
        with factory() as dev:
            connection=dev.connection
            if dev.radio:
                level=dev.radio.battery()
                notes.append(f'Identidad X66 y enlace 2.4 GHz confirmados; bateria informada {level}%.')
                notes.append('Se pueden guardar colores y efectos nativos; animaciones individuales en vivo no verificadas por radio.')
                ready=True
            else:
                dev.request(2,allow_busy=True)
                notes.append('Canal USB-C RGB responde con el protocolo X66 validado.')
                ready=True
    except Exception as exc:
        notes.append(str(exc))
        steps=['Cierra el software original y cualquier otra copia de KeyStudio.','Si tienes una captura USB activa, detenla.','Despierta el teclado y reconecta su cable o receptor.','Pulsa Solucionar problemas otra vez. No actualices el firmware sin comprobar el modelo exacto.']
    return dict(ready=ready,connection=connection,notes=notes,steps=steps)

