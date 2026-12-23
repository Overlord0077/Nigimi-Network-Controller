# PyInstaller: собирает папку dist/Nigimi с Nigimi.exe внутри. Запуск из корня репозитория:
#   python tools/make_icon.py build
#   pyinstaller packaging/nigimi.spec --noconfirm
import re
import sys
from pathlib import Path

from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo,
                                                 VarStruct, VSVersionInfo)

ROOT = Path(SPECPATH).parent
sys.path.insert(0, str(ROOT))
from nigimi import __version__

numbers = [int(n) for n in re.findall(r"\d+", __version__)][:4]
numbers += [0] * (4 - len(numbers))
version = VSVersionInfo(
    ffi=FixedFileInfo(filevers=numbers, prodvers=numbers, mask=0x3F, OS=0x40004, fileType=0x1),
    kids=[
        StringFileInfo([StringTable("040904B0", [
            StringStruct("CompanyName", "Overlord0077"),
            StringStruct("FileDescription", "Nigimi"),
            StringStruct("FileVersion", __version__),
            StringStruct("InternalName", "Nigimi"),
            StringStruct("OriginalFilename", "Nigimi.exe"),
            StringStruct("ProductName", "Nigimi"),
            StringStruct("ProductVersion", __version__),
        ])]),
        VarFileInfo([VarStruct("Translation", [0x0409, 1200])]),
    ],
)

ui = ROOT / "nigimi" / "ui"
datas = [
    (str(ROOT / "nigimi" / "lang"), "nigimi/lang"),
    (str(ui / "qml"), "nigimi/ui/qml"),
    (str(ui / "icons"), "nigimi/ui/icons"),
    (str(ui / "fonts"), "nigimi/ui/fonts"),
    (str(ROOT / "licenses"), "licenses"),
    (str(ROOT / "LICENSE"), "."),
    (str(ROOT / "bin"), "bin"),
]
datas += [(str(path), "nigimi/ui/shaders") for path in (ui / "shaders").glob("*.qsb")]

a = Analysis(
    [str(ROOT / "nigimi" / "__main__.py")],
    pathex=[str(ROOT)],
    datas=datas,
    hiddenimports=["nigimi.app", "nigimi.selftest", "nigimi.maintenance", "nigimi.net.engine"],
    excludes=["tkinter", "unittest", "pydoc", "doctest", "pytest", "PIL", "numpy", "setuptools", "sqlite3",
              "PySide6.QtSql", "PySide6.QtTest", "PySide6.QtDesigner", "PySide6.QtHelp", "PySide6.QtPrintSupport"],
    noarchive=False,
)

# Qt приносит много лишнего. Оставляем только то, чем пользуется наше окно.
KEEP_QML = re.compile(r"qml/(QtQml(/Models|/WorkerScript|/Base)?|QtQuick(/Window|/Templates|/Shapes)?|"
                      r"QtQuick/Controls(/Basic|/impl|/Basic/impl)?)/[^/]+$", re.I)
DROP = re.compile(r"(opengl32sw|qdirect2d|lib(crypto|ssl)-3-x64|Qt6LabsStyleKit|Qt6QuickNativeStyle|/translations/|/designer/|/qmltooling/|/qmllint/|/sqldrivers/|/printsupport/|"
                  r"/webview/|/position/|/multimedia/|/platforminputcontexts/|/networkinformation/|/tls/|/generic/|"
                  r"Qt6(Quick3D|Quick3DUtils|Designer|Test|QuickTest|Sql|PrintSupport|Help|Pdf|VirtualKeyboard|"
                  r"RemoteObjects|Sensors|SensorsQuick|Scxml|StateMachine|Charts|DataVis|Graphs|LabsAnimation|"
                  r"LabsFolderListModel|LabsPlatform|LabsQmlModels|LabsSettings|LabsSharedImage|LabsWavefrontMesh|"
                  r"QuickControls2(Fusion|Imagine|Material|Universal|FluentWinUI3|Windows)\w*|QuickDialogs2\w*|"
                  r"QuickParticles|QuickLayouts|QuickTimeline\w*|QuickVectorImage\w*|QuickEffects|Bluetooth|"
                  r"Multimedia\w*|WebEngine\w*|WebChannel\w*|WebSockets|Positioning\w*|TextToSpeech|SpatialAudio)\.dll$)",
                  re.I)


def wanted(entry) -> bool:
    name = entry[0].replace("\\", "/")
    if "/qml/" in name.lower() and name.lower().startswith("pyside6/"):
        return bool(KEEP_QML.search(name))
    return not DROP.search(name)


a.binaries = [entry for entry in a.binaries if wanted(entry)]
a.datas = [entry for entry in a.datas if wanted(entry)]

exe = EXE(
    PYZ(a.pure),
    a.scripts,
    [],
    exclude_binaries=True,
    name="Nigimi",
    icon=str(ROOT / "build" / "nigimi.ico"),
    version=version,
    console=False,
    upx=False,  # сжатые exe антивирусы любят меньше всего
    contents_directory="app",
)
COLLECT(exe, a.binaries, a.datas, name="Nigimi", upx=False)
