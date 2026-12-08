"""发布失败、单份备份和回退的数据安全检查，不需要实际 Docker。"""
import json
from contextlib import closing, contextmanager
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1]))
import manage_release as release

OLD = release.REPOSITORY + ':' + '1' * 64
NEW = release.REPOSITORY + ':' + '2' * 64
OLDER = release.REPOSITORY + ':' + '0' * 64


@contextmanager
def database(path):
    with closing(sqlite3.connect(path)) as db:
        with db:
            yield db


class FakeManager(release.Manager):
    def __init__(self, root):
        root = Path(root)
        (root / '.env').write_text(f'PAPERLOOM_IMAGE={release.REPOSITORY}\nAPP_VERSION={"1"*64}\nAPP_PORT=8091\n')
        (root / '.env.previous').write_text(release.replace_version((root / '.env').read_text(), OLDER))
        (root / 'release.json').write_text(json.dumps({'phase':'docker_active','image':OLD,'previous_image':OLDER,'image_retention':{'known_images':{'bootstrap':'id0'}}}))
        (root / 'data').mkdir()
        self.database = root / 'data' / 'paperloom.sqlite3'
        with database(self.database) as db:
            db.execute('CREATE TABLE notes (value TEXT)')
            db.execute("INSERT INTO notes VALUES ('preserved')")
        super().__init__(root, root / 'backups' / 'pre-release.sqlite3')
        self.backup.parent.mkdir()
        self.running = OLD
        self.commands = []
        self.fail_pull = False
        self.fail_target = False
        self.fail_recovery = False
        self.fail_cleanup = False
        self.cleaned = False

    def config(self, env_file='.env'):
        text = (self.runtime / env_file).read_text()
        version = next(line.split('=',1)[1] for line in text.splitlines() if line.startswith('APP_VERSION='))
        return {'services':{'app':{'image':release.REPOSITORY + ':' + version}}}

    def current(self):
        configured = self.config()['services']['app']['image']
        if self.running != configured:
            raise ValueError('mismatch')
        return configured, {'Id':'container','Image':'id-'+configured[-1]}, 8091

    def image(self, ref):
        return {'Id':'id-'+ref[-1], 'RepoDigests':[]}

    def check_http(self, port):
        pass

    def compose(self, *args, **kwargs):
        self.commands.append(args)
        if args[0] == 'stop':
            self.running = None
        if args[0] == 'up':
            ref = self.config()['services']['app']['image']
            if (ref == NEW and self.fail_target) or (ref == OLD and self.fail_recovery):
                raise RuntimeError('start failed')
            self.running = ref
        return ''

    def docker(self, *args, **kwargs):
        self.commands.append(args)
        if args[0] == 'pull' and self.fail_pull:
            raise RuntimeError('pull failed')
        if args[:2] == ('volume','inspect'):
            return json.dumps([{'Mountpoint':str(self.database.parent)}])
        return ''

    def cleanup(self):
        if self.fail_cleanup:
            raise RuntimeError('cleanup failed')
        self.cleaned = True


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.manager = FakeManager(self.root)
        patcher = patch('builtins.print')
        patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self):
        self.temp.cleanup()

    def test_update_rotates_exactly_one_previous_and_keeps_database(self):
        self.manager.switch(NEW)
        self.assertEqual(self.manager.running, NEW)
        self.assertEqual(self.manager.config('.env.previous')['services']['app']['image'], OLD)
        self.assertEqual(self.manager.record()['previous_image'], OLD)
        self.assertEqual(self.manager.record()['image_retention']['known_images'], {'bootstrap':'id0'})
        self.assertTrue(self.manager.cleaned)
        self.assertFalse(self.manager.journal.exists())
        with database(self.manager.backup) as db:
            self.assertEqual(db.execute('SELECT value FROM notes').fetchone(), ('preserved',))
        self.assertEqual(len(list(self.manager.backup.parent.glob('pre-release*'))), 1)

    def test_same_version_does_not_pull_or_overwrite_backup(self):
        self.manager.backup.write_bytes(b'existing backup')
        previous = (self.root / '.env.previous').read_bytes()
        self.manager.switch(OLD)
        self.assertEqual(self.manager.commands, [])
        self.assertEqual(self.manager.backup.read_bytes(), b'existing backup')
        self.assertEqual(previous, (self.root / '.env.previous').read_bytes())

    def test_pull_failure_does_not_stop_or_change_configuration(self):
        self.manager.fail_pull = True
        with self.assertRaises(RuntimeError):
            self.manager.switch(NEW)
        self.assertEqual(self.manager.running, OLD)
        self.assertFalse(self.manager.backup.exists())
        self.assertFalse(self.manager.journal.exists())

    def test_failed_new_start_recovers_old_configuration_without_deleting_images(self):
        self.manager.fail_target = True
        with self.assertRaises(RuntimeError):
            self.manager.switch(NEW)
        self.assertEqual(self.manager.running, OLD)
        self.assertEqual(self.manager.config('.env.previous')['services']['app']['image'], OLDER)
        self.assertEqual(self.manager.record()['database_backup']['image_at_backup'], OLD)
        self.assertFalse(self.manager.journal.exists())
        self.assertFalse(self.manager.cleaned)

    def test_failed_recovery_leaves_journal_for_explicit_retry(self):
        self.manager.fail_target = self.manager.fail_recovery = True
        with self.assertRaises(RuntimeError):
            self.manager.switch(NEW)
        self.assertTrue(self.manager.journal.exists())
        self.manager.fail_recovery = False
        self.manager.recover()
        self.assertFalse(self.manager.journal.exists())
        self.assertEqual(self.manager.running, OLD)

    def test_rollback_keeps_user_writes_and_makes_new_version_the_previous(self):
        self.manager.switch(NEW)
        with database(self.manager.database) as db:
            db.execute("INSERT INTO notes VALUES ('after update')")
        self.manager.switch(pull=False)
        self.assertEqual(self.manager.running, OLD)
        self.assertEqual(self.manager.record()['previous_image'], NEW)
        with database(self.manager.database) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM notes').fetchone()[0], 2)
        self.assertEqual(len(list(self.manager.backup.parent.glob('pre-release*'))), 1)

    def test_existing_journal_blocks_new_release(self):
        self.manager.journal.write_text('{}')
        with self.assertRaises(ValueError):
            self.manager.switch(NEW)
        self.assertEqual(self.manager.commands, [])

    def test_cleanup_failure_keeps_successful_new_release(self):
        self.manager.fail_cleanup = True
        self.manager.switch(NEW)
        self.assertEqual(self.manager.running, NEW)
        self.assertEqual(self.manager.record()['image'], NEW)
        self.assertFalse(self.manager.journal.exists())

    def test_missing_database_does_not_replace_existing_backup(self):
        self.manager.backup.write_bytes(b'existing')
        with self.assertRaises(ValueError):
            release.backup_database(self.root / 'missing.sqlite3', self.manager.backup)
        self.assertEqual(self.manager.backup.read_bytes(), b'existing')

    def test_invalid_tag_and_duplicate_env_are_rejected(self):
        for tag in ('latest','../other','other/repo:'+ 'a'*64,'a'*40):
            with self.assertRaises(ValueError):
                release.target_ref(tag)
        with self.assertRaises(ValueError):
            release.replace_version('APP_VERSION=1\nAPP_VERSION=2\n', NEW)

    def test_backup_inside_production_directory_is_rejected(self):
        before = self.manager.database.read_bytes()
        for target in (self.manager.database, self.manager.database.parent / 'other.sqlite3', self.manager.database.parent / 'nested' / 'snapshot.sqlite3'):
            with self.assertRaises(ValueError):
                release.backup_database(self.manager.database, target)
        self.assertEqual(before, self.manager.database.read_bytes())

    def test_recovery_reconciles_preexisting_stale_release_record(self):
        (self.root / 'release.json').write_text(json.dumps({'image':OLDER}))
        self.manager.fail_target = True
        with self.assertRaises(RuntimeError):
            self.manager.switch(NEW)
        self.assertEqual(self.manager.record()['image'], OLD)

    def test_shell_interpolation_values_are_removed_without_touching_secrets_file(self):
        (self.root / '.env.local').write_text('TOKEN=private')
        with patch.dict(os.environ, {'APP_VERSION':'wrong','COMPOSE_FILE':'other.yaml','TOKEN':'outside'}):
            manager = release.Manager(self.root, self.manager.backup)
        self.assertNotIn('APP_VERSION', manager.env)
        self.assertNotIn('COMPOSE_FILE', manager.env)
        self.assertEqual((self.root / '.env.local').read_text(), 'TOKEN=private')

    @unittest.skipIf(os.name == 'nt', 'Linux release lock')
    def test_concurrent_release_is_rejected(self):
        with release.release_lock(self.root):
            with self.assertRaises(ValueError):
                with release.release_lock(self.root):
                    self.fail('second lock acquired')


if __name__ == '__main__':
    unittest.main()
