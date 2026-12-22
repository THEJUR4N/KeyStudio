"""Standalone diagnostic, does not require Tkinter."""
from pathlib import Path
import sys
from engine import write_json
from hid_probe import report

if __name__=='__main__':
    dest=Path(sys.argv[1] if len(sys.argv)>1 else 'KeyStudio_Diagnostico.json')
    write_json(dest,report(sys.argv[2] if len(sys.argv)>2 else None))
    print('Diagnostico guardado:',dest)
