# Windows packaging

Windows builds are produced on Windows from the version in `pyproject.toml`.
The build requires Python 3.11+, Node.js/npm, the `packaging` extra, and Inno
Setup 6. It downloads Microsoft's Evergreen WebView2 Runtime bootstrapper when
needed, builds the frontend, creates the PyInstaller application bundle, and
emits:

- `dist/ApplyPilot-Setup.exe` — per-user installer, including WebView2 detection
  and installation when needed.
- `dist/ApplyPilot-v<version>-windows-x64.zip` — portable application folder.

Build locally with:

```powershell
python -m pip install -e ".[packaging]"
.\scripts\build_windows.ps1
```

ApplyPilot keeps its database, resumes, browser profile, and other user data in
the user's application-data directory, not in the installation directory.
The portable build checks for WebView2 and opens Microsoft's download page if
the runtime is missing.
