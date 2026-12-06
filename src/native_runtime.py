"""Stable executable locations with exclusive ownership and separate run archives.

Only launcher-owned runtime artifacts are reused. Profiles and frozen templates
are never removed, renamed or copied here. Native binaries are not patched.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import uuid

from .profile_maintenance import MaintenanceLease

ROLES = ('standalone-host','standalone-client','steam-join')


def native_directory(root,role):
    if role not in ROLES:raise ValueError('Unknown native runtime role')
    return Path(root).resolve()/'research/runtime/native'/role


def running_executable(executable):
    if os.name!='nt':return False
    script=r'''$ErrorActionPreference='Stop';$mcvPath=[Console]::In.ReadToEnd()|ConvertFrom-Json;$mcvLive=@(Get-Process -Name ModernCombatVersus -ErrorAction SilentlyContinue|Where-Object {$_.Path -and $_.Path -ieq $mcvPath});if($mcvLive.Count){'true'}else{'false'}'''
    result=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',script],
                          input=json.dumps(str(executable)),capture_output=True,text=True,timeout=15,
                          creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    if result.returncode or result.stdout.strip() not in ('true','false'):
        raise RuntimeError('Could not verify that the native runtime is idle')
    return result.stdout.strip()=='true'


class StableNativeSlot:
    def __init__(self,root,role,*,process_check=running_executable):
        self.root=Path(root).resolve()
        self.role=role
        self.directory=native_directory(root,role)
        self.process_check=process_check
        self.lease=MaintenanceLease(self.directory.parent/(role+'.lock'))
        self.archive=None

    def checked(self,path):
        if not path.resolve().is_relative_to(self.root):raise ValueError('Native runtime escaped installation')
        for p in (path,*path.parents):
            if p==self.root:break
            if p.exists() and (p.is_symlink() or getattr(p.lstat(),'st_file_attributes',0)&0x400):
                raise ValueError('Unexpected native runtime reparse point')
        return path

    def logs(self):
        paths=list(self.directory.glob('*.log'))
        paths += [p for name in ('launcher-session.json','host-run.json','native-fault.dmp') if (p:=self.directory/name).is_file()]
        runtime=self.directory/'research/runtime'
        if runtime.exists():paths+=list(runtime.glob('*.log'))
        return paths

    def archive_logs(self):
        paths=self.logs()
        if not paths:return
        archive=self.checked(self.root/'research/probes'/('native-'+self.role+'-'+uuid.uuid4().hex[:12]))
        archive.mkdir(parents=True)
        for p in paths:
            self.checked(p)
            target=archive/p.relative_to(self.directory)
            target.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(p,target)
        self.archive=archive

    def __enter__(self):
        self.checked(self.directory)
        self.lease.__enter__()
        try:
            for name in ('client','research/runtime','appdata','localappdata'):
                self.checked(self.directory/name)
            client=self.directory/'client'
            if client.is_dir():
                for path in client.iterdir():
                    if path.name not in ('Data','Assets','Strings'):self.checked(path)
            if self.process_check(self.directory/'client/ModernCombatVersus.exe'):
                raise RuntimeError('The game is still using this runtime; close it normally first')
            self.directory.mkdir(parents=True,exist_ok=True)
            self.archive_logs()
            # Prevent previous readiness/error lines being mistaken for this run.
            for path in self.logs():
                if path.suffix=='.log':path.write_bytes(b'')
            return self
        except BaseException:
            self.lease.__exit__(None,None,None)
            raise

    def __exit__(self,*error):
        try:
            if not self.process_check(self.directory/'client/ModernCombatVersus.exe'):
                self.archive_logs()
        finally:self.lease.__exit__(*error)
