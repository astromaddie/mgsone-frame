#!/usr/bin/env python3
"""Assemble the Steam Frame install zip from a finished ARM64 build.

    python3 tools/frame-release/package-frame.py BUILD_DIR OUT_DIR [--version 0.1.0]

BUILD_DIR is the checkout's build/ from `scripts/build_alpha.sh --steam-frame`
(a native, non-stub AArch64 runtime). The zip holds the runtime, frontend,
shaders, launcher scripts, notices and the installer. No disc data, asset cache
or save is ever added; the audit at the end rejects those suffixes.
"""
import argparse, hashlib, json, shutil, subprocess, sys, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ('mgs_alpha.py', 'mgs_couch.py', 'mgs_windows.py', 'mgs_assets.py',
           'build_mgs_asset_cache.py', 'launch_steam_frame.sh')
PRIVATE = {'.bin', '.cue', '.iso', '.img', '.chd', '.sub', '.ps1s', '.mcd', '.mgsc', '.xex', '.rom', '.exe'}


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def glibc_floor(path):
    import re
    try:
        text = subprocess.check_output(['readelf', '--version-info', str(path)], text=True,
                                       env=dict(__import__('os').environ, LC_ALL='C'))
    except (OSError, subprocess.CalledProcessError):
        return None
    v = {tuple(map(int, m.split('.'))) for m in re.findall(r'GLIBC_([0-9.]+)', text)}
    return 'GLIBC_' + '.'.join(map(str, max(v))) if v else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('build', type=Path)
    ap.add_argument('out', type=Path)
    ap.add_argument('--version', default='0.1.0')
    a = ap.parse_args()
    build, out = a.build.resolve(), a.out.resolve()
    runtime = build / 'ps1Runtime/ps1Runtime'
    frontend = build / 'ps1Runtime/mgsFrontend'
    cache = (build / 'CMakeCache.txt').read_text()
    if 'PS1RECOMP_USE_STUB:BOOL=OFF' not in cache or 'MGS_STEAM_FRAME_VR:BOOL=ON' not in cache:
        sys.exit('Need the native (non-stub) Steam Frame VR build.')
    head = runtime.read_bytes()[:20]
    if head[:6] != b'\x7fELF\x02\x01' or head[18:20] != b'\xb7\x00':
        sys.exit('The runtime is not an AArch64 ELF.')
    shaders = sorted((build / 'ps1Runtime/shaders').glob('*.spv'))
    if not shaders:
        sys.exit('Compiled shaders are missing.')
    stem = f'MGSOneFrame-v{a.version}-SteamFrame'
    pkg = out / stem
    if pkg.exists():
        sys.exit('Output exists; use an empty OUT_DIR.')

    def put(src, dst):
        s = Path(src)
        if s.is_symlink():
            sys.exit('Refusing symlink input: ' + str(s))
        t = pkg / dst
        t.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(s, t)

    put(runtime, 'bin/mgs-runtime')
    put(frontend, 'bin/mgs-frontend')
    for b in ('mgs-runtime', 'mgs-frontend'):
        subprocess.run(['strip', '--strip-debug', str(pkg / 'bin' / b)], check=False)
    put(ROOT / 'engine/third_party/SDL_GameControllerDB/gamecontrollerdb.txt', 'bin/gamecontrollerdb.txt')
    for s in shaders:
        put(s, 'bin/shaders/' + s.name)
    for s in SCRIPTS:
        put(ROOT / 'scripts' / s, 'scripts/' + s)
    for lic in ('LICENSE',):
        put(ROOT / lic, lic)
    for f in sorted((ROOT / 'engine/third_party').glob('*/LICENSE*')) + sorted((ROOT / 'engine/third_party').glob('*/*LICENSE*.txt')):
        put(f, 'licenses/' + f.parent.name + '-' + f.name)
    put(ROOT / 'packaging/THIRD_PARTY_NOTICES.md', 'THIRD_PARTY_NOTICES.md')
    put(ROOT / 'README.md', 'README.md')
    put(ROOT / 'tools/frame-release/steam_shortcut.py', 'steam/steam_shortcut.py')
    put(ROOT / 'tools/frame-release/install-mgsone.sh', 'install-mgsone.sh')
    (pkg / 'install-mgsone.sh').chmod(0o755)
    (pkg / 'scripts/launch_steam_frame.sh').chmod(0o755)
    commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    base = json.loads((ROOT / 'packaging/alpha.json').read_text())
    meta = dict(schema=1, version=a.version, release_tag='v' + a.version,
                target='Steam Frame (SteamOS, Linux AArch64)',
                package=stem + '-install.zip', source_commit=commit,
                upstream_base=base.get('release_tag'), game_data_included=False,
                runtime_sha256=sha(pkg / 'bin/mgs-runtime'))
    floor = glibc_floor(pkg / 'bin/mgs-runtime')
    if floor:
        meta['glibc_floor'] = floor
    (pkg / 'build-info.json').write_text(json.dumps(meta, indent=2) + '\n')
    files = {p.relative_to(pkg).as_posix(): sha(p) for p in sorted(pkg.rglob('*')) if p.is_file()}
    (pkg / 'package-manifest.json').write_text(json.dumps(dict(schema=1, game_data_included=False, files=files), indent=2) + '\n')
    for p in pkg.rglob('*'):
        if p.is_symlink() or p.suffix.lower() in PRIVATE:
            sys.exit('Audit failed: ' + str(p))
    zpath = out / (stem + '-install.zip')
    with zipfile.ZipFile(zpath, 'w', zipfile.ZIP_DEFLATED) as z:
        for p in sorted(pkg.rglob('*')):
            if p.is_file():
                info = zipfile.ZipInfo.from_file(p, p.relative_to(out).as_posix())
                info.compress_type = zipfile.ZIP_DEFLATED
                z.writestr(info, p.read_bytes())
    (out / 'SHA256SUMS').write_text(f'{sha(zpath)}  {zpath.name}\n')
    print(zpath, zpath.stat().st_size, sha(zpath))


main()
