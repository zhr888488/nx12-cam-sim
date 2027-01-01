"""Build a reproducible UTF-8 source ZIP, never an archive of a workstation."""
import argparse
import ast
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PROJECT = 'nx12-cam-sim'
VERSION = '0.2.0-beta.3'
ALLOWED = {'.md','.py','.mjs','.ps1','.cs','.yaml','.yml'}
SPECIAL = {'.gitattributes','.gitignore','LICENSE','tools/release-files.txt',
           'scripts/requirements.txt','bridge/requirements.txt'}
EMBEDDED = {'ear_journal','bounded','path_recovery','inspect_cam','pruning','indexed','planner','prism','stock_display','box_indexed'}
PRIVATE = re.compile(r'(?i)(?:[a-z]:[\\/]+(?:users|desk)[\\/]|/home/[\w.-]+/|[0-9a-f]{32,}'
                     r'|-----BEGIN [A-Z ]*PRIVATE KEY|(?:github_pat_|ghp_|sk-)[a-z0-9_-]{20,}'
                     r'|Bearer\s+[a-z0-9._~-]{24,}|(?:password|api_key|token)\s*=\s*[\'"][^\'"\n]{12,}[\'"])')


def read_sources():
    listed = (ROOT/'tools/release-files.txt').read_text(encoding='utf8').splitlines()
    if not listed or len(set(x.casefold() for x in listed)) != len(listed):
        raise ValueError('Invalid release allowlist')
    data = {}
    for name in sorted(listed):
        path = PurePosixPath(name)
        if (name != str(path) or not name or path.is_absolute() or '..' in path.parts
                or ':' in name or '\\' in name or (name not in SPECIAL and path.suffix not in ALLOWED)):
            raise ValueError('Not a source path: '+name)
        p = ROOT.joinpath(*path.parts)
        if p.resolve(strict=True) != p or p.is_symlink() or not p.is_file() or p.stat().st_nlink != 1:
            raise ValueError('Not a regular source file: '+name)
        text = p.read_text(encoding='utf8')
        if not text.strip() or '\x00' in text or PRIVATE.search(text):
            raise ValueError('Check private or binary content in '+name)
        if p.suffix == '.py':
            compile(text, name, 'exec')
            if p.stem in EMBEDDED:
                ast.parse(text, name, feature_version=(3,6))
        data[name] = text.encode('utf8')
    return data


def build(output):
    output = output.resolve()
    if output.is_relative_to(ROOT):
        raise ValueError('Use a destination outside the repository')
    sources = read_sources()
    archive = f'{PROJECT}-v{VERSION}.zip'
    manifest = {'project':PROJECT,'version':VERSION,'files':[]}
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as z:
        for name, data in sources.items():
            info = zipfile.ZipInfo(PROJECT+'/'+name, date_time=(2000,1,1,0,0,0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            z.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
            manifest['files'].append(dict(path=name,bytes=len(data),sha256=hashlib.sha256(data).hexdigest()))
    with zipfile.ZipFile(buffer) as z:
        if z.testzip() or len(z.namelist()) != len(sources) or any(
                z.read(PROJECT+'/'+name)!=data for name,data in sources.items()):
            raise RuntimeError('Archive verification failed')
    files = {archive:buffer.getvalue(), 'MANIFEST.json':(json.dumps(manifest,indent=2)+'\n').encode()}
    files['SHA256SUMS.txt'] = ''.join(f'{hashlib.sha256(data).hexdigest()}  {key}\n'
                                      for key,data in files.items()).encode('ascii')
    output.mkdir(parents=True,exist_ok=True)
    if any((output/name).exists() for name in files):
        raise FileExistsError('Release already exists. Use a fresh directory.')
    for name,data in files.items():
        with (output/name).open('xb') as f:
            f.write(data)
    print(len(sources),'files;',output/archive)
    print(files['SHA256SUMS.txt'].decode())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('destination',type=Path)
    build(parser.parse_args().destination)
