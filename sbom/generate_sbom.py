# -*- coding: utf-8 -*-
"""WIZMOTOOLS SBOM generator: SPDX 3.0.1 (JSON-LD) と CycloneDX 1.6 (JSON) を同じ部品情報から出力します。

使い方 (Python 3.8 以降、追加パッケージ不要):
    python sbom/generate_sbom.py           -> フォルダ直下に WIZMOTOOLS-<version>.spdx3.json と .cdx.json を出力
    python sbom/generate_sbom.py <out_dir> -> 出力先フォルダを指定

- 製品バージョンは build_python/wizmo/__init__.py の __version__ から取得します。
- フォルダ内の全ファイル (.git, .gitignore, __pycache__, 直下の *.spdx3.json / *.cdx.json を除く) を SHA-256 付きで列挙します。
  zip にする内容と同じ状態 (不要ファイルの削除・追加を済ませた状態) で実行してください。
- EMULATOR / EXTCONFIGTOOL の zip と unitypackage は一時フォルダに展開し、中の DLL/EXE/PYD も列挙します。
- 第三者コンポーネントの名前・バージョン・ライセンスは下の pkg(...) 定義に手で記述しています。
  同梱ツール (WAVESIMULATOR, EMULATOR, EXTCONFIGTOOL など) を作り直したときは、ここを見直してください。

検証 (任意):
    pip install spdx3-validate
    spdx3-validate -s 3.0.1 --json WIZMOTOOLS-<version>.spdx3.json
    CycloneDX は https://cyclonedx.org/schema/bom-1.6.schema.json (cyclonedx-cli validate など) で検証できます。
"""
import hashlib, json, os, sys, uuid, datetime, re, tarfile, tempfile, zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_init = open(os.path.join(ROOT, "build_python", "wizmo", "__init__.py"), encoding="utf-8").read()
PRODUCT_VERSION = re.search(r"__version__\s*=\s*['\"]([^'\"]+)['\"]", _init).group(1)
OUT_DIR = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else ROOT
OUT = os.path.join(OUT_DIR, f"WIZMOTOOLS-{PRODUCT_VERSION}.spdx3.json")
OUT_CDX = os.path.join(OUT_DIR, f"WIZMOTOOLS-{PRODUCT_VERSION}.cdx.json")
OUT_NAME = os.path.basename(OUT)

_tmp = tempfile.TemporaryDirectory(prefix="wizmo_sbom_")
EX = _tmp.name


def _safe_members(names, dest):
    for n in names:
        target = os.path.realpath(os.path.join(dest, n))
        if not target.startswith(os.path.realpath(dest) + os.sep):
            raise RuntimeError(f"unsafe path in archive: {n}")


for _sub, _arc in (("emu", "tools/EMULATOR/WIZMOEmulatorProgram.zip"), ("ext", "tools/EXTCONFIGTOOL/extsimvr_tool.zip")):
    _d = os.path.join(EX, _sub)
    with zipfile.ZipFile(os.path.join(ROOT, _arc)) as _z:
        _safe_members(_z.namelist(), _d)
        _z.extractall(_d)
_d = os.path.join(EX, "unity")
with tarfile.open(os.path.join(ROOT, "build_unity", "wizmo-tools.unitypackage"), "r:gz") as _t:
    _m = [m for m in _t.getmembers() if m.isfile() or m.isdir()]
    _safe_members([m.name for m in _m], _d)
    if hasattr(tarfile, "data_filter"):
        _t.extractall(_d, members=_m, filter="data")
    else:
        _t.extractall(_d, members=_m)
NS = f"https://wizapply.com/spdx/wizmotools-{PRODUCT_VERSION}-{uuid.uuid4()}"
CI = "_:creationinfo"
CREATED = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")

graph, elements = [], []
_ctr = {}


def sid(kind, name):
    base = re.sub(r"[^A-Za-z0-9.\-]+", "-", name).strip("-")[:80]
    k = f"{kind}/{base}"
    _ctr[k] = _ctr.get(k, 0) + 1
    return f"{NS}#{k}" + (f"-{_ctr[k]}" if _ctr[k] > 1 else "")


def add(el, listed=True):
    el.setdefault("creationInfo", CI)
    graph.append(el)
    if listed:
        elements.append(el["spdxId"])
    return el["spdxId"]


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def hashes(path):
    return [{"type": "Hash", "algorithm": "sha256", "hashValue": sha256(path)}]


# ---------------------------------------------------------------- agents / tool
ORG_WIZ = add({"type": "Organization", "spdxId": sid("Organization", "WIZAPPLY"),
               "name": "WIZAPPLY CO., LTD.",
               "externalIdentifier": [
                   {"type": "ExternalIdentifier", "externalIdentifierType": "email", "identifier": "info@wizapply.com"},
                   {"type": "ExternalIdentifier", "externalIdentifierType": "urlScheme", "identifier": "https://wizapply.com"}]})
TOOL = add({"type": "Tool", "spdxId": sid("Tool", "gen_sbom"),
            "name": "WIZMOTOOLS SBOM generator (Python script, binary metadata analysis)"})
graph.insert(0, {"type": "CreationInfo", "@id": CI, "specVersion": "3.0.1", "created": CREATED,
                 "createdBy": [ORG_WIZ], "createdUsing": [TOOL]})

_orgs = {}


def org(name):
    if name not in _orgs:
        _orgs[name] = add({"type": "Organization", "spdxId": sid("Organization", name), "name": name})
    return _orgs[name]


# ---------------------------------------------------------------- licenses
CUSTOM_LIC = {
    "LicenseRef-Unity-Terms-of-Service": "https://unity.com/legal/terms-of-service",
    "LicenseRef-Unity-Companion-License": "https://unity.com/legal/licenses/unity-companion-license",
    "LicenseRef-Unity-Asset-Store-EULA": "https://unity.com/legal/as-terms",
    "LicenseRef-Microsoft-DirectX-Agility-SDK-License": "https://www.nuget.org/packages/Microsoft.Direct3D.D3D12/1.618.1/License",
    "LicenseRef-Microsoft-DirectStorage-License": "https://www.nuget.org/packages/Microsoft.Direct3D.DirectStorage/1.3.0/License",
    "LicenseRef-Microsoft-Visual-CPP-Redistributable": "https://visualstudio.microsoft.com/license-terms/",
    "LicenseRef-Microsoft-UCRT-Redistributable": "https://learn.microsoft.com/cpp/windows/universal-crt-deployment",
    "LicenseRef-PublicDomain-liblzma": "https://tukaani.org/xz/",
    "LicenseRef-WIZAPPLY-Proprietary": "https://wizapply.com/",
}
_lic = {}


