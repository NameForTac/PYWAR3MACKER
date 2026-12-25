# Third-Party Notices

This distribution of **War3Py Studio (`PY作图小助手`)** bundles or integrates the following third-party open-source components:

1. **Python 3.13 / Python 3.14 (32-bit Runtime)**
   - License: Python Software Foundation License Version 2 (PSF-2.0)
   - Website: https://www.python.org/

2. **PySide6 / Qt6**
   - License: GNU Lesser General Public License v3.0 (LGPL-3.0) — https://www.gnu.org/licenses/lgpl-3.0.txt
   - Notice: GPLv3-only `Qt6VirtualKeyboard` and `Qt6Pdf` / `qpdf` modules are explicitly excluded from this distribution. Corresponding upstream source code is available at https://download.qt.io/official_releases/qt/ and https://code.qt.io/cgit/pyside/pyside-setup.git/; developers building from source (`build_exe.py` / `PY作图小助手.spec`) can relink against any compatible LGPL-3.0 Qt6/PySide6 dynamic libraries in accordance with LGPL-3.0 §4(d).
   - Website: https://www.qt.io/

3. **Pillow**
   - License: Historical Permission Notice and Disclaimer (HPND / MIT-CMU)

4. **python-zstandard / Zstandard (libzstd)**
   - License: BSD-3-Clause

5. **YDWE (Bundled Legacy Warcraft III Map Compiler Toolchain under `tools/ydwe`)**
   - License: GNU General Public License v3.0 (GPL-3.0) — https://www.gnu.org/licenses/gpl-3.0.txt
   - Notice: Bundled strictly as an independent external CLI process under `tools/ydwe` (aggregate execution, not linked into Studio or `mmr_engine.dll`), with legacy `tiara.ai` bootstrap references disabled/removed. Upstream YDWE source code is available at https://github.com/actboy168/YDWE.

6. **w3pack (Warcraft III 1.27a MPQ / MPAK / Lni Rust CLI under `tools/w3pack`)**
   - License: MIT / Apache-2.0 (zero LGPL dependencies).

7. **Dear ImGui / cgltf / miniaudio / libwebp / stb (inside `tools/runtime_sdk/bin/mmr_engine.dll`)**
   - Licenses: MIT / Public Domain / BSD-3-Clause (zero GPL/LGPL runtime dependencies).
