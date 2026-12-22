# PyInstaller-oppskrift for XLENT scanner light (onedir, uten konsollvindu).
# Bygg: uv run --extra app --group build pyinstaller packaging/xlent_scanner_light.spec --noconfirm
# Ingen modeller, ingen OCR og ingen torch: bygget skal holde seg lite (se tools/check_size.py).
import sys
from PyInstaller.utils.hooks import collect_data_files

datas = collect_data_files("xlent_scanner_light")  # ordlister, lexicon, SOURCES.md

# Moduler som ikke trengs, men som ellers kan bli dratt inn.
excludes = [
    "tkinter", "unittest", "pydoc", "doctest", "test", "pytest", "reportlab",
    "numpy", "IPython", "matplotlib", "setuptools", "pip",
]
if sys.platform != "win32":
    excludes += ["clr", "pythonnet"]

a = Analysis(
    ["entry.py"],
    pathex=[],
    datas=datas,
    hiddenimports=[],
    excludes=excludes,
    noarchive=False,
    optimize=1,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="XLENT scanner light",
    console=False,
    upx=False,
    version=None,
    icon="windows/xlent_scanner_light.ico",
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="XLENT scanner light")