def lic(expr):
    if expr not in _lic:
        el = {"type": "simplelicensing_LicenseExpression", "spdxId": sid("License", expr),
              "simplelicensing_licenseExpression": expr}
        refs = [r for r in CUSTOM_LIC if r in expr]
        if refs:
            el["simplelicensing_customIdToUri"] = [
                {"type": "DictionaryEntry", "key": r, "value": CUSTOM_LIC[r]} for r in refs]
        _lic[expr] = add(el)
    return _lic[expr]


def rel(frm, rtype, to, completeness=None, scope=None, comment=None):
    el = {"type": "LifecycleScopedRelationship" if scope else "Relationship",
          "spdxId": sid("Relationship", f"{rtype}"), "from": frm, "relationshipType": rtype,
          "to": to if isinstance(to, list) else [to]}
    if completeness:
        el["completeness"] = completeness
    if scope:
        el["scope"] = scope
    if comment:
        el["comment"] = comment
    return add(el)


# ---------------------------------------------------------------- packages
def pkg(key, name, version=None, supplier=None, purpose="library", lic_declared=None, lic_concluded=None,
        download=None, purl=None, cpe=None, copyright=None, comment=None, homepage=None, files_hash=None,
        additional=None, description=None):
    el = {"type": "software_Package", "spdxId": sid("Package", key), "name": name,
          "software_primaryPurpose": purpose}
    if additional:
        el["software_additionalPurpose"] = additional
    if version:
        el["software_packageVersion"] = version
    if supplier:
        el["suppliedBy"] = org(supplier) if supplier != "WIZAPPLY CO., LTD." else ORG_WIZ
        el["originatedBy"] = [el["suppliedBy"]]
    if download:
        el["software_downloadLocation"] = download
    if homepage:
        el["software_homePage"] = homepage
    if purl:
        el["software_packageUrl"] = purl
    if cpe:
        el["externalIdentifier"] = [{"type": "ExternalIdentifier", "externalIdentifierType": "cpe23", "identifier": cpe}]
    if copyright:
        el["software_copyrightText"] = copyright
    if comment:
        el["comment"] = comment
    if description:
        el["description"] = description
    if files_hash:
        el["verifiedUsing"] = hashes(files_hash)
    i = add(el)
    if lic_declared:
        rel(i, "hasDeclaredLicense", lic(lic_declared))
    if lic_concluded:
        rel(i, "hasConcludedLicense", lic(lic_concluded))
    return i


WIZ = "WIZAPPLY CO., LTD."
WIZ_CR = "Copyright (c) WIZAPPLY CO., LTD."
GH = "https://github.com/Wizapply/WIZMOTOOLS"

P = {}
P["root"] = pkg("WIZMOTOOLS", "WIZMOTOOLS (SIMVR SDK, ANTSEAT SDK)", PRODUCT_VERSION, WIZ, "archive",
                lic_declared="MIT", download=GH, homepage="https://motion.wizapply.com/", copyright=WIZ_CR,
                additional=["library", "application", "source", "documentation"],
                description="Software development kit and utility tools for WIZMO compatible motion simulators (SIMVR, SIMVR 6DOF, SIMVR MASSIVE, ANTSEAT).",
                comment="Distribution delivered to the customer as a ZIP archive of this folder. Declared license (MIT) is taken from the LICENSE file; "
                        "operation on real hardware additionally requires a per-device WIZMO license (see README). "
                        "Bundled third-party components keep their own licenses as recorded per package in this SBOM.")

# --- first-party
P["libwizmo"] = pkg("libwizmo", "WIZMO native library (wizmo.dll / libwizmo.so)", PRODUCT_VERSION, WIZ, "library",
                    lic_declared="MIT", copyright=WIZ_CR, download=GH,
                    comment="Prebuilt for Windows x86 / x64 / ARM64 (MSVC, C runtime statically linked; imports only Windows system DLLs: "
                            "KERNEL32, ADVAPI32, SETUPAPI, SHELL32, WINMM, WS2_32) and Linux x86_64 / aarch64 (GCC; dynamically links libstdc++, "
                            "libgcc_s, libatomic, libc, libm provided by the target OS). Identical binaries are redistributed in several SDK folders.")
P["picojson"] = pkg("picojson", "picojson", None, "Kazuho Oku", "library", lic_concluded="BSD-2-Clause",
                    download="https://github.com/kazuho/picojson", purl="pkg:github/kazuho/picojson",
                    copyright="Copyright 2009-2010 Cybozu Labs, Inc.; Copyright 2011-2014 Kazuho Oku",
                    comment="Header-only JSON library compiled into the WIZMO native library (identified from symbols in libwizmo.so). Exact version not recorded in the binary.")
P["msvc_static"] = pkg("msvc-crt-static", "Microsoft Visual C++ runtime library (static)", None, "Microsoft Corporation", "library",
                       lic_concluded="LicenseRef-Microsoft-Visual-CPP-Redistributable",
                       comment="Statically linked into the Windows builds of the WIZMO native library (/MT). Exact toolset version not recorded.")
P["glibc"] = pkg("glibc", "GNU C Library (libc, libm)", None, "GNU Project", "library",
                 download="https://www.gnu.org/software/libc/", comment="NOT INCLUDED. Provided by the target Linux OS at runtime.")
P["gccrt"] = pkg("gcc-runtime", "GCC runtime libraries (libstdc++, libgcc_s, libatomic)", None, "GNU Project", "library",
                 download="https://gcc.gnu.org/", comment="NOT INCLUDED. Provided by the target Linux OS at runtime. Built with GCC 15.2.0 (x86_64) / 14.2.0 (aarch64); requires GLIBCXX_3.4.32.")

P["sdk_cpp"] = pkg("sdk-cpp", "WIZMOTOOLS C++ SDK and sample (build_c++)", PRODUCT_VERSION, WIZ, "library",
                   lic_declared="MIT", copyright=WIZ_CR, additional=["source"], comment="Headers, import libraries, Visual Studio / CMake sample projects.")
P["sdk_cs"] = pkg("sdk-csharp", "WIZMOTOOLS C# SDK and sample (build_csharp)", PRODUCT_VERSION, WIZ, "source",
                  lic_declared="MIT", copyright=WIZ_CR, comment="Target framework net9.0; no NuGet package references.")
