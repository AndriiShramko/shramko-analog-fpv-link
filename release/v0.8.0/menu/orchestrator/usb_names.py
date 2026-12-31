# SPDX-License-Identifier: AGPL-3.0-or-later
"""The DJI goggles on this computer's USB, by the name each one gives itself on the bus ('Goggles3-XXXXXXXXXXXXXX').

Why: adb cannot tell two goggles apart by serial number, a Goggles 3 and an Integra report the same one. The bus name
does differ. This module only reads what the system already knows (Windows: the Plug-and-Play list through SetupAPI,
the way Shramko Goggles Link's winpnp.py does; Linux: /sys/bus/usb/devices). Nothing is opened and nothing is sent.

    goggles_on_bus()  ->  [{'name': str, 'adb': bool, 'path': str or None}]

'adb': the device shows an ADB interface (class ff, subclass 42, protocol 01). 'path': the bus path as `adb devices -l`
prints it after `usb:` (Linux only). LookupError when this system's list cannot be read: "could not look" is never
"nothing there".
"""
import os
import sys
from pathlib import Path

VID, PID = 0x2CA3, 0x0020
SYSFS = Path('/sys/bus/usb/devices')


def matches(name, want):
    """True when `want` is this bus name, whole or up to its first '-' ('Goggles3'), as Goggles Link's --goggles."""
    name, want = name.strip().lower(), want.strip().lower()
    return bool(want) and want in (name, name.split('-')[0])


def goggles_on_bus(platform=None, nodes=None, sysfs=None):
    """See the module text. `nodes` and `sysfs` are for the tests."""
    platform = platform or sys.platform
    if platform == 'win32':
        return _from_nodes((nodes or windows_nodes)())
    if platform.startswith('linux'):
        return _from_sysfs(Path(sysfs or SYSFS))
    raise LookupError('this system has no USB list this program can read')


def _from_nodes(nodes):
    """`nodes`: [{'id', 'parent', 'ids', 'name'}] of the USB enumerator, one per device and one per interface."""
    if not nodes:           # a PC always has USB root hubs: an empty list is a failed read
        raise LookupError('the USB list of this PC is empty')
    want = 'VID_%04X&PID_%04X' % (VID, PID)
    out = {}
    for n in nodes:
        up = n['id'].upper()
        if want in up and '&MI_' not in up:
            out[up] = {'name': n['name'], 'adb': _is_adb(n), 'path': None}
    for n in nodes:
        up = n['id'].upper()
        if want in up and '&MI_' in up and _is_adb(n):
            head = out.get(n['parent'].upper())
            if head is None:        # an interface whose device is not in the list: the picture is not complete
                raise LookupError('the USB list of this PC names an interface without its device')
            head['adb'] = True
    return [out[k] for k in sorted(out)]


def _is_adb(node):
    return any('CLASS_FF&SUBCLASS_42&PROT_01' in i.upper() for i in node['ids'])


def _from_sysfs(root):
    if not root.is_dir():
        raise LookupError('%s cannot be read' % root)

    def text(p):
        try:
            return p.read_text(encoding='utf-8', errors='replace').strip()
        except OSError:
            return ''
    out = []
    for d in sorted(root.iterdir()):
        if ':' in d.name or text(d / 'idVendor').lower() != '%04x' % VID or text(d / 'idProduct').lower() != '%04x' % PID:
            continue
        ifaces = [i for i in root.iterdir() if i.name.startswith(d.name + ':')]
        adb = any((text(i / 'bInterfaceClass'), text(i / 'bInterfaceSubClass'), text(i / 'bInterfaceProtocol'))
                  == ('ff', '42', '01') for i in ifaces)
        out.append({'name': text(d / 'product'), 'adb': adb, 'path': d.name})
    return out


