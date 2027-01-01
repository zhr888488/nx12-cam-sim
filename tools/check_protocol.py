"""Local synthetic MCP transport checks. Never execute NX or submit an input."""
import asyncio
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'bridge'))
from configure import configure
from smoke import main


if __name__ == '__main__':
    if not __debug__ or sys.platform != 'win32':
        sys.exit('Use Windows Python 3.11 with assertions enabled')
    print('Synthetic runner path only. NOT an NX or licensing check.')
    with TemporaryDirectory() as temp:
        root = Path(temp)
        nx = root/'marker'
        (nx/'NXBIN').mkdir(parents=True)
        (nx/'NXBIN'/'run_journal.exe').touch()
        for choice in ['WorkBuddy', 'Antigravity', 'MCP', 'Doubao']:
            directory = configure(root/choice, nx, client=choice)
            report = asyncio.run(main(directory, 'http' if choice == 'Doubao' else choice))
            assert report['ready'] and report['offline_only'] and not report['accepted']
