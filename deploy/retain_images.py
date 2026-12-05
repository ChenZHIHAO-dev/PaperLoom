"""Retain the running and previous PaperLoom images after a verified release.

Dry-run by default. Uses only Python's standard library and the host Docker CLI.
No container/volume pruning, remote registry deletion or forced image removal.
"""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

SOURCE = 'https://github.com/ChenZHIHAO-dev/PaperLoom'


def repository(ref):
    return ref.split('@', 1)[0].rsplit(':', 1)[0]


def plan_retention(record, images, containers, configured, source=SOURCE):
    """Require consistent release metadata before considering any deletion."""
    apps = [c for c in containers if
            (c['Config'].get('Labels') or {}).get('com.docker.compose.project') == 'paperloom'
            and (c['Config'].get('Labels') or {}).get('com.docker.compose.service') == 'app']
    if len(apps) != 1:
        raise ValueError('Expected exactly one PaperLoom app container.')
    app = apps[0]
    current, previous = record.get('image'), record.get('previous_image')
    if record.get('phase') != 'docker_active' or not current or not previous:
        raise ValueError('Verified current and previous release records are required.')
    if configured != {'current': [current], 'previous': [previous]} or app['Config']['Image'] != current:
        raise ValueError('Compose, running container and release.json disagree.')
    if not app['State'].get('Running') or app['State'].get('Health', {}).get('Status') != 'healthy':
        raise ValueError('The running app must be healthy before cleanup.')
    by_ref = {tag: img for img in images for tag in img.get('RepoTags') or []}
    if current not in by_ref or previous not in by_ref:
        raise ValueError('Both retained images must exist locally.')
    if by_ref[current]['Id'] != app['Image']:
        raise ValueError('Running image identity differs from the release tag.')
    if (by_ref[current]['Config'].get('Labels') or {}).get('org.opencontainers.image.source') != source:
        raise ValueError('Current image source label differs from the expected repository.')

    # Remember explicitly verified refs, including the original unlabeled bootstrap
    # image, so it can be removed once it is no longer a rollback version.
    known = dict(record.get('image_retention', {}).get('known_images', {}))
    known.update({ref: by_ref[ref]['Id'] for ref in (current, previous)})
    allowed = {repository(ref) for ref in known}
    protected = {by_ref[ref]['Id'] for ref in (current, previous)}
    referenced = {c['Image'] for c in containers}  # Includes stopped containers.
    remove, skipped, observed = [], [], {}
    for img in images:
        tags = img.get('RepoTags') or []
        labels = img['Config'].get('Labels') or {}
        revision = labels.get('org.opencontainers.image.revision', '')
        owned = [tag for tag in tags if repository(tag) in allowed and (
            known.get(tag) == img['Id'] or (
                labels.get('org.opencontainers.image.source') == source
                and re.fullmatch(r'[0-9a-f]{64}', revision)
                and tag.rsplit(':', 1)[-1] == revision))]
        if not owned:
            continue
        observed.update({ref: img['Id'] for ref in owned})
        if img['Id'] in protected:
            continue
        if img['Id'] in referenced:
            skipped.append({'tags': owned, 'reason': 'referenced by a container'})
        elif set(owned) != set(tags) or any(repository(ref) not in allowed
                                           for ref in img.get('RepoDigests') or []):
            skipped.append({'tags': owned, 'reason': 'additional or unverified tags'})
        else:
            remove.extend(owned)
    return {'current': current, 'previous': previous, 'remove': sorted(remove),
            'skipped': skipped, 'known_images': observed}


class Docker:
    def call(self, *args):
        result = subprocess.run(['docker', *args], capture_output=True, text=True, timeout=60)
        if result.returncode:
            # Do not emit inspect/config output, which can contain environment secrets.
            raise RuntimeError('Docker command failed: ' + ' '.join(args[:2]))
        return result.stdout.strip()

    def inventory(self, runtime):
        image_ids = self.call('image', 'ls', '-q', '--no-trunc').splitlines()
        container_ids = self.call('ps', '-aq', '--no-trunc').splitlines()
        images = json.loads(self.call('image', 'inspect', *sorted(set(image_ids)))) if image_ids else []
        containers = json.loads(self.call('container', 'inspect', *container_ids)) if container_ids else []
        configured = {name: self.call('compose', '--project-directory', str(runtime),
                                     '--env-file', str(runtime / env_file), '-f',
                                     str(runtime / 'compose.yaml'), 'config', '--images', 'app').splitlines()
                      for name, env_file in (('current', '.env'), ('previous', '.env.previous'))}
        return images, containers, configured

    def remove(self, ref):
        self.call('image', 'rm', '--no-prune', ref)


def execute(runtime, docker, apply=False, source=SOURCE):
    """Run inside a release maintenance window, after functional verification."""
    path = runtime / 'release.json'
    original = path.read_bytes()
    record = json.loads(original)
    plan = plan_retention(record, *docker.inventory(runtime), source)
    if not apply:
        return dict(plan, mode='preview')
    removed = []
    for ref in plan['remove']:
        if path.read_bytes() != original:
            raise ValueError('Release record changed; stop cleanup and inspect deployment.')
        fresh = plan_retention(record, *docker.inventory(runtime), source)
        if ref not in fresh['remove']:
            raise ValueError('Image state changed; stop cleanup and inspect deployment.')
        docker.remove(ref)
        removed.append(ref)
    if path.read_bytes() != original:
        raise ValueError('Release record changed before retention metadata could be saved.')
    final = plan_retention(record, *docker.inventory(runtime), source)
    record['image_retention'] = {
        'known_images': final['known_images'],
        'last_applied_utc': datetime.now(timezone.utc).isoformat(),
        'removed': removed,
    }
    stat = path.stat()
    with tempfile.NamedTemporaryFile(dir=runtime, prefix='.retention-', delete=False) as stream:
        temporary = Path(stream.name)
        stream.write((json.dumps(record, indent=2) + '\n').encode())
    try:
        temporary.chmod(stat.st_mode & 0o777)
        if hasattr(os, 'chown'):
            os.chown(temporary, stat.st_uid, stat.st_gid)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
    return dict(final, mode='applied', removed=removed)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime', type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument('--source', default=SOURCE)
    parser.add_argument('--apply', action='store_true', help='Remove only verified old image tags.')
    args = parser.parse_args()
    try:
        print(json.dumps(execute(args.runtime.resolve(), Docker(), args.apply, args.source), indent=2))
    except (ValueError, RuntimeError, OSError, subprocess.TimeoutExpired) as error:
        parser.exit(1, str(error) + '\n')
