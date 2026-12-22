"""X66 2.4 GHz radio transport, observed 0C45:FEFE rev 0138 / MI03.
Only exact demonstrated RGB operations; no firmware, pairing or macro writes.
"""
from x66_rgb import native_packet,custom_mode_packet,custom_pages

IDENTITY=(0x0c45,0xfefe,0x0138,3,0xff60,0x61,'X66 2.4G')
NATIVE_SUPPORTED={1,2,10}
def matches(d):
    return tuple(d.get(k) for k in ('vendor_id','product_id','release_number','interface_number','usage_page','usage','product_string'))==IDENTITY

def checksum(data):
    if len(data)!=31:raise ValueError('Tamano no permitido.')
    return bytes(data)+bytes([sum(data)&255])

def query_packet():
    return checksum(bytes([2])+bytes(30))

def native_radio_packet(mode, rgb=None, allow_experimental=False, **settings):
    if mode not in NATIVE_SUPPORTED and not allow_experimental:raise ValueError('Modo inalambrico no capturado.')
    # Native 16-byte payload exact; radio prefix 05 10 00 and sum mod 256.
    packet=native_packet(mode,rgb,**settings)
    if allow_experimental:
        # Same captured lighting command (05 10 00); only the 20 valid
        # X66 native headers, validated by native_packet. Never raw opcodes.
        return checksum(bytes([5,16,0])+packet[1:17]+bytes(12))
    # Only the exact fields captured on radio: static RGB, SingleOn 5/5
    # with toggled Colorful, and Scrolling blue down at 5/3.
    if mode==2 and packet[1:17]!=bytes.fromhex('02 ff 00 00 00 00 00 00 01 05 05 00 00 00 aa 55') and packet[1:17]!=bytes.fromhex('02 ff 00 00 00 00 00 00 00 05 05 00 00 00 aa 55'):
        raise ValueError('SingleOn todavia no validado con esos ajustes por radio.')
    if mode==10 and packet[1:17]!=bytes.fromhex('0a 00 00 ff 00 00 00 00 00 05 03 03 00 00 aa 55'):
        raise ValueError('Scrolling todavia no validado con esos ajustes por radio.')
    if mode==1 and (packet[10]!=5 or packet[11]!=3):
        raise ValueError('Static por radio validado a brillo 5.')
    return checksum(bytes([5,16,0])+packet[1:17]+bytes(12))

def custom_radio_packets(colors):
    table=b''.join(p[1:] for p in custom_pages(colors))
    first=checksum(bytes([5,16,0])+custom_mode_packet()[1:17]+bytes(12))
    packets=[first]
    for i,off in enumerate(range(0,len(table),28)):
        chunk=table[off:off+28]
        packets.append(checksum(bytes([0x14,len(chunk),i])+chunk+bytes(28-len(chunk))))
    return packets

class Radio:
    def __init__(self,d):self.d=d
    def transmit(self,p):
        if len(p)!=32 or p[-1]!=sum(p[:-1])&255:raise ValueError('Paquete invalido')
        if self.d.write(bytes(1)+p)!=33:raise OSError('No se envio el paquete al X66.')
        # A delayed or unrelated report must not be mistaken for our ACK.
        # Wait for the exact expected response, without retransmitting writes.
        counts={'timeout':0,'size':0,'checksum':0,'other':0}
        for _ in range(5):
            a=bytes(self.d.read(33,400))
            if not a:counts['timeout']+=1;continue
            if len(a)==33 and a[0]==0:a=a[1:]
            if len(a)!=32:counts['size']+=1;continue
            if a[-1]!=sum(a[:-1])&255:counts['checksum']+=1;continue
            if a[:3]!=p[:3]:counts['other']+=1;continue
            return a
        stage='identificacion' if p[0]==2 else ('bateria/enlace' if p[0]==0x20 else ('modo RGB' if p[0]==5 else ('espectro musical' if p[0]==0x0b else f'bloque RGB {p[2]+1}/21')))
        raise OSError(f'2.4 GHz: sin respuesta valida ({stage}; sin respuesta: {counts["timeout"]}, longitud: {counts["size"]}, checksum: {counts["checksum"]}, ajenas: {counts["other"]}). Mantén el teclado despierto y el controlador oficial cerrado.')
    def identify(self):
        import time
        try:a=self.transmit(query_packet())
        except OSError:
            # This is the only command safe to retry: it reads identity.
            time.sleep(.15)
            a=self.transmit(query_packet())
        if a[7:13]!=bytes.fromhex('45 0c 06 80 03 01'):raise OSError('No se confirmo el teclado X66 conectado al receptor.')
        return True
    def battery(self):
        # Exact query and byte position observed in both X66 radio captures.
        a=self.transmit(checksum(bytes([0x20,1])+bytes(29)))
        if not 0<a[3]<=100:raise OSError('No se confirma bateria activa del X66; despierta el teclado antes de aplicar.')
        return a[3]
    def set_native(self,mode,rgb=None,**settings):
        p=native_radio_packet(mode,rgb,**settings)
        a=self.transmit(p)
        if a!=checksum(bytes([5,16,0])+bytes(28)):raise OSError('El receptor no confirmo la operacion RGB.')
        return True

    def set_custom(self,colors):
        import time
        packets=custom_radio_packets(colors)
        for i,p in enumerate(packets):
            try:
                a=self.transmit(p)
                if a!=checksum(p[:3]+bytes(28)):raise OSError('El receptor no confirmo la tabla RGB.')
            except OSError as exc:
                raise OSError(f'Iluminacion no confirmada: {i}/22 paquetes aceptados; se detuvo sin reenviar escrituras. {exc}') from exc
            time.sleep(.035)
        return True
