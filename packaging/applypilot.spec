from pathlib import Path
from importlib.metadata import version as installed_version
import tomllib

from PyInstaller.utils.hooks import (
    collect_all,
    collect_data_files,
    collect_submodules,
    copy_metadata,
)


ROOT = Path(SPECPATH).resolve().parent
FRONTEND_DIST = ROOT / "frontend" / "dist"
if not (FRONTEND_DIST / "index.html").is_file():
    raise SystemExit("Build frontend/ before packaging ApplyPilot.")

with (ROOT / "pyproject.toml").open("rb") as file:
    APP_VERSION = tomllib.load(file)["project"]["version"]
if installed_version("applypilot") != APP_VERSION:
    raise SystemExit("Install the project version from pyproject.toml before packaging.")

playwright_datas, playwright_binaries, playwright_hidden = collect_all("playwright")
webview_datas, webview_binaries, webview_hidden = collect_all("webview")
uvicorn_hidden = collect_submodules("uvicorn")
backend_hidden = collect_submodules("backend.app")

frontend_datas = [
    (
        str(path),
        str(Path("frontend") / "dist" / path.relative_to(FRONTEND_DIST).parent),
    )
    for path in FRONTEND_DIST.rglob("*")
    if path.is_file()
]

datas = (
    frontend_datas
    + collect_data_files("backend.templates")
    + [(str(ROOT / "pyproject.toml"), ".")]
    + playwright_datas
    + webview_datas
    + copy_metadata("applypilot")
)
binaries = playwright_binaries + webview_binaries
hiddenimports = (
    playwright_hidden
    + webview_hidden
    + uvicorn_hidden
    + backend_hidden
)

a = Analysis(
    [str(ROOT / "desktop" / "launcher.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="ApplyPilot",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    version=None,
    uac_admin=False,
)
collect = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    name="ApplyPilot",
)
