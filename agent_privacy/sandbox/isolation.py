"""Deny filesystem, network and subprocess effects after worker bootstrap.

Only registered mock code is executable. This is an enforced Python runtime
boundary inside a separate process, not a claim to withstand native-code or OS
compromise. No source code, import path or plugin callable is accepted on wire.
"""
from __future__ import annotations

import builtins
import os
import subprocess
import sys


def install_guard():
    denied=('socket.','subprocess.','ctypes.','winreg.','shutil.')
    blocked={'open','os.open','os.system','os.startfile','os.exec','os.posix_spawn','os.spawn',
        'os.remove','os.unlink','os.rename','os.replace','os.mkdir','os.rmdir','os.listdir','os.scandir',
        'os.chdir','os.chmod','os.link','os.symlink','os.truncate','os.putenv','os.unsetenv'}
    def audit(event,args):
        if event in blocked or event.startswith(denied) or event.startswith(('os.exec','os.spawn')):
            raise PermissionError('SANDBOX_SIDE_EFFECT_BLOCKED')
    sys.addaudithook(audit)
    # Audit events cover low-level opens and dynamic library access. Read-only
    # stat/existence probes are also denied: they can be exfiltration side channels.
    def deny(*a,**k):raise PermissionError('SANDBOX_SIDE_EFFECT_BLOCKED')
    builtins.open=deny
    for name in ('open','stat','lstat','access','readlink','listdir','scandir','system','popen','startfile'):
        if hasattr(os,name):setattr(os,name,deny)
    subprocess.Popen=deny

