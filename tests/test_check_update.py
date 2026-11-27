"""Exercise the update shell script with real Git and small pipeline fixtures."""
import datetime
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "tools/check_update.sh"


class UpdateTests(unittest.TestCase):
    def test_commit_modes(self):
        for changed, dry_run in [(False, False), (True, False), (True, True)]:
            with self.subTest(changed=changed, dry_run=dry_run), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)

                def run(*args, **kwargs):
                    return subprocess.run(args, cwd=root, check=True, capture_output=True, text=True, **kwargs).stdout.strip()

                (root / 'tools').mkdir()
                (root / 'docs/il').mkdir(parents=True)
                shutil.copy(SCRIPT, root / 'tools/check_update.sh')
                (root / 'docs/il/test.geojson').write_text('old')
                (root / 'docs/manifest.json').write_text(json.dumps({'surum': '2026-11-20', 'min_m2': 500, 'kontrol': '2026-11-20'}))
                (root / 'unrelated.txt').write_text('original')
                (root / 'tools/osm_extract.py').write_text('')
                (root / 'tools/build_package.py').write_text('''import pathlib, shutil, sys
out = pathlib.Path(sys.argv[2])
shutil.copytree('docs', out)
(out / 'il/test.geojson').write_text('new')
''')
                (root / 'tools/compare.py').write_text(f'print("Öneriler: test")\nraise SystemExit({int(changed)})\n')
                fake_python = root / 'python-header'
                fake_python.write_text('#!/bin/sh\nif [ "$1" = -c ]; then echo 2026-11-21; else exec python3 "$@"; fi\n')
                fake_python.chmod(0o755)
                run('git', 'init', '-q')
                run('git', 'config', 'user.name', 'Test')
                run('git', 'config', 'user.email', 'test@example.com')
                run('git', 'add', '.')
                run('git', 'commit', '-qm', 'Initial')
                remote = root / 'remote.git'
                run('git', 'init', '--bare', '-q', str(remote))
                run('git', 'remote', 'add', 'origin', str(remote))
                branch = run('git', 'branch', '--show-current')
                run('git', 'push', '-u', 'origin', branch)
                initial = run('git', 'rev-parse', 'HEAD')
                (root / 'unrelated.txt').write_text('staged change')
                run('git', 'add', 'unrelated.txt')
                env = dict(os.environ, PY=str(fake_python), YAYIMLAMA='1' if dry_run else '')
                run('sh', 'tools/check_update.sh', 'fixture.pbf', env=env)
                self.assertEqual(run('git', 'diff', '--cached', '--name-only'), 'unrelated.txt')
                self.assertEqual(run('git', 'rev-list', '--count', 'HEAD'), '1' if dry_run else '2')
                self.assertEqual(run('git', '--git-dir', str(remote), 'rev-parse', f'refs/heads/{branch}'),
                                 initial if dry_run else run('git', 'rev-parse', 'HEAD'))
                manifest = json.loads((root / 'docs/manifest.json').read_text())
                if not dry_run:
                    if not changed:
                        self.assertEqual(manifest['kontrol'], datetime.date.today().isoformat())
                        self.assertEqual(manifest['surum'], '2026-11-20')
                    self.assertEqual(run('git', 'diff', '--name-only', '--', 'docs', 'KONTROLLER.md'), '')
                    # Even another check on the same day must create a commit.
                    run('sh', 'tools/check_update.sh', 'fixture.pbf', env=env)
                    self.assertEqual(run('git', 'rev-list', '--count', 'HEAD'), '3')
                    self.assertEqual(run('git', '--git-dir', str(remote), 'rev-parse', f'refs/heads/{branch}'),
                                     run('git', 'rev-parse', 'HEAD'))
                    # A rejected push must report failure and retain the local commit.
                    hook = remote / 'hooks/pre-receive'
                    hook.write_text('#!/bin/sh\nexit 1\n')
                    hook.chmod(0o755)
                    result = subprocess.run(['sh', 'tools/check_update.sh', 'fixture.pbf'],
                                            cwd=root, env=env, capture_output=True, text=True)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn('Push başarısız', result.stderr)
                    self.assertEqual(run('git', 'rev-list', '--count', 'HEAD'), '4')
                    self.assertEqual(run('git', '--git-dir', str(remote), 'rev-list', '--count', f'refs/heads/{branch}'), '3')
                else:
                    self.assertFalse((root / 'KONTROLLER.md').exists())
                    self.assertEqual(manifest['kontrol'], '2026-11-20')


if __name__ == '__main__':
    unittest.main()
