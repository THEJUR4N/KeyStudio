# KeyStudio

Editor de iluminación RGB local para una revisión concreta del teclado mecánico X66, de ATTACK SHARK.

## Estado y compatibilidad

- Editores independientes USB-C y 2.4 GHz, visualización de 66 teclas, colores fijos, presets y estilos nativos.
- USB-C: lectura/escritura de la iluminación compatible y efectos temporales por tecla; modo de colores de pantalla (captura reducida procesada en memoria).
- 2.4 GHz: colores fijos y modos nativos, incluidas barras de música experimentales. La animación individual en vivo **no está validada** por radio.
- Los porcentajes de brillo enviados al protocolo no garantizan luminancia física proporcional; el firmware puede ignorar valores intermedios.
- Diagnóstico HID de solo lectura y acciones de reparación con autorización explícita del usuario. No flashea firmware.

Identificadores validados: USB-C 0C45:8006 revisión 0103, interfaz 02 FF13; receptor 0C45:FEFE revisión 0138, interfaz 03 FF60:0061 (canal 33 B) y canal de 65 B según descriptor. No usar en hardware distinto aunque coincida parte del identificador. No ejecutar al mismo tiempo que el editor original ni otra instancia.

## Ejecutar desde fuentes

Windows con Python 3.10+ de 64 bits y Tkinter. Se han usado Python 3.14 y Windows 11. Activa un entorno virtual si necesitas instalar las dependencias:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe KeyStudio.py
```

Puedes abrir también `Abrir_KeyStudio.bat`. Sin hardware puede usarse el editor, y el diagnóstico no escribe informes HID. Las dependencias para música, HID y diagnóstico de procesos se instalan desde sus distribuidores; no se incluyen binarios. Ejecuta las pruebas automatizadas con `python -m unittest discover -v` desde el directorio del proyecto. Las pruebas usan paquetes sintéticos de protocolo y dispositivos simulados; la enumeración de diagnóstico consulta únicamente metadatos de sistema.

Los colores fijos pueden persistir en el teclado al aplicarlos explícitamente. Los efectos temporales y musicales requieren el motor de fondo; se detiene y restaura desde la interfaz. Los archivos de usuario se guardan localmente en la carpeta KeyStudio del perfil Windows. El modo pantalla y el modo música son voluntarios, procesan el flujo en RAM y no guardan ni transmiten capturas o audio; el motor músico toma la salida WASAPI, no el micrófono. No compartas capturas USB, diagnósticos ni perfiles que incluyan datos personales.

## Autoría y terceros

Concepto, dirección, requisitos, diseño funcional y validación con hardware: **JUR4N**. Código desarrollado con asistencia de IA mediante ChatGPT. Proyecto independiente sin afiliación, patrocinio ni aprobación de OpenAI o ATTACK SHARK. Los identificadores y nombres de hardware son referencias de compatibilidad. El código de protocolo implementa observaciones de interoperabilidad; no se distribuyen controladores, firmware, bases de datos del fabricante, ejecutables, capturas USB ni los logos de terceros. Los componentes de dependencias deben instalarse por separado y mantienen sus licencias. No se otorga una licencia de reutilización del código propio por defecto.

## Dependencias

- [hidapi (cython-hidapi)](https://pypi.org/project/hidapi/): comunicación HID; se instala aparte, versión 0.15.0 usada durante el desarrollo.
- [NumPy](https://numpy.org/): cálculo del espectro.
- [PyAudioWPatch](https://pypi.org/project/PyAudioWPatch/): WASAPI loopback, incluye código basado en PyAudio y PortAudio; distribución separada.
- [psutil](https://pypi.org/project/psutil/): inspección de procesos; opcional para el cierre completo.
- Python/Tk, PowerShell y APIs de Windows proporcionadas por sus distribuidores y el sistema.

Consulta las licencias y avisos de cada distribución instalada. Las APIs del sistema, los paquetes externos y sus binarios no forman parte de este repositorio.

### Dependencias externas

Estas bibliotecas se instalan por separado y no se distribuyen en el repositorio. Cada una conserva su propia licencia:

- [hidapi / cython-hidapi](https://github.com/trezor/cython-hidapi): opciones de licencia descritas por el proyecto en `LICENSE.txt`.
- [NumPy](https://numpy.org/about/): BSD modificada; sus distribuciones pueden contener componentes adicionales bajo otras licencias.
- [PyAudioWPatch](https://pypi.org/project/PyAudioWPatch/0.2.12.9/): MIT (PyAudio); consulte las licencias del proyecto y componentes incluidos en los paquetes oficiales.
- [psutil](https://github.com/giampaolo/psutil): BSD-3-Clause.

No se adjuntan paquetes precompilados ni se modifica la licencia de estas dependencias.
