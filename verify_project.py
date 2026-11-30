"""Run the original unittest regression, then the two-station transfer fixture."""
import subprocess
import sys
from pathlib import Path


def run(command, label):
    print(f'== {label} ==', flush=True)
    completed = subprocess.run(command, cwd=Path(__file__).resolve().parent)
    return completed.returncode == 0


def main():
    steps = [
        ([sys.executable, '-B', 'check_project.py'], 'unittest regression'),
        ([sys.executable, '-B', 'transfer_fixture.py'], 'two-station transfer fixture'),
    ]
    ok = True
    for command, label in steps:
        if not run(command, label):
            ok = False
    print('VERIFY_SUMMARY result=' + ('PASS' if ok else 'FAIL'))
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