P["dotnet9"] = pkg("dotnet-9", ".NET 9 runtime", "9.0", "Microsoft Corporation", "framework",
                   purl="pkg:generic/microsoft/dotnet-runtime@9.0", comment="NOT INCLUDED. Required to build/run the C# sample.")
P["sdk_py"] = pkg("sdk-python", "wizmo (Python module, build_python)", PRODUCT_VERSION, WIZ, "library",
                  lic_declared="MIT", copyright=WIZ_CR, additional=["source"],
                  comment="Version from wizmo/__init__.py and setup.py.")
P["sdk_rs"] = pkg("sdk-rust", "wizmo_rust (Rust SDK and sample, build_rust)", PRODUCT_VERSION, WIZ, "source",
                  lic_declared="MIT", copyright=WIZ_CR,
                  comment="Cargo.toml records the SemVer form 5.0.3 of release 5.03. No crate dependencies.")
P["sdk_ue5"] = pkg("sdk-ue5", "WIZMOTOOLS UE Plugin (build_ue5)", PRODUCT_VERSION, WIZ, "library",
                   lic_declared="MIT", copyright=WIZ_CR, additional=["source"],
                   comment="Unreal Engine plugin source (Win64, Linux). Uses UE modules Core, CoreUObject, Engine, Slate, SlateCore.")
P["ue5"] = pkg("unreal-engine-5", "Unreal Engine 5", "5", "Epic Games, Inc.", "framework",
               download="https://www.unrealengine.com/", comment="NOT INCLUDED. Host engine required to build the plugin.")
P["sdk_unity"] = pkg("sdk-unity", "WIZMOTOOLS Unity package (wizmo-tools.unitypackage)", PRODUCT_VERSION, WIZ, "library",
                     lic_declared="MIT", copyright=WIZ_CR, additional=["source"],
                     comment="C# scripts, example scenes and the WIZMO native library for Unity 2021 or later. Uses Unity Timeline (not included).")
P["unity_editor"] = pkg("unity-editor", "Unity Editor / Unity Timeline package", None, "Unity Technologies", "framework",
                        download="https://unity.com/", comment="NOT INCLUDED. Required to use the Unity package.")

# python sample external deps (not included)
P["py_keyboard"] = pkg("pypi-keyboard", "keyboard (PyPI)", None, None, "library", purl="pkg:pypi/keyboard",
                       comment="NOT INCLUDED. Optional, imported by sample scripts 3dmouse_space_navigator.py and wizmo_sequence_csv.py; installed by the user.")
P["py_xinput"] = pkg("pypi-XInput-Python", "XInput-Python (PyPI)", None, None, "library", purl="pkg:pypi/xinput-python",
                     comment="NOT INCLUDED. Optional, imported by sample xinput_wizmo.py; installed by the user.")
P["py_xp"] = pkg("xppython3", "XPPython3 (X-Plane plugin host, module 'xp')", None, None, "framework",
                 download="https://xppython3.readthedocs.io/", comment="NOT INCLUDED. Required only by sample wizmo_xplane.py, provided by X-Plane/XPPython3.")
P["py_pynput"] = pkg("pypi-pynput", "pynput (PyPI)", None, None, "library", purl="pkg:pypi/pynput",
                     comment="NOT INCLUDED. Imported by tools/CSVWORKER/main_simvr.py; installed by the user.")
P["cpython_ext"] = pkg("python-runtime", "Python 3 runtime (with tkinter)", None, "Python Software Foundation", "framework",
                       download="https://www.python.org/", comment="NOT INCLUDED. Required to run the Python module, sample scripts and CSVWORKER.")

# tools (first-party)
P["explorer"] = pkg("WIZMOExplorer", "WIZMO Explorer", "1.0.0.0", WIZ, "application", lic_declared="MIT", copyright=WIZ_CR,
                    comment=".NET Framework 4.x Windows Forms application (references mscorlib, System, System.Windows.Forms, System.Drawing only).")
P["explorer_multi"] = pkg("WIZMOExplorerMultiSIMVR", "WIZMO Explorer Multi SIMVR", "1.0.0", WIZ, "application", lic_declared="MIT", copyright=WIZ_CR,
                          comment=".NET Framework 4.8 application.")
P["netfx48"] = pkg("netfx-4.8", ".NET Framework 4.8", "4.8", "Microsoft Corporation", "framework",
                   comment="NOT INCLUDED. Windows OS component required by WIZMO Explorer.")
P["tester"] = pkg("wizmo_tester", "WIZMO Tester (wizmo_tester.exe)", "1.0.0.1", WIZ, "application", lic_declared="MIT", copyright=WIZ_CR)
P["csvworker"] = pkg("CSVWORKER", "WIZMO CSV Worker / video simulator (tools/CSVWORKER)", None, WIZ, "application",
                     lic_declared="MIT", copyright=WIZ_CR, additional=["source", "documentation", "data"],
                     comment="Python (tkinter) scripts with configuration, manuals and sample data. No version recorded.")

# --- WAVE SIMULATOR (Unity 6) -----------------------------------------
P["wavesim"] = pkg("WIZMOWaveSim", "WIZMO Wave Simulator (tools/WAVESIMULATOR)", None, WIZ, "application",
                   lic_declared="LicenseRef-WIZAPPLY-Proprietary", copyright=WIZ_CR,
                   comment="Unity 6000.4.3f1 Windows x64 player build. Application version is not recorded in the build output. "
                           "Application code: Managed/Assembly-CSharp.dll and Plugins/x86_64/lib_burst_generated.dll (Burst-compiled).")
P["unity6"] = pkg("unity-runtime-6000.4.3f1", "Unity Runtime (UnityPlayer, UnityEngine modules, crash handler)", "6000.4.3f1",
                  "Unity Technologies", "framework", lic_concluded="LicenseRef-Unity-Terms-of-Service",
                  copyright="(c) 2005-2026 Unity Technologies", homepage="https://unity.com/",
                  comment="Includes UnityPlayer.dll, UnityCrashHandler64.exe, WIZMOWaveSim.exe launcher, UnityEngine*.dll modules, Unity.InternalAPIEngineBridge.* and engine resource files.")
