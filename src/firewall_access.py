"""One-time, scoped Windows firewall setup for stable MCV runtime paths."""
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import subprocess
import sys


def backend_python():
    path=Path(sys.executable).resolve()
    return path.with_name('python.exe') if path.name.lower()=='pythonw.exe' else path


def configured(root):
    try:
        value=json.loads((Path(root)/'research/runtime/firewall-config.json').read_text(encoding='utf-8-sig'))
        return (value.get('status')=='configured' and value.get('verified') is True
                and Path(value['root']).resolve()==Path(root).resolve()
                and Path(value['backend_python']).resolve()==backend_python()
                and value.get('remote_address')=='LocalSubnet')
    except (OSError,ValueError,KeyError,TypeError):return False


def configure(root, also_root=None):
    if os.name!='nt':return False
    root=Path(root).resolve()
    script=root/'scripts/Configure-McvFirewall.ps1'
    command=['-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',str(script),'-Root',str(root),'-BackendPython',str(backend_python())]
    if also_root:command+=['-AlsoRoot',str(Path(also_root).resolve())]
    class ShellInfo(ctypes.Structure):
        _fields_=[('cbSize',wintypes.DWORD),('fMask',ctypes.c_ulong),('hwnd',wintypes.HWND),('lpVerb',wintypes.LPCWSTR),('lpFile',wintypes.LPCWSTR),('lpParameters',wintypes.LPCWSTR),('lpDirectory',wintypes.LPCWSTR),('nShow',ctypes.c_int),('hInstApp',wintypes.HINSTANCE),('lpIDList',ctypes.c_void_p),('lpClass',wintypes.LPCWSTR),('hkeyClass',wintypes.HKEY),('dwHotKey',wintypes.DWORD),('hIcon',wintypes.HANDLE),('hProcess',wintypes.HANDLE)]
    info=ShellInfo();info.cbSize=ctypes.sizeof(info);info.fMask=0x40;info.lpVerb='runas'
    info.lpFile=str(Path(os.environ.get('WINDIR','C:/Windows'))/'System32/WindowsPowerShell/v1.0/powershell.exe')
    info.lpParameters=subprocess.list2cmdline(command);info.lpDirectory=str(root);info.nShow=0
    shell=ctypes.WinDLL('shell32',use_last_error=True)
    shell.ShellExecuteExW.argtypes=[ctypes.POINTER(ShellInfo)];shell.ShellExecuteExW.restype=wintypes.BOOL
    if not shell.ShellExecuteExW(ctypes.byref(info)):
        if ctypes.get_last_error()==1223:return False
        raise ctypes.WinError(ctypes.get_last_error())
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    kernel.WaitForSingleObject.argtypes=[wintypes.HANDLE,wintypes.DWORD]
    kernel.GetExitCodeProcess.argtypes=[wintypes.HANDLE,ctypes.POINTER(wintypes.DWORD)]
    kernel.CloseHandle.argtypes=[wintypes.HANDLE]
    try:
        # Called from a worker; never blocks the Qt event loop on UAC or NetSecurity.
        if kernel.WaitForSingleObject(info.hProcess,180000)!=0:raise RuntimeError('Firewall setup is still running')
        code=wintypes.DWORD();kernel.GetExitCodeProcess(info.hProcess,ctypes.byref(code))
        if code.value:raise RuntimeError('Firewall setup did not finish successfully')
    finally:kernel.CloseHandle(info.hProcess)
    return configured(root) and (not also_root or configured(also_root))


def request_access(window, resume=None, force=False):
    from .lan_ui import run_lan_work, worker_busy
    from PyQt6.QtCore import QTimer
    if not (Path(window.root)/'scripts/Configure-McvFirewall.ps1').is_file():return True
    if configured(window.root) and not force:return True
    if worker_busy(window):return False
    def complete(ok):
        window.set_feedback('firewall_ready' if ok else 'firewall_cancelled')
        if ok and resume:
            def later():
                if worker_busy(window):QTimer.singleShot(30,later)
                else:resume()
            QTimer.singleShot(0,later)
    run_lan_work(window,lambda:configure(window.root),complete)
    window.set_feedback('firewall_checking')
    return False
