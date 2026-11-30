# Installation guide (Ubuntu 22.04 LTS)

## Requirements
| | |
|---|---|
| OS | Ubuntu 22.04 (also works on 20.04/24.04 with Python 3.10–3.12) · x86-64 |
| RAM | 8 GB recommended (≈1 GB per 4 M raw points); 4 GB minimum for small scans |
| Disk | ≈3 GB for the Python environment + your data |
| Network | **only for the first launch** (downloads Python packages from PyPI). Afterwards fully offline |
| GPU | not required |
| Browser | Chromium/Chrome/Edge (opens as an app window) or any modern browser (WebGL needed for 3-D views) |

System packages the launcher checks for (and offers to install via `apt`): `python3 python3-venv python3-pip curl libgl1 libegl1 libgomp1`.
Manual install: `sudo apt update && sudo apt install -y python3 python3-venv python3-pip curl libgl1 libegl1 libgomp1`

## Steps
1. `unzip NeoForge_Spatial_Intelligence_Studio.zip` (anywhere you have write access, e.g. your home folder).
2. Open a terminal in the extracted folder and run `./Launch_NeoForge.sh`
   — or in the file manager double-click `Launch_NeoForge.sh` and choose **Run** (Files → Preferences → Behavior → *Executable text files* → *Ask*).
3. Wait for the first-time setup. The UI opens automatically at `http://127.0.0.1:8765`.
4. (Optional) `./install_desktop_shortcut.sh` adds an application-menu entry and desktop icon. On GNOME right-click the desktop icon → *Allow Launching* once.
5. Close the app window to stop the engine, or run `./Stop_NeoForge.sh`.

Launcher options: `--no-browser`, `--port N`, `--reinstall` (rebuild the virtual environment), `--install-only`.

## Where is my data?
`~/NeoForge_Data/` (change in **Settings → Local storage directory**, or `NEOFORGE_DATA_DIR=/path ./Launch_NeoForge.sh`):
```
neoforge.db                      projects, datasets, jobs, validations (SQLite)
models/                          trained screw-classifier + its training set
projects/<id>/datasets/          imported files
projects/<id>/intermediate/      reserved for intermediate files
projects/<id>/results/<job>/     result images / point clouds per processing run
projects/<id>/exports/<job>/     DXF, SVG, PNG, CSV, JSON, PLY, HTML reports (NF_<Type>_<Project>_<Job>_<time>.<ext>)
```
Logs: `~/.neoforge/logs/`. Deleting a project in the UI deletes its folder.

## Offline installation
On a machine **with** internet and the same OS/Python: `python3 -m venv /tmp/v && /tmp/v/bin/pip download -r backend/requirements.txt -d wheels`. Copy the resulting `wheels/` folder next to `Launch_NeoForge.sh` on the offline machine; the launcher detects it and installs with `--no-index`.

## Troubleshooting
| Symptom | Fix |
|---|---|
| `libEGL.so.1` / `libGL.so.1` not found | `sudo apt install libegl1 libgl1 libgomp1` (Open3D needs them even without a GPU) |
| `No module named venv` / `ensurepip` | `sudo apt install python3-venv` |
| pip install fails | check internet (first run only), then `./Launch_NeoForge.sh --reinstall`; see `~/.neoforge/logs/launcher.log` |
| Port busy | the launcher picks the next free port automatically (or `--port 9000`) |
| 3-D view is black | the browser needs WebGL; try Chromium, or enable hardware acceleration |
| Engine did not start | read `~/.neoforge/logs/server.log` |
| Python 3.13 | Open3D wheels may not exist yet — install `python3.11` / `python3.12` (the launcher prefers 3.12 → 3.10) |
| Uninstall | delete the folder (the `.venv` lives inside it); your data stays in `~/NeoForge_Data` |

## AppImage / packaged desktop app
Not shipped: Open3D + OpenCV + SciPy bundles exceed 1 GB and an AppImage would mostly duplicate the venv. The launcher + desktop shortcut give the same one-click experience with a normal, inspectable install.