P["unity6_pkgs"] = pkg("unity-packages-6000.4.3f1", "Unity packages (Universal RP, Core RP, Shader Graph library, Input System 1.19.0, Burst, Collections, Mathematics, TextMeshPro, Timeline, 2D Animation/Common/IK/PixelPerfect/SpriteShape/Tilemap Extras)",
                       None, "Unity Technologies", "library", lic_concluded="LicenseRef-Unity-Companion-License",
                       comment="Runtime assemblies Unity.*.dll in WIZMOWaveSim_Data/Managed. Individual package versions are not recorded in the build output "
                               "(Unity.InputSystem assembly version 1.19.0.0, Unity.Burst.Unsafe 4.0.5.0, Unity.Timeline 1.0.0.0).")
P["onig"] = pkg("oniguruma", "Oniguruma (libonigwrap.dll)", None, "K.Kosako", "library", lic_concluded="BSD-2-Clause",
                download="https://github.com/kkos/oniguruma", purl="pkg:github/kkos/oniguruma",
                comment="Regular-expression library wrapper shipped by the Unity player (built with MSYS2 GCC 15.2.0). Version not recorded.")
P["mono6"] = pkg("mono-unity-6000", "Mono runtime and class libraries (Unity MonoBleedingEdge)", "4.6.57.0", "Unity Technologies", "framework",
                 lic_concluded="MIT", homepage="https://github.com/Unity-Technologies/mono",
                 copyright="(c) Various Mono authors",
                 comment="mono-2.0-bdwgc.dll, MonoPosixHelper.dll, etc/mono configuration and class libraries (mscorlib, System.*, Mono.*, Accessibility, "
                         "Novell.Directory.Ldap, Mono.WebBrowser, Mono.Data.Sqlite [System.Data.SQLite 1.0.61, public domain origin]). Version = class library assembly version.")
P["d3d12"] = pkg("ms-d3d12-agility", "Microsoft DirectX 12 Agility SDK (D3D12Core.dll)", "1.618.1", "Microsoft Corporation", "library",
                 lic_concluded="LicenseRef-Microsoft-DirectX-Agility-SDK-License", purl="pkg:nuget/Microsoft.Direct3D.D3D12@1.618.1",
                 copyright="(c) Microsoft Corporation", comment="File version 1.618.1.0.20250923.2. Redistributed with the Unity player.")
P["dstorage"] = pkg("ms-directstorage", "Microsoft DirectStorage (dstorage.dll, dstoragecore.dll)", "1.3.0", "Microsoft Corporation", "library",
                    lic_concluded="LicenseRef-Microsoft-DirectStorage-License", purl="pkg:nuget/Microsoft.Direct3D.DirectStorage@1.3.0",
                    copyright="(c) Microsoft Corporation", comment="File version 1.3.2506.2501. Redistributed with the Unity player.")
P["ookii"] = pkg("ookii-dialogs", "Ookii.Dialogs", "1.0.0.0", "Ookii.org (Sven Groot)", "library", lic_concluded="BSD-3-Clause",
                 copyright="Copyright (c) Sven Groot (Ookii.org) 2009", download="https://www.ookii.org/software/dialogs/")
P["sys_hashing"] = pkg("nuget-System.IO.Hashing", "System.IO.Hashing", "9.0.0", "Microsoft Corporation", "library", lic_concluded="MIT",
                       purl="pkg:nuget/System.IO.Hashing@9.0.0", copyright="(c) Microsoft Corporation",
                       comment="Product version 9.0.0+9d5a6a9aa463d6d10b0b0ba6d5982cc82f363dc3.")
P["sys_unsafe"] = pkg("nuget-System.Runtime.CompilerServices.Unsafe", "System.Runtime.CompilerServices.Unsafe", "6.0.0", "Microsoft Corporation", "library",
                      lic_concluded="MIT", purl="pkg:nuget/System.Runtime.CompilerServices.Unsafe@6.0.0", copyright="(c) Microsoft Corporation",
                      comment="Product version 6.0.0+4822e3c3aa77eb82b2fb33c9321f923cf11ddde6.")

# --- EMULATOR (zip, Unity 2022.3) -----------------------------------
P["emulator"] = pkg("WIZMOEmulator", "WIZMO Emulator (tools/EMULATOR/WIZMOEmulatorProgram.zip)", None, WIZ, "application",
                    lic_declared="LicenseRef-WIZAPPLY-Proprietary", copyright=WIZ_CR,
                    comment="Unity 2022.3.10f1 Windows x64 player build delivered as ZIP. Application version is not recorded in the build output. "
                            "Contains simvr.dll (WIZAPPLY legacy device library, Plugins/x86_64).")
P["simvr_legacy"] = pkg("simvr-dll", "simvr.dll (legacy SIMVR device library)", None, WIZ, "library",
                        lic_declared="LicenseRef-WIZAPPLY-Proprietary", copyright=WIZ_CR)
P["unity2022"] = pkg("unity-runtime-2022.3.10f1", "Unity Runtime (UnityPlayer, UnityEngine modules)", "2022.3.10f1", "Unity Technologies", "framework",
                     lic_concluded="LicenseRef-Unity-Terms-of-Service", copyright="(c) 2005-2023 Unity Technologies", homepage="https://unity.com/")
P["unity2022_pkgs"] = pkg("unity-packages-2022.3.10f1", "Unity packages (TextMeshPro, Timeline, AI Navigation)", None, "Unity Technologies", "library",
                          lic_concluded="LicenseRef-Unity-Companion-License", comment="Package versions not recorded in the build output.")
P["unity_std_assets"] = pkg("unity-standard-assets", "Unity Standard Assets (Cameras, CrossPlatformInput, Utility)", None, "Unity Technologies", "library",
                            lic_concluded="LicenseRef-Unity-Asset-Store-EULA",
                            comment="Compiled into Assembly-CSharp-firstpass.dll. License to be confirmed against the asset source used.")
P["xcharts"] = pkg("xcharts", "XCharts (Unity UGUI chart library)", None, "monitor1394", "library", lic_concluded="MIT",
                   download="https://github.com/XCharts-Team/XCharts", purl="pkg:github/xcharts-team/xcharts",
                   comment="XCharts.Runtime.dll, XCharts.Examples.dll. Version not recorded in the build output.")
P["mono2022"] = pkg("mono-unity-2022", "Mono runtime and class libraries (Unity MonoBleedingEdge)", "4.6.57.0", "Unity Technologies", "framework",
                    lic_concluded="MIT", homepage="https://github.com/Unity-Technologies/mono", copyright="(c) Various Mono authors")

