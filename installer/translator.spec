# -*- mode: python -*-
# PyInstaller recipe, used by both workflows. From the repository folder:
#   pyinstaller --noconfirm installer/translator.spec
# Makes the folder dist/ReforgerVoiceTranslator (the .exe and its _internal folder). A folder,
# instead of one big .exe, opens faster and is blocked by antivirus programs less often.
import os
import re

from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo, StringStruct, StringTable,
                                                 VarFileInfo, VarStruct, VSVersionInfo)

root = os.path.dirname(SPECPATH)
with open(os.path.join(root, "services.py"), encoding="utf-8") as f:
    version = re.search(r'VERSION = "(.+)"', f.read()).group(1)
numbers = tuple(int(n) for n in version.split(".")) + (0, 0)

data = [(os.path.join(root, name), ".") for name in ("config.ini", "vocabulary.txt", "groq_key.example.txt")]
data.append((os.path.join(root, "assets", "icon.ico"), "assets"))
modules = ["config", "paths", "overlay", "tray", "settings", "services", "ui_text", "checkup", "theme",
           "window", "winutil"]

a = Analysis([os.path.join(root, "translator.py")], pathex=[root], datas=data, hiddenimports=modules,
             excludes=["webrtcvad", "unittest", "pydoc", "PIL.ImageQt"])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="ReforgerVoiceTranslator", console=False, upx=False,
          icon=os.path.join(root, "assets", "icon.ico"),
          version=VSVersionInfo(
              ffi=FixedFileInfo(filevers=numbers, prodvers=numbers),
              kids=[StringFileInfo([StringTable("040904B0", [
                  StringStruct("CompanyName", "zeuszcaio"),
                  StringStruct("FileDescription", "Reforger Voice Translator"),
                  StringStruct("FileVersion", version),
                  StringStruct("ProductName", "Reforger Voice Translator"),
                  StringStruct("ProductVersion", version),
                  StringStruct("LegalCopyright", "MIT License")])]),
                  VarFileInfo([VarStruct("Translation", [1033, 1200])])]))
COLLECT(exe, a.binaries, a.datas, name="ReforgerVoiceTranslator", upx=False)
