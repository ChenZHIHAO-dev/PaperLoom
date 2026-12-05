"""Safety checks for destructive image-retention decisions; no Docker required."""
import copy
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location('retention', Path(__file__).parents[1] / 'retain_images.py')
retention = importlib.util.module_from_spec(spec)
spec.loader.exec_module(retention)
REPO = 'ghcr.io/chenzhihao-dev/paperloom'


def image(number, repo=REPO, source=retention.SOURCE):
    revision = str(number) * 64
    return {'Id': 'sha256:' + revision, 'RepoTags': [repo + ':' + revision], 'Config': {'Labels': {
        'org.opencontainers.image.source': source, 'org.opencontainers.image.revision': revision}}}


class RetentionTests(unittest.TestCase):
    def setUp(self):
        self.images = [image(n) for n in (1, 2, 3)]
        self.current, self.previous = [self.images[n]['RepoTags'][0] for n in (2, 1)]
        self.record = {'phase': 'docker_active', 'image': self.current, 'previous_image': self.previous}
        self.containers = [{'Image': self.images[2]['Id'], 'Config': {'Image': self.current, 'Labels': {
            'com.docker.compose.project': 'paperloom', 'com.docker.compose.service': 'app'}},
            'State': {'Running': True, 'Health': {'Status': 'healthy'}}}]

    def plan(self):
        return retention.plan_retention(self.record, self.images, self.containers,
                                        {'current': [self.current], 'previous': [self.previous]})

    def test_v3_keeps_v3_v2_and_removes_only_v1(self):
        self.assertEqual(self.plan()['remove'], self.images[0]['RepoTags'])

    def test_unrelated_repository_is_untouched_even_with_matching_label(self):
        self.images.insert(0, image(4, repo='another/project'))
        self.assertEqual(len(self.plan()['remove']), 1)

    def test_stopped_container_reference_is_protected(self):
        self.containers.append({'Image': self.images[0]['Id'], 'Config': {'Labels': {}}, 'State': {'Running': False}})
        self.assertEqual(self.plan()['remove'], [])
        self.assertTrue(self.plan()['skipped'])

    def test_other_tag_sharing_the_same_image_is_protected(self):
        self.images[0]['RepoTags'].append('another/project:shared')
        self.assertEqual(self.plan()['remove'], [])

    def test_other_repository_digest_is_protected(self):
        self.images[0]['RepoDigests'] = ['another/project@sha256:' + 'a' * 64]
        self.assertEqual(self.plan()['remove'], [])

    def test_unhealthy_or_stale_release_refuses_cleanup(self):
        self.containers[0]['State']['Health']['Status'] = 'unhealthy'
        with self.assertRaises(ValueError): self.plan()
        self.containers[0]['State']['Health']['Status'] = 'healthy'
        self.record['image'] = self.previous
        with self.assertRaises(ValueError): self.plan()

    def test_missing_previous_version_refuses_cleanup(self):
        self.images.pop(1)
        with self.assertRaises(ValueError): self.plan()

    def test_rollback_config_mismatch_refuses_cleanup(self):
        with self.assertRaises(ValueError):
            retention.plan_retention(self.record, self.images, self.containers,
                                     {'current': [self.current], 'previous': [self.current]})

    def test_unlabeled_bootstrap_requires_recorded_identity(self):
        bootstrap = image(4, repo='paperloom')
        bootstrap['RepoTags'] = ['paperloom:bootstrap']
        bootstrap['Config']['Labels'] = None
        self.images.append(bootstrap)
        self.assertNotIn('paperloom:bootstrap', self.plan()['remove'])
        self.record['image_retention'] = {'known_images': {'paperloom:bootstrap': bootstrap['Id']}}
        self.assertIn('paperloom:bootstrap', self.plan()['remove'])
        self.record['image_retention']['known_images']['paperloom:bootstrap'] = 'sha256:wrong'
        self.assertNotIn('paperloom:bootstrap', self.plan()['remove'])

    def test_preview_never_deletes_or_writes_and_apply_is_idempotent(self):
        owner = self
        class FakeDocker:
            def __init__(self): self.images, self.deleted = copy.deepcopy(owner.images), []
            def inventory(self, runtime):
                return self.images, owner.containers, {'current': [owner.current], 'previous': [owner.previous]}
            def remove(self, ref):
                self.deleted.append(ref)
                self.images = [i for i in self.images if ref not in i['RepoTags']]
        docker = FakeDocker()
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / 'release.json'
            path.write_text(json.dumps(self.record))
            original = path.read_bytes()
            retention.execute(root, docker)
            self.assertEqual(docker.deleted, [])
            self.assertEqual(path.read_bytes(), original)
            retention.execute(root, docker, apply=True)
            self.assertEqual(docker.deleted, self.images[0]['RepoTags'])
            retention.execute(root, docker, apply=True)
            self.assertEqual(len(docker.deleted), 1)

    def test_new_container_reference_during_apply_stops_deletion(self):
        owner = self
        class ChangingDocker:
            calls = 0
            def inventory(self, runtime):
                self.calls += 1
                containers = copy.deepcopy(owner.containers)
                if self.calls > 1:
                    containers.append({'Image': owner.images[0]['Id'], 'Config': {'Labels': {}}})
                return owner.images, containers, {'current': [owner.current], 'previous': [owner.previous]}
            def remove(self, ref): raise AssertionError('Must not remove a newly referenced image')
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'release.json').write_text(json.dumps(self.record))
            with self.assertRaises(ValueError): retention.execute(root, ChangingDocker(), apply=True)


if __name__ == '__main__':
    unittest.main()
