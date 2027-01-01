"""Launch an isolated NX12 CAM review from Windows Python 3.9+."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
sys.dont_write_bytecode = True
from job_lock import exclusive_cam
from nx_environment import nx_env


def digest(file):
    h = sha256()
    with file.open('rb') as src:
        for block in iter(lambda: src.read(1048576), b''):
            h.update(block)
    return h.hexdigest()


@exclusive_cam()
def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('part', type=Path)
    ap.add_argument('new_directory', type=Path)
    args = ap.parse_args()
    runner = Path(os.environ['UGII_BASE_DIR']) / 'NXBIN' / 'run_journal.exe'
    source = args.part.resolve(strict=True)
    if source.name.casefold() == '测试.prt' or args.part.name.casefold() == '测试.prt':
        ap.error('Reserved blind test input')
    if not runner.is_file() or not source.is_file() or source.suffix.lower() != '.prt':
        ap.error('Check NX12 UGII_BASE_DIR and the input .prt')
    out = args.new_directory.resolve()
    out.mkdir(exist_ok=False)
    copy = out / 'sample.prt'
    report = out / 'review.json'
    original = digest(source)
    shutil.copyfile(source, copy)
    if digest(copy) != original:
        raise RuntimeError('Copy does not match the input; stop')
    env = nx_env(NX12_AUDIT_COPY=str(copy), NX12_AUDIT_OUTPUT=str(report))
    journal = Path(__file__).resolve().with_name('inspect_cam.py')
    subprocess.run([str(runner), str(journal)], env=env, cwd=out, check=True, timeout=240)
    if digest(source) != original or digest(copy) != original:
        raise RuntimeError('Part changed during review; discard these results')
    data = json.loads(report.read_text(encoding='utf-8'))
    if 'error' in data:
        raise RuntimeError(data['error'])
    if data.get('source_sha256') != original:
        raise RuntimeError('Report does not match review request')
    print(report)
    print('Operations:', len(data['operations']), 'Duplicate linear groups:', len(data['same_linear_moves']))
    print('Review only. Not an IPW verification or machine release.')


if __name__ == '__main__':
    main()