# --- EXTCONFIGTOOL (zip, PyInstaller) -------------------------------
P["extsimvr"] = pkg("extsimvr", "SIMVR External Device Configuration Tool (tools/EXTCONFIGTOOL/extsimvr_tool.zip)", "1.0", WIZ, "application",
                    lic_declared="LicenseRef-WIZAPPLY-Proprietary", copyright="(C) WIZAPPLY CO, LTD.",
                    comment="Python application frozen with PyInstaller (one-folder mode, Windows x64). Version from Readme.txt.")
P["pyinstaller"] = pkg("pyinstaller-bootloader", "PyInstaller bootloader and runtime hooks", None, "PyInstaller Development Team", "library",
                       lic_concluded="GPL-2.0-or-later WITH Bootloader-exception", purl="pkg:pypi/pyinstaller", homepage="https://pyinstaller.org/",
                       comment="extsimvr.exe launcher (PyInstaller 6.x; exact version not recorded). The bootloader embeds zlib 1.3.1.")
P["cpython"] = pkg("cpython-3.11.9", "CPython (python311.dll, standard library, extension modules)", "3.11.9", "Python Software Foundation", "framework",
                   lic_concluded="PSF-2.0", purl="pkg:generic/python@3.11.9", cpe="cpe:2.3:a:python:python:3.11.9:*:*:*:*:*:*:*",
                   copyright="Copyright (c) 2001-2023 Python Software Foundation", download="https://www.python.org/ftp/python/3.11.9/")
P["openssl"] = pkg("openssl-3.0.13", "OpenSSL libcrypto (libcrypto-3.dll)", "3.0.13", "OpenSSL Software Foundation", "library",
                   lic_concluded="Apache-2.0", purl="pkg:generic/openssl@3.0.13", cpe="cpe:2.3:a:openssl:openssl:3.0.13:*:*:*:*:*:*:*",
                   copyright="Copyright 1998-2024 The OpenSSL Authors", download="https://www.openssl.org/source/")
P["libffi"] = pkg("libffi", "libffi (libffi-8.dll)", "3.4.4", "libffi project", "library", lic_concluded="MIT",
                  purl="pkg:generic/libffi@3.4.4", cpe="cpe:2.3:a:libffi_project:libffi:3.4.4:*:*:*:*:*:*:*",
                  comment="Version inferred from the CPython 3.11.9 Windows build dependencies (not recorded in the DLL).")
P["tcl"] = pkg("tcl-8.6.12", "Tcl (tcl86t.dll and Tcl library scripts)", "8.6.12", "Tcl Core Team", "library", lic_concluded="TCL",
               purl="pkg:generic/tcl@8.6.12", cpe="cpe:2.3:a:tcl:tcl:8.6.12:*:*:*:*:*:*:*")
P["tk"] = pkg("tk-8.6.12", "Tk (tk86t.dll and Tk library scripts)", "8.6.12", "Tcl Core Team", "library", lic_concluded="TCL",
              purl="pkg:generic/tk@8.6.12", cpe="cpe:2.3:a:tcl:tk:8.6.12:*:*:*:*:*:*:*")
P["zlib"] = pkg("zlib-1.3.1", "zlib", "1.3.1", "Jean-loup Gailly and Mark Adler", "library", lic_concluded="Zlib",
                purl="pkg:generic/zlib@1.3.1", cpe="cpe:2.3:a:zlib:zlib:1.3.1:*:*:*:*:*:*:*",
                comment="Statically linked into python311.dll and the PyInstaller bootloader.")
P["bzip2"] = pkg("bzip2-1.0.8", "bzip2 / libbzip2", "1.0.8", "bzip2 project", "library", lic_concluded="bzip2-1.0.6",
                 purl="pkg:generic/bzip2@1.0.8", cpe="cpe:2.3:a:bzip:bzip2:1.0.8:*:*:*:*:*:*:*", comment="Statically linked into _bz2.pyd.")
P["xz"] = pkg("xz-liblzma", "XZ Utils liblzma", "5.2.5", "Tukaani Project", "library", lic_concluded="LicenseRef-PublicDomain-liblzma",
              purl="pkg:generic/xz@5.2.5", cpe="cpe:2.3:a:tukaani:xz:5.2.5:*:*:*:*:*:*:*",
              comment="Statically linked into _lzma.pyd. Version inferred from the CPython 3.11.9 Windows build dependencies.")
P["mpdec"] = pkg("mpdecimal-2.5.1", "libmpdec (mpdecimal)", "2.5.1", "Stefan Krah", "library", lic_concluded="BSD-2-Clause",
                 purl="pkg:generic/mpdecimal@2.5.1", comment="Statically linked into _decimal.pyd.")
P["pyserial"] = pkg("pyserial-3.5", "pyserial", "3.5", "Chris Liechti", "library", lic_concluded="BSD-3-Clause",
                    purl="pkg:pypi/pyserial@3.5", download="https://pypi.org/project/pyserial/3.5/",
                    comment="Frozen into the PyInstaller PYZ archive inside extsimvr.exe.")
P["vcrt"] = pkg("vcruntime-14.38", "Microsoft Visual C++ Redistributable (VCRUNTIME140.dll)", "14.38.33126.1", "Microsoft Corporation", "library",
                lic_concluded="LicenseRef-Microsoft-Visual-CPP-Redistributable", copyright="(c) Microsoft Corporation")
P["ucrt"] = pkg("ucrt-10.0.22000.194", "Microsoft Universal C Runtime (ucrtbase.dll, api-ms-win-*.dll)", "10.0.22000.194", "Microsoft Corporation", "library",
                lic_concluded="LicenseRef-Microsoft-UCRT-Redistributable", copyright="(c) Microsoft Corporation")

# ---------------------------------------------------------------- structure relationships
R = lambda a, t, b, **k: rel(P[a], t, [P[x] for x in (b if isinstance(b, list) else [b])], **k)
R("root", "contains", ["libwizmo", "sdk_cpp", "sdk_cs", "sdk_py", "sdk_rs", "sdk_ue5", "sdk_unity",
                       "explorer", "explorer_multi", "tester", "csvworker", "wavesim", "emulator", "extsimvr"], completeness="complete")
R("libwizmo", "contains", ["picojson", "msvc_static"], completeness="complete")
R("libwizmo", "dependsOn", ["glibc", "gccrt"], scope="runtime", comment="Linux builds only; provided by the OS, not included.")
for k in ["sdk_cpp", "sdk_cs", "sdk_py", "sdk_rs", "sdk_ue5", "sdk_unity", "explorer", "explorer_multi", "tester", "csvworker", "wavesim"]:
    R(k, "dependsOn", "libwizmo", scope="runtime")
