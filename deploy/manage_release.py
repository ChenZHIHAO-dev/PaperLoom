"""交互式生产发布：拉取、单份 SQLite 备份、版本切换与有界镜像清理。

运行于 Linux 主机；只依赖 Python 标准库、Docker 和同目录 retain_images.py。
回退切换应用镜像并保留当前数据库，数据库快照恢复需要另行确认。
"""
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import tempfile
from urllib.request import ProxyHandler, build_opener

import retain_images

REPOSITORY = 'ghcr.io/chenzhihao-dev/paperloom'
SOURCE = retain_images.SOURCE
VOLUME = 'paperloom_paperloom-data'


def atomic_write(path, content):
    """同目录临时文件原子替换，运行记录和发布参数保持 root 私有。"""
    path = Path(path)
    fd, name = tempfile.mkstemp(prefix='.' + path.name + '-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def target_ref(value):
    value = value.strip()
    tag = value.removeprefix(REPOSITORY + ':')
    if not re.fullmatch('[0-9a-f]{64}', tag):
        raise ValueError('版本必须是完整的 64 位 main 提交 tag，或该 GHCR 镜像完整名称。')
    return REPOSITORY + ':' + tag


def replace_version(content, ref):
    """仅修改公开发布参数；不读取或覆盖 .env.local。"""
    result = content
    for key, value in [('PAPERLOOM_IMAGE', ref.rsplit(':', 1)[0]), ('APP_VERSION', ref.rsplit(':', 1)[1])]:
        pattern = rf'(?m)^{key}=.*$'
        if len(re.findall(pattern, result)) != 1:
            raise ValueError(f'.env 必须包含唯一的 {key}。')
        result = re.sub(pattern, key + '=' + value, result)
    return result


def backup_database(source, target):
    """停止应用后生成一致快照，校验成功才替换唯一的更新前备份。"""
    source, target = Path(source), Path(target)
    if not source.is_file():
        raise ValueError('生产数据库不存在，拒绝创建空库备份。')
    if source.resolve().parent == target.resolve().parent or source.resolve().parent in target.resolve().parents:
        raise ValueError('备份必须位于生产数据库目录之外，不能覆盖生产库。')
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if target.is_symlink():
        raise ValueError('备份目标不能是符号链接。')
    if shutil.disk_usage(target.parent).free < source.stat().st_size * 2 + 16 * 1024 * 1024:
        raise ValueError('备份目录可用空间不足。')
    fd, name = tempfile.mkstemp(prefix='.paperloom-backup-', dir=target.parent)
    os.close(fd)
    temporary = Path(name)
    try:
        with closing(sqlite3.connect(source.resolve().as_uri() + '?mode=ro', uri=True, timeout=15)) as src:
            with closing(sqlite3.connect(temporary)) as dst:
                src.backup(dst)
                if dst.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
                    raise ValueError('数据库备份完整性检查失败。')
                dst.execute('PRAGMA journal_mode=DELETE')
        temporary.chmod(0o600)
        # 既有单文件备份不应存在活跃 WAL；存在时保留它并停止替换。
        if any(Path(str(target) + suffix).exists() for suffix in ('-wal', '-shm')):
            raise ValueError('备份目标存在 WAL/SHM，需先核对其使用者。')
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)


