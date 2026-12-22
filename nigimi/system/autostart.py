"""Запуск вместе с Windows через планировщик заданий: с правами администратора и без лишнего вопроса."""

from __future__ import annotations

import os
import tempfile
from xml.sax.saxutils import escape

from ..core import paths
from . import registry, tools, winapi

TASK = "Nigimi"
XML = """<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>Nigimi: запуск в трее при входе в Windows</Description></RegistrationInfo>
  <Triggers><LogonTrigger><Enabled>true</Enabled><UserId>{user}</UserId></LogonTrigger></Triggers>
  <Principals><Principal id="Author"><UserId>{user}</UserId><LogonType>InteractiveToken</LogonType>
    <RunLevel>HighestAvailable</RunLevel></Principal></Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
    <Priority>5</Priority>
  </Settings>
  <Actions Context="Author"><Exec><Command>{command}</Command><Arguments>{arguments}</Arguments>
    <WorkingDirectory>{folder}</WorkingDirectory></Exec></Actions>
</Task>
"""


def _schtasks(*args: str):
    return tools.run(winapi.system_exe("schtasks.exe"), *args, timeout=30)


def enabled() -> bool:
    return _schtasks("/Query", "/TN", TASK).returncode == 0


def enable() -> None:
    program, *rest = paths.command("--tray")
    user = f"{os.environ.get('USERDOMAIN', '')}\\{os.environ.get('USERNAME', '')}".lstrip("\\")
    text = XML.format(user=escape(user), command=escape(program), folder=escape(str(paths.app_dir())),
                      arguments=escape(" ".join(f'"{a}"' if " " in a else a for a in rest)))
    handle, name = tempfile.mkstemp(suffix=".xml")
    try:
        with os.fdopen(handle, "w", encoding="utf-16") as file:
            file.write(text)
        done = _schtasks("/Create", "/TN", TASK, "/XML", name, "/F")
        if done.returncode or not enabled():
            raise OSError((done.stderr or b"").decode("oem", "replace").strip() or "задание не создалось")
    finally:
        os.unlink(name)


def disable() -> None:
    if enabled():
        done = _schtasks("/Delete", "/TN", TASK, "/F")
        if done.returncode or enabled():
            raise OSError("задание не удалилось")


def forget_old_version() -> None:
    """Версия 2.0 прописывала себя в обычную автозагрузку."""
    registry.delete("HKCU", r"Software\Microsoft\Windows\CurrentVersion\Run", "NigimiNetworkController")