R("sdk_cs", "dependsOn", "dotnet9", scope="build", comment="Not included.")
R("sdk_ue5", "dependsOn", "ue5", scope="build", comment="Not included.")
R("sdk_unity", "dependsOn", "unity_editor", scope="build", comment="Not included.")
R("sdk_py", "dependsOn", ["py_keyboard", "py_xinput", "py_xp", "cpython_ext"], scope="runtime",
  comment="Optional dependencies of individual sample scripts; not included.")
R("csvworker", "dependsOn", ["py_pynput", "cpython_ext"], scope="runtime", comment="Not included.")
R("explorer", "dependsOn", "netfx48", scope="runtime", comment="Windows OS component; not included.")
R("explorer_multi", "dependsOn", "netfx48", scope="runtime", comment="Windows OS component; not included.")
R("wavesim", "contains", ["unity6", "unity6_pkgs", "onig", "mono6", "d3d12", "dstorage", "ookii", "sys_hashing", "sys_unsafe"], completeness="complete")
R("emulator", "contains", ["simvr_legacy", "unity2022", "unity2022_pkgs", "unity_std_assets", "xcharts", "mono2022"], completeness="complete")
R("extsimvr", "contains", ["pyinstaller", "cpython", "openssl", "libffi", "tcl", "tk", "zlib", "bzip2", "xz", "mpdec", "pyserial", "vcrt", "ucrt"],
  completeness="complete")

# ---------------------------------------------------------------- files
def classify(rel_path):
    p = rel_path.replace("\\", "/")
    low = p.lower()
    n = os.path.basename(low)
    if re.match(r"^(wizmo(32|64|arm64)?\.(dll|lib)|libwizmo[a-z0-9]*\.so|wizmoarm64\.lib)$", n):
        purpose = "library"
    elif low.endswith((".exe",)):
        purpose = "executable"
    elif low.endswith((".dll", ".so", ".pyd", ".lib")):
        purpose = "library"
    elif low.endswith((".pdf", ".md", ".txt")) or n == "license":
        purpose = "documentation"
    elif low.endswith((".py", ".cs", ".cpp", ".h", ".rs", ".bat")):
        purpose = "source"
    elif low.endswith((".zip", ".unitypackage")):
        purpose = "archive"
    elif low.endswith((".json", ".ini", ".config", ".toml", ".lock", ".sln", ".vcxproj", ".filters", ".csproj", ".uplugin", ".txt", ".map", ".browser", ".xml", ".aspx")) or n in ("config", "boot.config", "machine.config", "web.config"):
        purpose = "configuration"
    elif low.endswith((".png", ".jpg", ".dxf", ".csv", ".mp4", ".glib")) or "/wizmowavesim_data/" in low:
        purpose = "data"
    else:
        purpose = "other"
    is_wizmo_bin = purpose == "library" and bool(re.match(r"^(wizmo(32|64|arm64)?\.(dll|lib)|libwizmo[a-z0-9]*\.so|wizmoarm64\.lib)$", n))

    # owning package
    if p.startswith("build_c++/"): owner = "sdk_cpp"
    elif p.startswith("build_csharp/"): owner = "sdk_cs"
    elif p.startswith("build_python/"): owner = "sdk_py"
    elif p.startswith("build_rust/"): owner = "sdk_rs"
    elif p.startswith("build_ue5/"): owner = "sdk_ue5"
    elif p.startswith("build_unity/"): owner = "sdk_unity"
    elif p.startswith("tools/WAVESIMULATOR/"):
        owner = "wavesim"
        if "/MonoBleedingEdge/" in p or re.search(r"/Managed/(mscorlib|netstandard|Mono\.|Accessibility|Novell|System\.(?!IO\.Hashing|Runtime\.CompilerServices\.Unsafe))", p):
            owner = "mono6"
        elif re.search(r"/Managed/(UnityEngine|Unity\.InternalAPIEngineBridge)", p) or n in ("unityplayer.dll", "unitycrashhandler64.exe", "wizmowavesim.exe", "unity default resources", "unity_builtin_extra"):
            owner = "unity6"
        elif "/Managed/Unity." in p: owner = "unity6_pkgs"
        elif n == "d3d12core.dll": owner = "d3d12"
        elif n.startswith("dstorage"): owner = "dstorage"
        elif n == "ookii.dialogs.dll": owner = "ookii"
        elif n == "system.io.hashing.dll": owner = "sys_hashing"
        elif n == "system.runtime.compilerservices.unsafe.dll": owner = "sys_unsafe"
        elif n == "libonigwrap.dll": owner = "onig"
    elif p.startswith("tools/EMULATOR/"): owner = "emulator"
    elif p.startswith("tools/EXTCONFIGTOOL/"): owner = "extsimvr"
    elif p.startswith("tools/TESTER/"): owner = "tester"
    elif p.startswith("tools/CSVWORKER/"): owner = "csvworker"
    elif n.startswith("wizmoexplorermultisimvr"): owner = "explorer_multi"
    elif n in ("wizmoexplorer.exe", "wizmoexploerexmode.bat"): owner = "explorer"
    else: owner = "root"
    return purpose, owner, is_wizmo_bin


EXCLUDE_DIRS = {".git"}
EXCLUDE_FILES = {".gitignore", OUT_NAME}
contains = {}
wizmo_bins = []
file_count = 0
for dp, dns, fns in os.walk(ROOT):
    dns[:] = sorted(d for d in dns if d not in EXCLUDE_DIRS and d != "__pycache__")
    for fn in sorted(fns):
        rp = os.path.relpath(os.path.join(dp, fn), ROOT).replace("\\", "/")
        if rp in EXCLUDE_FILES or fn.endswith(".pyc") or ("/" not in rp and fn.endswith((".spdx3.json", ".cdx.json"))):
            continue
        purpose, owner, is_wb = classify(rp)
        fid = add({"type": "software_File", "spdxId": sid("File", rp), "name": rp,
                   "software_fileKind": "file", "software_primaryPurpose": purpose,
                   "verifiedUsing": hashes(os.path.join(dp, fn))})
        file_count += 1
        contains.setdefault(owner, []).append(fid)
        if is_wb:
            wizmo_bins.append(fid)
        if rp == "tools/EMULATOR/WIZMOEmulatorProgram.zip":
            rel(P["emulator"], "hasDistributionArtifact", fid)
        if rp == "tools/EXTCONFIGTOOL/extsimvr_tool.zip":
            rel(P["extsimvr"], "hasDistributionArtifact", fid)
        if rp == "build_unity/wizmo-tools.unitypackage":
            rel(P["sdk_unity"], "hasDistributionArtifact", fid)