class Manager:
    def __init__(self, runtime, backup):
        self.runtime = Path(runtime).resolve()
        self.backup = Path(backup).absolute()
        self.journal = self.runtime / '.release-transaction.json'
        self.env = dict(os.environ)
        # Compose 插值固定读取文件，不受当前 shell 中 APP_VERSION 等变量影响。
        for file in ('.env', '.env.previous'):
            path = self.runtime / file
            if path.exists():
                for key in re.findall(r'(?m)^([A-Za-z_][A-Za-z0-9_]*)=', path.read_text()):
                    self.env.pop(key, None)
        for key in list(self.env):
            if key.startswith('COMPOSE_'):
                self.env.pop(key)

    def docker(self, *args, stream=False, timeout=90):
        result = subprocess.run(['docker', *args], cwd=self.runtime, env=self.env,
                                text=True, capture_output=not stream, timeout=timeout)
        if result.returncode:
            # config 输出可能包含私密环境值，不打印子进程输出。
            raise RuntimeError('Docker 操作失败：' + ' '.join(args[:3]))
        return result.stdout or ''

    def compose(self, *args, env_file='.env', **kwargs):
        return self.docker('compose', '--project-directory', str(self.runtime), '-p', 'paperloom',
                           '--env-file', str(self.runtime / env_file), '-f', str(self.runtime / 'compose.yaml'),
                           *args, **kwargs)

    def config(self, env_file='.env'):
        return json.loads(self.compose('config', '--format', 'json', env_file=env_file))

    def image(self, ref):
        image = json.loads(self.docker('image', 'inspect', ref))[0]
        labels = image.get('Config', {}).get('Labels') or {}
        if ref.startswith(REPOSITORY + ':'):
            if labels.get('org.opencontainers.image.source') != SOURCE or labels.get('org.opencontainers.image.revision') != ref.rsplit(':', 1)[1]:
                raise ValueError('镜像来源或源码版本标签不匹配。')
        else:
            known = self.record().get('image_retention', {}).get('known_images', {})
            if known.get(ref) != image['Id']:
                raise ValueError('非 GHCR 镜像缺少此前核验的身份记录。')
        return image

    def record(self):
        return json.loads((self.runtime / 'release.json').read_text())

    def current(self):
        cfg = self.config()
        service = cfg['services']['app']
        data_volumes = [v for v in service.get('volumes', []) if v.get('target') == '/data']
        if len(data_volumes) != 1 or data_volumes[0].get('type') != 'volume':
            raise ValueError('生产数据挂载不是预期的单个命名卷。')
        volume = cfg['volumes'][data_volumes[0]['source']]['name']
        if volume != VOLUME or service.get('environment', {}).get('DB_PATH') != '/data/paperloom.sqlite3':
            raise ValueError('数据卷或数据库路径不匹配。')
        ports = [p for p in service.get('ports', []) if p.get('target') == 8091]
        if len(ports) != 1 or ports[0].get('host_ip') != '127.0.0.1':
            raise ValueError('应用端口必须保持既有回环绑定。')
        ids = self.compose('ps', '-a', '-q', 'app').split()
        if len(ids) != 1:
            raise ValueError('需要恰好一个现有 PaperLoom app 容器。')
        app = json.loads(self.docker('inspect', ids[0]))[0]
        labels = app['Config'].get('Labels') or {}
        if labels.get('com.docker.compose.project') != 'paperloom' or labels.get('com.docker.compose.service') != 'app':
            raise ValueError('容器不属于 PaperLoom app。')
        if app['Config']['Image'] != service['image'] or app['Image'] != self.image(service['image'])['Id']:
            raise ValueError('运行镜像与 .env 配置不一致；请先恢复未完成操作。')
        if not app['State'].get('Running') or app['State'].get('Health', {}).get('Status') != 'healthy':
            raise ValueError('当前容器不健康，停止发布和清理。')
        if not any(m.get('Type') == 'volume' and m.get('Name') == VOLUME and m.get('Destination') == '/data' for m in app.get('Mounts', [])):
            raise ValueError('容器实际数据挂载不匹配。')
        return service['image'], app, int(ports[0]['published'])

    def check_http(self, port):
        opener = build_opener(ProxyHandler({}))
        for path in ('/api/v1/health', '/'):
            with opener.open(f'http://127.0.0.1:{port}{path}', timeout=10) as response:
                body = response.read(2 * 1024 * 1024)
                if response.status != 200 or (path.endswith('health') and json.loads(body).get('status') != 'ok') or (path == '/' and b'id="root"' not in body):
                    raise ValueError('应用健康或前端页面检查失败。')

    def save_record(self, current, previous, app, backup_for=None):
        record = self.record()
        record.update(phase='docker_active', image=current, previous_image=previous,
                      source_commit=current.rsplit(':', 1)[1], server_image_id=app['Image'],
                      checked_at=datetime.now(timezone.utc).isoformat(),
                      container={'container_id': app['Id'], 'image_id': app['Image'], 'health': 'healthy', 'running': True})
        digests = self.image(current).get('RepoDigests') or []
        record['image_digest'] = next((d for d in digests if d.startswith(REPOSITORY + '@')), None)
        if backup_for:
            record['database_backup'] = {'path': str(self.backup), 'image_at_backup': backup_for,
                                         'created_at': datetime.now(timezone.utc).isoformat()}
        atomic_write(self.runtime / 'release.json', (json.dumps(record, indent=2) + '\n').encode())

    def pending_check(self):
        if self.journal.exists():
            raise ValueError('发现未完成的发布记录，请先选择“恢复未完成操作”。')

    def cleanup(self):
        self.pending_check()
        current, app, port = self.current()
        previous = self.config('.env.previous')['services']['app']['image']
        self.image(previous)
        self.check_http(port)
        # 手动发布可能只修改了 .env；先以核验过的实际配置同步发布记录。
        self.save_record(current, previous, app)
        docker = retain_images.Docker()
        docker.call = self.docker
        result = retain_images.execute(self.runtime, docker, apply=True)
        print('已删除 PaperLoom 旧镜像标签数：', len(result['removed']))
        for item in result['skipped']:
            print('保留受保护镜像：', ', '.join(item['tags']), item['reason'])

    def recover(self):
        """仅恢复应用配置；数据库不自动覆盖，保留最新用户写入。"""
        journal = json.loads(self.journal.read_text())
        atomic_write(self.runtime / '.env', journal['env'].encode())
        if journal['previous_env'] is None:
            (self.runtime / '.env.previous').unlink(missing_ok=True)
        else:
            atomic_write(self.runtime / '.env.previous', journal['previous_env'].encode())
        self.compose('up', '-d', '--no-build', '--pull', 'never', '--wait', '--wait-timeout', '90', 'app', stream=True, timeout=120)
        current, app, port = self.current()
        self.check_http(port)
        atomic_write(self.runtime / 'release.json', (json.dumps(journal['record'], indent=2) + '\n').encode())
        previous = self.config('.env.previous')['services']['app']['image'] if journal['previous_env'] else current
        self.save_record(current, previous, app)
        if journal.get('backup_ready'):
            record = self.record()
            record['database_backup'] = journal['database_backup']
            atomic_write(self.runtime / 'release.json', (json.dumps(record, indent=2) + '\n').encode())
        elif journal.get('backup_started'):
            # 中断可能发生在快照替换与完成标记之间，不把旧快照归属冒充为已核验。
            record = self.record()
            record['database_backup'] = {'path':str(self.backup), 'state':'interrupted_backup_requires_check'}
            atomic_write(self.runtime / 'release.json', (json.dumps(record, indent=2) + '\n').encode())
        self.journal.unlink()
        print('已恢复操作前的应用版本，当前数据库保持不变。')

    def switch(self, ref=None, pull=True):
        self.pending_check()
        current, _, _ = self.current()
        if ref is None:
            ref = self.config('.env.previous')['services']['app']['image']
        else:
            ref = target_ref(ref)
        if ref == current:
            print('所选版本已经运行，不轮换备份或回退版本。')
            return
        if pull and ref.startswith(REPOSITORY + ':'):
            print('正在从 GHCR 拉取所选镜像…')
            self.docker('pull', ref, stream=True, timeout=1200)
        self.image(ref)
        old_env = (self.runtime / '.env').read_text()
        new_env = replace_version(old_env, ref)
        previous_path = self.runtime / '.env.previous'
        state = {'env': old_env, 'previous_env': previous_path.read_text() if previous_path.exists() else None,
                 'record': self.record(), 'backup_ready': False}
        atomic_write(self.journal, json.dumps(state).encode())
        try:
            print('短暂停止 PaperLoom 写入，生成更新前数据库备份…')
            self.compose('stop', '-t', '30', 'app', stream=True)
            volume = json.loads(self.docker('volume', 'inspect', VOLUME))[0]
            state['backup_started'] = True
            atomic_write(self.journal, json.dumps(state).encode())
            backup_database(Path(volume['Mountpoint']) / 'paperloom.sqlite3', self.backup)
            state.update(backup_ready=True, database_backup={'path':str(self.backup), 'image_at_backup':current,
                         'created_at':datetime.now(timezone.utc).isoformat()})
            atomic_write(self.journal, json.dumps(state).encode())
            atomic_write(previous_path, old_env.encode())
            atomic_write(self.runtime / '.env', new_env.encode())
            self.compose('config', '--quiet')
            self.compose('up', '-d', '--no-build', '--pull', 'never', '--wait', '--wait-timeout', '90', 'app', stream=True, timeout=120)
            active, app, port = self.current()
            if active != ref:
                raise ValueError('运行版本未切换到所选版本。')
            self.check_http(port)
            self.save_record(active, current, app, backup_for=current)
        except Exception:
            print('版本切换失败，尝试恢复原应用配置；数据库不自动覆盖。')
            try:
                self.recover()
            except Exception:
                print('原版本未能恢复；保留事务记录和数据库备份，请排查数据库迁移兼容性后执行 recover。')
            raise
        self.journal.unlink()
        print('版本切换及本机检查通过，数据库备份：', self.backup)
        # 清理失败不回退已经健康的新版本；可单独再次执行 cleanup。
        try:
            self.cleanup()
        except Exception as error:
            print('新版本已运行，但旧镜像清理未完成：', error)

    def status(self):
        current, _, _ = self.current()
        previous = self.config('.env.previous')['services']['app']['image']
        print('当前健康版本：', current)
        print('上一工作版本：', previous)
        print('更新前备份：', self.backup, '(存在)' if self.backup.exists() else '(尚无)')
        print('未完成操作：', '有，需 recover' if self.journal.exists() else '无')
        if self.record().get('image') != current:
            print('发布记录与手动更新后的版本不同；cleanup 会在核验后同步。')


