"""Offline USBPcap extraction: only HID Feature transactions on confirmed X66 MI_02.

Never sends USB commands, starts captures or exports raw packets.
Supported sources: classic pcap and pcapng with LINKTYPE_USBPCAP (249).
Only a captured device descriptor with 0C45:8006 enables extraction;
we deliberately ignore interrupt traffic and all other control interfaces.
"""
import json
import struct
from pathlib import Path

LINK_USBPCAP=249
MAX_FILE=256*1024*1024
MAX_BLOCK=16*1024*1024
MAX_REPORTS=20_000

def full(f,n):
    b=f.read(n)
    if len(b)!=n: raise ValueError('Archivo truncado o inválido.')
    return b

def pcap_packets(f,magic):
    kinds={b'\xd4\xc3\xb2\xa1':('<',1e6),b'\xa1\xb2\xc3\xd4':('>',1e6),b'\x4d\x3c\xb2\xa1':('<',1e9),b'\xa1\xb2\x3c\x4d':('>',1e9)}
    try:e,res=kinds[magic]
    except KeyError: raise ValueError('Formato de captura no compatible.')
    _,_,_,_,_,link=struct.unpack(e+'HHIIII',full(f,20))
    if link & 0xffff != LINK_USBPCAP: raise ValueError('La captura no contiene USBPcap.')
    while True:
        hdr=f.read(16)
        if not hdr:break
        if len(hdr)!=16:raise ValueError('Cabecera pcap truncada.')
        s,us,n,orig=struct.unpack(e+'IIII',hdr)
        if n>MAX_BLOCK or n>orig:raise ValueError('Longitud de paquete inválida.')
        yield (0,0),s+us/res,full(f,n)

def pcapng_packets(f):
    f.seek(0)
    e=None;section=-1;links=[]
    while True:
        head=f.read(8)
        if not head:break
        if len(head)!=8:raise ValueError('Bloque pcapng truncado.')
        if head[:4]==b'\x0a\x0d\x0d\x0a':
            bom=full(f,4)
            if bom==b'\x4d\x3c\x2b\x1a':e='<'
            elif bom==b'\x1a\x2b\x3c\x4d':e='>'
            else:raise ValueError('Sección pcapng inválida.')
            total=struct.unpack(e+'I',head[4:])[0]
            if not 28<=total<=MAX_BLOCK or total%4:raise ValueError('Longitud de sección inválida.')
            rest=full(f,total-12)
            if struct.unpack(e+'I',rest[-4:])[0]!=total:raise ValueError('Sección pcapng dañada.')
            section+=1;links=[]
            continue
        if e is None:raise ValueError('Falta sección pcapng.')
        typ,total=struct.unpack(e+'II',head)
        if not 12<=total<=MAX_BLOCK or total%4:raise ValueError('Bloque pcapng inválido.')
        rest=full(f,total-8)
        if struct.unpack(e+'I',rest[-4:])[0]!=total:raise ValueError('Bloque pcapng dañado.')
        body=rest[:-4]
        if typ==1:
            if len(body)<8:raise ValueError('Interfaz pcapng truncada.')
            link=struct.unpack_from(e+'H',body)[0];res=1e6
            pos=8
            while pos+4<=len(body):
                opt,n=struct.unpack_from(e+'HH',body,pos);pos+=4
                if opt==0:break
                if pos+n>len(body):break
                if opt==9 and n==1:
                    v=body[pos];res=2**(v&127) if v&128 else 10**v
                pos+=(n+3)&~3
            links.append((link,res))
        elif typ==6 and len(body)>=20:
            iface,hi,lo,n,orig=struct.unpack_from(e+'IIIII',body)
            if iface>=len(links) or n>orig or 20+n>len(body):raise ValueError('Paquete pcapng inválido.')
            link,res=links[iface]
            if link==LINK_USBPCAP:yield (section,iface),((hi<<32)|lo)/res,body[20:20+n]
        # Simple packet blocks omit timestamps and are intentionally unsupported.
        
