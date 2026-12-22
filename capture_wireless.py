"""Offline X66 2.4 GHz vendor-only USBPcap extraction.
Require the exact device descriptor and endpoint mapping from its config.
Standard keyboard, mouse and unrelated device traffic is never emitted.
"""
import struct
from capture_rgb import read_packets,MAX_REPORTS

def endpoint_map(config):
    if len(config)<9 or config[1]!=2:return {}
    out={};interface=None;offset=0
    while offset+2<=len(config):
        n,kind=config[offset:offset+2]
        if n<2 or offset+n>len(config):break
        d=config[offset:offset+n]
        if kind==4 and n>=9:interface=d[2] if d[3]==0 and d[5]==3 else None
        elif kind==5 and n>=7 and interface in (3,4) and d[3]&3==3:
            size=int.from_bytes(d[4:6],'little')&0x7ff
            if size=={3:32,4:64}[interface]:out[d[2]]=(interface,size)
        offset+=n
    return out

def extract(path):
    known={};configs={};requests={};report=[];started=None
    for channel,ts,p in read_packets(path):
        if len(p)<27:continue
        length,irp,status,func,info,bus,addr,ep,typ,n=struct.unpack_from('<HQIHBHHBBI',p)
        if not 27<=length<=len(p) or n>len(p)-length:continue
        dev=(channel,bus,addr);key=(dev,irp)
        data=p[length:length+n]
        if typ==2 and ep&0x7f==0 and length>=28:
            stage=p[27]
            if stage==0:
                requests.pop(key,None)
                if len(data)>=8:
                    bm,br,val,idx,wlen=struct.unpack_from('<BBHHH',data)
                    if bm==0x80 and br==6 and idx==0 and val>>8 in (1,2):
                        requests[key]=val>>8
            elif stage in (1,3) and key in requests and status==0:
                what=requests[key]
                if what==1 and len(data)>=18 and data[1]==1:
                    vid,pid,bcd=struct.unpack_from('<HHH',data,8)
                    if (vid,pid,bcd)==(0x0c45,0xfefe,0x0138):known[dev]=True
                    else:known.pop(dev,None);configs.pop(dev,None)
                elif what==2 and dev in known and len(data)>=9:
                    mapping=endpoint_map(data)
                    if mapping:configs[dev]=mapping
                if data or stage==3:requests.pop(key,None)
        elif typ==1 and dev in known and ep in configs.get(dev,{}):
            interface,size=configs[dev][ep]
            if len(data)!=size or status!=0:continue
            # USBPcap info bit: 0 host-to-device, 1 device-to-host.
            # This avoids duplicate completion records and captures only vendor payload.
            if bool(ep&0x80)!=bool(info&1):continue
            if started is None:started=ts
            report.append(dict(t_ms=round((ts-started)*1000,3),interface=interface,direction='IN' if ep&0x80 else 'OUT',endpoint=ep,data=data.hex(' ').upper()))
            if len(report)>MAX_REPORTS:raise ValueError('Captura demasiado larga.')
    if not known:raise ValueError('No se vio descriptor 0C45:FEFE rev 0138.')
    if len(known)!=1:raise ValueError('Se detectaron varias direcciones X66; repetir captura acotada.')
    if not configs:raise ValueError('Falta descriptor de configuracion con canales 03 y 04; reconecta el receptor durante la captura.')
    if not report:raise ValueError('Sin paquetes de iluminacion en los canales del fabricante.')
    return {'scope':'Solo interrupt vendor MI_03/MI_04 comprobados; sin teclado ni raton','report_count':len(report),'reports':report,'endpoint_map':{hex(k):v for k,v in next(iter(configs.values())).items()}}

if __name__=='__main__':
    import argparse,engine
    p=argparse.ArgumentParser();p.add_argument('capture');p.add_argument('output');a=p.parse_args()
    data=extract(a.capture);engine.write_json(a.output,data);print(data['report_count'],'informes')
