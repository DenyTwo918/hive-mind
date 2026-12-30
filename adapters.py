import ctypes as c,uuid
P=c.c_void_p
U=c.c_uint
class Desc(c.Structure):
    _fields_=[('name',c.c_wchar*128),('vendor',U),('device',U),('subsys',U),('rev',U),('vram',c.c_size_t),('ram',c.c_size_t),('shared',c.c_size_t),('low',U),('high',U),('flags',U)]
def call(obj,i,*types):
    addr=c.cast(obj,c.POINTER(c.POINTER(P)))[0][i]
    return c.WINFUNCTYPE(c.c_long,P,*types)(addr)
def adapters():
    factory=P()
    iid=uuid.UUID('770aae78-f26f-4dba-a829-253c83d1b387').bytes_le
    if c.windll.dxgi.CreateDXGIFactory1(iid,c.byref(factory))!=0: raise OSError('DXGI factory failed')
    try:
        for i in range(32):
            a=P()
            if call(factory,12,U,c.POINTER(P))(factory,i,c.byref(a))!=0: break
            try:
                d=Desc()
                if call(a,10,c.POINTER(Desc))(a,c.byref(d))==0:
                    yield d.name,f'luid_0x{d.high:08X}_0x{d.low:08X}'
            finally: call(a,2)(a)
    finally: call(factory,2)(factory)
if __name__=='__main__': print(list(adapters()))