# binaries inside archives (dll/exe/pyd) -> named "<archive>!/<inner path>"
def inner(archive_rel, base, owner_fn):
    for dp, dns, fns in os.walk(base):
        dns.sort()
        for fn in sorted(fns):
            if not fn.lower().endswith((".dll", ".exe", ".pyd", ".so")):
                continue
            ip = os.path.relpath(os.path.join(dp, fn), base).replace("\\", "/")
            name = f"{archive_rel}!/{ip}"
            purpose = "executable" if fn.lower().endswith(".exe") else "library"
            fid = add({"type": "software_File", "spdxId": sid("File", name), "name": name,
                       "software_fileKind": "file", "software_primaryPurpose": purpose,
                       "verifiedUsing": hashes(os.path.join(dp, fn))})
            contains.setdefault(owner_fn(ip), []).append(fid)


def emu_owner(ip):
    n = os.path.basename(ip).lower()
    if "MonoBleedingEdge/" in ip or re.search(r"/Managed/(mscorlib|netstandard|Mono\.|System)", ip): return "mono2022"
    if re.search(r"/Managed/UnityEngine", ip) or n in ("unityplayer.dll", "wizmoemulator.exe", "unitycrashhandler64.exe"): return "unity2022"
    if "/Managed/Unity." in ip: return "unity2022_pkgs"
    if n.startswith("xcharts"): return "xcharts"
    if n == "assembly-csharp-firstpass.dll": return "unity_std_assets"
    if n == "simvr.dll": return "simvr_legacy"
    return "emulator"


def ext_owner(ip):
    n = os.path.basename(ip).lower()
    if n == "extsimvr.exe": return "pyinstaller"
    if n == "libcrypto-3.dll": return "openssl"
    if n == "libffi-8.dll": return "libffi"
    if n == "tcl86t.dll": return "tcl"
    if n in ("tk86t.dll",): return "tk"
    if n == "vcruntime140.dll": return "vcrt"
    if n == "ucrtbase.dll" or n.startswith("api-ms-win-"): return "ucrt"
    return "cpython"


inner("tools/EMULATOR/WIZMOEmulatorProgram.zip", os.path.join(EX, "emu"), emu_owner)
inner("tools/EXTCONFIGTOOL/extsimvr_tool.zip", os.path.join(EX, "ext"), ext_owner)
# unitypackage: assets are stored as <guid>/asset with <guid>/pathname
ub = os.path.join(EX, "unity")
for g in sorted(os.listdir(ub)):
    pn, asset = os.path.join(ub, g, "pathname"), os.path.join(ub, g, "asset")
    if os.path.isfile(pn) and os.path.isfile(asset):
        ip = open(pn, encoding="utf-8").read().splitlines()[0]
        if ip.lower().endswith((".dll", ".so")):
            name = f"build_unity/wizmo-tools.unitypackage!/{ip}"
            fid = add({"type": "software_File", "spdxId": sid("File", name), "name": name, "software_fileKind": "file",
                       "software_primaryPurpose": "library", "verifiedUsing": hashes(asset)})
            contains.setdefault("sdk_unity", []).append(fid)
            wizmo_bins.append(fid)

for owner, fids in contains.items():
    rel(P[owner], "contains", fids)
rel(P["libwizmo"], "hasDistributionArtifact", wizmo_bins,
    comment="Copies of the WIZMO native library redistributed in the SDK folders, tools and Unity package.")

# ---------------------------------------------------------------- document
DOC_LIC = lic("CC0-1.0")
SBOM = add({"type": "software_Sbom", "spdxId": sid("Sbom", "WIZMOTOOLS"), "name": f"SBOM for WIZMOTOOLS {PRODUCT_VERSION}",
            "software_sbomType": ["analyzed"], "rootElement": [P["root"]], "element": [],
            "profileConformance": ["core", "software", "simpleLicensing"]})
DOC = add({"type": "SpdxDocument", "spdxId": sid("SpdxDocument", "WIZMOTOOLS"),
           "name": f"WIZMOTOOLS {PRODUCT_VERSION} SBOM (SPDX 3.0.1)",
           "dataLicense": DOC_LIC, "profileConformance": ["core", "software", "simpleLicensing"],
           "rootElement": [SBOM], "element": [],
           "comment": "Generated by analysing the distribution folder contents (file hashes, PE version resources, ELF symbols, "
                      "PyInstaller archive table of contents, Unity build output). Components marked 'NOT INCLUDED' are external "
                      "dependencies that the customer must provide and are not part of the delivered archive."}, listed=False)
for el in graph:
    if el.get("spdxId") == SBOM:
        el["element"] = [e for e in elements if e != SBOM]
    if el.get("spdxId") == DOC:
        el["element"] = list(elements)

out = {"@context": "https://spdx.org/rdf/3.0.1/spdx-context.jsonld", "@graph": graph}
with open(OUT, "w", encoding="utf-8", newline="\n") as f:
    json.dump(out, f, ensure_ascii=False, indent=2)
print(f"written {OUT}: {len(graph)} graph objects, {file_count} files in folder, {len(P)} packages")

# ---------------------------------------------------------------- CycloneDX 1.6 (converted from the SPDX graph above)
by_id = {e["spdxId"]: e for e in graph if "spdxId" in e}
rels = [e for e in graph if e.get("type") in ("Relationship", "LifecycleScopedRelationship")]
CDX_TYPE = {"application": "application", "executable": "application", "archive": "application",
            "library": "library", "source": "library", "framework": "framework", "operatingSystem": "operating-system"}
LIC_NAME = {
    "LicenseRef-Unity-Terms-of-Service": "Unity Terms of Service",
    "LicenseRef-Unity-Companion-License": "Unity Companion License",
    "LicenseRef-Unity-Asset-Store-EULA": "Unity Asset Store EULA",
    "LicenseRef-Microsoft-DirectX-Agility-SDK-License": "Microsoft DirectX Agility SDK License",
    "LicenseRef-Microsoft-DirectStorage-License": "Microsoft DirectStorage License",
    "LicenseRef-Microsoft-Visual-CPP-Redistributable": "Microsoft Visual C++ Redistributable License Terms",
    "LicenseRef-Microsoft-UCRT-Redistributable": "Microsoft Universal C Runtime Redistributable License Terms",
    "LicenseRef-PublicDomain-liblzma": "Public Domain (liblzma)",
    "LicenseRef-WIZAPPLY-Proprietary": "WIZAPPLY proprietary license",
}


