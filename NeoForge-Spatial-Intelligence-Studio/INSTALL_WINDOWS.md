# Running NeoForge natively on Windows (no Ubuntu / WSL)

1. Install **Python 3.12** from https://www.python.org/downloads/windows/ — tick **"Add python.exe to PATH"**. (3.10 and 3.11 also work; 3.13 does not yet.)
2. Unzip `NeoForge_Spatial_Intelligence_Studio.zip` (right-click → Extract All) to a normal folder, e.g. `C:\NeoForge`.
3. Double-click **`Launch_NeoForge.bat`**.
4. First run installs the dependencies (about 1–2 GB, several minutes, internet needed once). Your browser then opens at http://127.0.0.1:8765. Close the black window to stop NeoForge.

Data is stored in `C:\Users\<you>\NeoForge_Data`. Logs appear in the black window.

**Status:** the Windows launcher is new and has not been tested on a real Windows PC (the build environment is Linux). If something fails, copy the text in the black window and send it back. Live Orbbec camera capture is not supported either way; use recorded images + calibration.