def windows_nodes(enumerator='USB'):
    """Every present Plug-and-Play node of one enumerator: [{'id', 'parent', 'ids', 'name'}]. 'ids' holds its hardware
    and compatible IDs, 'name' what the device called itself on the bus. Read-only, no administrator rights."""
    if os.name != 'nt':
        raise LookupError('not Windows')
    import ctypes as C
    from ctypes import wintypes as W

    class GUID(C.Structure):
        _fields_ = [('Data1', W.DWORD), ('Data2', W.WORD), ('Data3', W.WORD), ('Data4', C.c_ubyte * 8)]

    class DEVINFO(C.Structure):
        _fields_ = [('cbSize', W.DWORD), ('ClassGuid', GUID), ('DevInst', W.DWORD), ('Reserved', C.c_void_p)]

    class PROPKEY(C.Structure):
        _fields_ = [('fmtid', GUID), ('pid', W.ULONG)]

    s = C.WinDLL('setupapi', use_last_error=True)
    cm = C.WinDLL('cfgmgr32', use_last_error=True)
    s.SetupDiGetClassDevsW.restype = C.c_void_p
    s.SetupDiGetClassDevsW.argtypes = [C.c_void_p, C.c_wchar_p, W.HWND, W.DWORD]
    s.SetupDiEnumDeviceInfo.argtypes = [C.c_void_p, W.DWORD, C.POINTER(DEVINFO)]
    s.SetupDiGetDeviceInstanceIdW.argtypes = [C.c_void_p, C.POINTER(DEVINFO), C.c_wchar_p, W.DWORD, C.POINTER(W.DWORD)]
    s.SetupDiGetDeviceRegistryPropertyW.argtypes = [C.c_void_p, C.POINTER(DEVINFO), W.DWORD, C.POINTER(W.DWORD),
                                                    C.c_void_p, W.DWORD, C.POINTER(W.DWORD)]
    s.SetupDiGetDevicePropertyW.argtypes = [C.c_void_p, C.POINTER(DEVINFO), C.POINTER(PROPKEY), C.POINTER(W.ULONG),
                                            C.c_void_p, W.DWORD, C.POINTER(W.DWORD), W.DWORD]
    s.SetupDiDestroyDeviceInfoList.argtypes = [C.c_void_p]
    cm.CM_Get_Parent.argtypes = [C.POINTER(W.DWORD), W.DWORD, W.ULONG]
    cm.CM_Get_Device_IDW.argtypes = [W.DWORD, C.c_wchar_p, W.ULONG, W.ULONG]
    # DEVPKEY_Device_BusReportedDeviceDesc {540b947e-8b40-45bc-a8a2-6a0b894cbda2}, 4
    bus_name = PROPKEY(GUID(0x540B947E, 0x8B40, 0x45BC, (C.c_ubyte * 8)(0xA8, 0xA2, 0x6A, 0x0B, 0x89, 0x4C, 0xBD, 0xA2)), 4)
    DIGCF_PRESENT, DIGCF_ALLCLASSES, SPDRP_HARDWAREID, SPDRP_COMPATIBLEIDS = 0x02, 0x04, 1, 2

    h = s.SetupDiGetClassDevsW(None, enumerator, None, DIGCF_PRESENT | DIGCF_ALLCLASSES)
    if not h or h == C.c_void_p(-1).value:
        raise LookupError('SetupDiGetClassDevsW failed (error %d)' % C.get_last_error())
    out = []
    try:
        i = 0
        while True:
            dd = DEVINFO()
            dd.cbSize = C.sizeof(dd)
            if not s.SetupDiEnumDeviceInfo(h, i, C.byref(dd)):
                err = C.get_last_error()
                if err not in (0, 259):         # 259: the end of the list; anything else is half a list
                    raise LookupError('SetupDiEnumDeviceInfo failed (error %d)' % err)
                break
            i += 1
            buf = C.create_unicode_buffer(512)
            if not s.SetupDiGetDeviceInstanceIdW(h, C.byref(dd), buf, 512, None):
                raise LookupError('SetupDiGetDeviceInstanceIdW failed (error %d)' % C.get_last_error())
            node = {'id': buf.value, 'parent': '', 'ids': [], 'name': ''}
            for prop in (SPDRP_HARDWAREID, SPDRP_COMPATIBLEIDS):
                ids = C.create_unicode_buffer(4096)
                if s.SetupDiGetDeviceRegistryPropertyW(h, C.byref(dd), prop, None, ids, C.sizeof(ids), None):
                    node['ids'] += [x for x in ids[:].split('\0') if x]
            ptype, name = W.ULONG(0), C.create_unicode_buffer(512)
            if s.SetupDiGetDevicePropertyW(h, C.byref(dd), C.byref(bus_name), C.byref(ptype), name, C.sizeof(name),
                                           None, 0):
                node['name'] = name.value
            up = W.DWORD(0)
            if cm.CM_Get_Parent(C.byref(up), dd.DevInst, 0) == 0:
                pbuf = C.create_unicode_buffer(512)
                if cm.CM_Get_Device_IDW(up, pbuf, 512, 0) == 0:
                    node['parent'] = pbuf.value
            out.append(node)
    finally:
        s.SetupDiDestroyDeviceInfoList(h)
    return out