def bref(i):
    return i.split("#", 1)[1]


children, deps_on, scope_of, lic_of, occurrences = {}, {}, {}, {}, {}
for r in rels:
    t, f, to = r["relationshipType"], r["from"], r["to"]
    if t == "contains":
        children.setdefault(f, []).extend(to)
    elif t == "dependsOn":
        deps_on.setdefault(f, []).extend(to)
        for x in to:
            if r.get("scope") == "build":
                scope_of[x] = "excluded"
            elif "Optional" in (r.get("comment") or ""):
                scope_of.setdefault(x, "optional")
            else:
                scope_of[x] = "required"
    elif t in ("hasDeclaredLicense", "hasConcludedLicense"):
        ack = "declared" if t == "hasDeclaredLicense" else "concluded"
        lic_of.setdefault(f, []).append((by_id[to[0]]["simplelicensing_licenseExpression"], ack))
    elif t == "hasDistributionArtifact":
        occurrences.setdefault(f, []).extend(by_id[x]["name"] for x in to)


def cdx_license(expr, ack):
    if re.fullmatch(r"LicenseRef-[A-Za-z0-9.\-]+", expr):
        return {"license": {"name": LIC_NAME.get(expr, expr), "url": CUSTOM_LIC[expr], "acknowledgement": ack}}
    if re.fullmatch(r"[A-Za-z0-9.\-+]+", expr):
        return {"license": {"id": expr, "acknowledgement": ack}}
    return {"expression": expr, "acknowledgement": ack}


def org_entity(oid):
    o = by_id[oid]
    ent = {"name": o["name"]}
    for x in o.get("externalIdentifier", []):
        if x["externalIdentifierType"] == "email":
            ent.setdefault("contact", []).append({"email": x["identifier"]})
        elif x["externalIdentifierType"] == "urlScheme":
            ent.setdefault("url", []).append(x["identifier"])
    return ent


def cdx_component(pid, nested=True):
    e = by_id[pid]
    if e["type"] == "software_File":
        return {"type": "file", "bom-ref": bref(pid), "name": e["name"],
                "hashes": [{"alg": "SHA-256", "content": h["hashValue"]} for h in e["verifiedUsing"]]}
    c = {"type": CDX_TYPE.get(e.get("software_primaryPurpose"), "library"), "bom-ref": bref(pid), "name": e["name"]}
    if e.get("software_packageVersion"):
        c["version"] = e["software_packageVersion"]
    if e.get("suppliedBy"):
        c["supplier"] = org_entity(e["suppliedBy"])
    desc = " ".join(x for x in (e.get("description"), e.get("comment")) if x)
    if desc:
        c["description"] = desc
    if pid in scope_of:
        c["scope"] = scope_of[pid]
    if pid in lic_of:
        c["licenses"] = [cdx_license(x, a) for x, a in lic_of[pid]]
    if e.get("software_copyrightText"):
        c["copyright"] = e["software_copyrightText"]
    for x in e.get("externalIdentifier", []):
        if x["externalIdentifierType"] == "cpe23":
            c["cpe"] = x["identifier"]
    if e.get("software_packageUrl"):
        c["purl"] = e["software_packageUrl"]
    if e.get("verifiedUsing"):
        c["hashes"] = [{"alg": "SHA-256", "content": h["hashValue"]} for h in e["verifiedUsing"]]
    refs = []
    if e.get("software_homePage"):
        refs.append({"type": "website", "url": e["software_homePage"]})
    if e.get("software_downloadLocation"):
        refs.append({"type": "distribution", "url": e["software_downloadLocation"]})
    if refs:
        c["externalReferences"] = refs
    if pid in occurrences:
        c["evidence"] = {"occurrences": [{"location": loc} for loc in occurrences[pid]]}
    if pid not in bundled:
        c["properties"] = [{"name": "wizapply:bundled", "value": "false"}]
    if nested and children.get(pid):
        kids = sorted(children[pid], key=lambda k: (by_id[k]["type"] == "software_File", by_id[k]["name"]))
        c["components"] = [cdx_component(k) for k in kids]
    return c


bundled, stack = set(), [P["root"]]
while stack:
    x = stack.pop()
    if x not in bundled:
        bundled.add(x)
        stack.extend(children.get(x, []))
pkg_ids = [e["spdxId"] for e in graph if e.get("type") == "software_Package"]
external = [i for i in pkg_ids if i not in bundled]

cdx = {
    "$schema": "http://cyclonedx.org/schema/bom-1.6.schema.json",
    "bomFormat": "CycloneDX",
    "specVersion": "1.6",
    "serialNumber": f"urn:uuid:{uuid.uuid4()}",
    "version": 1,
    "metadata": {
        "timestamp": CREATED,
        "lifecycles": [{"phase": "post-build"}],
        "tools": {"components": [{"type": "application", "name": by_id[TOOL]["name"]}]},
        "manufacturer": org_entity(ORG_WIZ),
        "supplier": org_entity(ORG_WIZ),
        "component": cdx_component(P["root"], nested=False),
        "properties": [{"name": "wizapply:note", "value":
                        "Components with property wizapply:bundled=false are external dependencies that the customer must provide; "
                        "they are not part of the delivered archive. Generated from the same data as the SPDX 3.0.1 SBOM "
                        f"{OUT_NAME}."}],
    },
    "components": [cdx_component(k) for k in sorted(children[P["root"]], key=lambda k: by_id[k]["name"])]
                  + [cdx_component(k) for k in external],
    "dependencies": [{"ref": bref(i),
                      "dependsOn": sorted(bref(x) for x in set(children.get(i, []) + deps_on.get(i, []))
                                          if by_id[x]["type"] == "software_Package")}
                     for i in pkg_ids],
}
with open(OUT_CDX, "w", encoding="utf-8", newline="\n") as f:
    json.dump(cdx, f, ensure_ascii=False, indent=2)
print(f"written {OUT_CDX}: {len(pkg_ids)} packages ({len(external)} not bundled)")