def read_packets(path):
    path=Path(path)
    if path.stat().st_size>MAX_FILE:raise ValueError('Captura demasiado grande; realiza una captura corta.')
    with path.open('rb') as f:
        magic=full(f,4)
        if magic==b'\x0a\x0d\x0d\x0a':yield from pcapng_packets(f)
        else:yield from pcap_packets(f,magic)

def extract(path):
    verified={};requests={};reports=[];first_time=None
    descriptor_checks=0; report_count=0
    for channel,ts,packet in read_packets(path):
        if len(packet)<28:continue
        length,irp,status,func,info,bus,addr,ep,typ,dlen=struct.unpack_from('<HQIHBHHBBI',packet)
        if typ!=2 or ep&0x7f or length<28 or length>len(packet) or dlen>len(packet)-length:continue
        dev=(channel,bus,addr); request=(dev,irp)
        if first_time is None:first_time=ts
        stage=packet[27]
        data=packet[length:length+dlen]
        if stage==0 and len(data)>=8:
            # Reusing an IRP never inherits the previous request.
            requests.pop(request,None)
            bm,br,val,idx,wlen=struct.unpack_from('<BBHHH',data)
            if bm==0x80 and br==6 and val==0x100 and idx==0:
                requests[request]=('descriptor',wlen,ts)
                continue
            if dev not in verified or idx!=2 or val!=0x300 or wlen not in (64,65):continue
            if bm==0x21 and br==9:
                body=data[8:]
                if len(body)==wlen:
                    reports.append({'t_ms':round((ts-first_time)*1000,3),'direction':'SET','data':body.hex(' ').upper()})
                    report_count+=1
                elif len(body)==0: requests[request]=('set',wlen,ts)
            elif bm==0xA1 and br==1:
                requests[request]=('get',wlen,ts)
        elif stage in (1,2,3) and request in requests:
            kind,wlen,started=requests[request]
            if kind=='descriptor' and stage in (1,3) and status==0 and len(data)>=18 and data[0]>=18 and data[1]==1:
                descriptor_checks+=1
                vid,pid,bcd=struct.unpack_from('<HHH',data,8)
                # Clear previous address match if another device uses the address.
                if (vid,pid)==(0x0C45,0x8006):
                    verified[dev]={'vid':'0C45','pid':'8006','bcd_device':f'{bcd:04X}'}
                else:verified.pop(dev,None)
            elif kind in ('set','get') and stage in (1,3) and dev in verified and len(data)==wlen and status==0:
                reports.append({'t_ms':round((ts-first_time)*1000,3),'direction':kind.upper(),'data':data.hex(' ').upper()})
                report_count+=1
            if stage in (2,3) or (stage==1 and data):requests.pop(request,None)
        if len(requests)>100_000:raise ValueError('Demasiadas solicitudes pendientes; reduce la captura.')
        if report_count>MAX_REPORTS:raise ValueError('Hay demasiados informes. Captura cambios de color breves.')
    if not verified:raise ValueError('No se vio el descriptor USB del X66 (0C45:8006). Inicia la captura, desconecta y reconecta el X66 dentro de la captura; luego realiza los cambios.')
    if len(verified)>1:raise ValueError('Más de una dirección apareció con ese VID/PID. Repite conectando únicamente el X66 una vez.')
    if not reports:raise ValueError('No hay informes Feature de MI_02 en la captura. Comprueba que el software oficial reconoció el X66 por USB-C y cambiaste su iluminación.')
    reports.sort(key=lambda x:x['t_ms'])
    start=reports[0]['t_ms']
    for i,r in enumerate(reports):
        r['sequence']=i+1
        r['t_ms']=round(r['t_ms']-start,3)
    return {'schema':1,'scope':'Solo transferencias de control HID Feature MI_02 (0C45:8006), sin teclado HID estándar ni paquetes de otros dispositivos.',
            'identity':next(iter(verified.values())), 'report_count':len(reports),'reports':reports}

def export(path,dest):
    from engine import write_json
    data=extract(path)
    write_json(dest,data)
    return len(data['reports'])

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('capture');p.add_argument('output')
    args=p.parse_args()
    try: print('Informes exportados:',export(args.capture,args.output))
    except (OSError,ValueError) as exc: p.exit(1,str(exc)+'\n')