@contextmanager
def release_lock(runtime):
    import fcntl
    fd = os.open(Path(runtime) / '.release.lock', os.O_CREAT | os.O_RDWR, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError('另一个发布操作正在运行。') from None
        yield
    finally:
        os.close(fd)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', nargs='?', choices=['update', 'rollback', 'status', 'cleanup', 'recover'])
    parser.add_argument('version', nargs='?')
    parser.add_argument('--runtime', type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument('--backup', type=Path, default=Path('/var/backups/paperloom/paperloom.sqlite3.pre-release'))
    parser.add_argument('--no-pull', action='store_true', help='使用已拉取并通过身份核验的本地镜像')
    parser.add_argument('--yes', action='store_true', help='确认所选维护操作，供明确的命令行调用使用')
    args = parser.parse_args()
    if os.geteuid() != 0:
        parser.exit(1, '请使用 sudo 执行服务器发布脚本。\n')
    manager = Manager(args.runtime, args.backup)
    action = args.action
    if not action:
        print('PaperLoom 发布维护\n1. 更新（自动拉取镜像）\n2. 回退上一工作版本（保留当前数据库）\n3. 查看状态\n4. 清理旧镜像（保留当前及上一版本）\n5. 恢复未完成操作（保留当前数据库）\n0. 退出')
        action = {'1':'update','2':'rollback','3':'status','4':'cleanup','5':'recover'}.get(input('请选择：').strip())
        if action is None:
            return
    if action == 'update' and not args.version:
        args.version = input('粘贴已发布的完整 main 提交 tag 或 GHCR 镜像名称：').strip()
    if action != 'status' and not args.yes:
        if input('将执行上述维护操作；更新/回退会短暂停止网站。输入 yes 继续：').strip().lower() != 'yes':
            print('已取消。')
            return
    try:
        with release_lock(manager.runtime):
            if action == 'update':
                manager.switch(args.version, pull=not args.no_pull)
            elif action == 'rollback':
                manager.switch(pull=False)
            else:
                getattr(manager, action)()
    except (ValueError, RuntimeError, OSError, KeyError, subprocess.TimeoutExpired) as error:
        parser.exit(1, str(error) + '\n')
    except KeyboardInterrupt:
        parser.exit(130, '操作中断；若有未完成记录，重新运行并选择恢复。\n')


if __name__ == '__main__':
    main()
