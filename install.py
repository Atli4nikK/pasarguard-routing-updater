#!/usr/bin/env python3
"""Мастер Docker/systemd: настройки → backup → check → явное включение расписания."""
import argparse
import getpass
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
TARGET = Path('/opt/pasarguard-routing-updater-docker')
CONF = Path('/etc/pasarguard-routing-updater')
BACKUPS = Path('/var/backups/pasarguard-routing-updater')


def read_config(path):
    # Не импортируем Linux-only flock в установщик на других платформах.
    values = {}
    import shlex
    for line in Path(path).read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        key, sep, value = line.partition('=')
        key, value = key.strip(), value.strip()
        if not sep or not key.startswith(('PASARGUARD_', 'RU_')) or not key.replace('_', '').isalnum():
            raise ValueError('Недопустимая строка конфигурации')
        if value.startswith(('"', "'")):
            parts = shlex.split(value, comments=False)
            if len(parts) != 1:
                raise ValueError('Неверные кавычки конфигурации')
            value = parts[0]
        values[key] = value
    return values


def config_text(values):
    lines = []
    for key, value in values.items():
        if any(c in value for c in '\n\r\0'):
            raise ValueError('Переводы строк в настройках недопустимы')
        escaped = value.replace('\\', '\\\\').replace('"', '\\"')
        lines.append(key+'="'+escaped+'"\n')
    return ''.join(lines)


def write_config(path, values):
    staged = path.with_suffix('.env.new')
    fd = os.open(staged, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.fchmod(fd, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as stream:
        stream.write(config_text(values))
    os.replace(staged, path)


def wizard(values):
    values = dict(values)
    for key, label, default in [
        ('PASARGUARD_URL', 'HTTPS URL PasarGuard', ''),
        ('PASARGUARD_USERNAME', 'Логин API', 'admin'),
        ('RU_PUBLIC_BASE', 'Публичный HTTPS адрес баз, либо пусто без зеркала', ''),
    ]:
        old = values.get(key, default)
        values[key] = input(label+' ['+old+']: ').strip() or old
    password = getpass.getpass('Пароль API (Enter — сохранить прежний): ')
    if password:
        values['PASARGUARD_PASSWORD'] = password
    if not values.get('PASARGUARD_PASSWORD') or values['PASARGUARD_PASSWORD'] == 'change-me':
        raise ValueError('Нужен пароль API')
    return values


def compose(*args):
    return ['docker', 'compose', '-p', 'pasarguard-routing-updater', '-f', str(TARGET/'compose.yaml'), *args]


def backup(paths):
    existing = [p for p in paths if p.exists()]
    if not existing:
        return
    BACKUPS.mkdir(mode=0o700, parents=True, exist_ok=True)
    destination = BACKUPS/str(time.time_ns())
    destination.mkdir(mode=0o700)
    for number, path in enumerate(existing):
        target = destination/(str(number)+'-'+path.name)
        if path.is_dir():
            shutil.copytree(path, target, ignore=shutil.ignore_patterns('data', '__pycache__'))
        else:
            shutil.copy2(path, target)
    print('Backup: '+str(destination))
    return destination


def docker_install(values, template):
    url = urlsplit(values.get('PASARGUARD_URL', ''))
    if url.scheme != 'https' or url.hostname in {'localhost', '127.0.0.1', '::1'}:
        raise ValueError('Docker требует HTTPS URL API, доступный из контейнера; localhost указывает на сам контейнер')
    subprocess.run(['docker', 'compose', 'version'], check=True, stdout=subprocess.DEVNULL)
    saved = backup([TARGET])
    if saved and (TARGET/'compose.yaml').exists():
        cid = subprocess.check_output(compose('ps', '-a', '-q', 'scheduler'), text=True).strip()
        if cid:
            image = subprocess.check_output(['docker', 'inspect', '--format', '{{.Image}}', cid], text=True).strip()
        else:
            # compose down удаляет контейнер, но прежний локальный образ остаётся.
            try:
                image = subprocess.check_output(['docker', 'image', 'inspect', '--format', '{{.Id}}',
                                                  'pasarguard-routing-updater:local'],
                                                 text=True, stderr=subprocess.DEVNULL).strip()
            except subprocess.CalledProcessError:
                image = ''
        if image:
            tag = 'pasarguard-routing-updater-rollback:'+str(time.time_ns())
            subprocess.run(['docker', 'tag', image, tag], check=True)
            (saved/'image-before.txt').write_text(tag+'\n')
    # Nginx должен проходить к data; сами секреты остаются 0600.
    TARGET.mkdir(mode=0o755, parents=True, exist_ok=True)
    for name in ['Dockerfile', 'compose.yaml', '.dockerignore', 'LICENSE', 'NOTICE', 'README.md']:
        shutil.copyfile(ROOT/name, TARGET/name)
    shutil.copytree(ROOT/'panel', TARGET/'panel', dirs_exist_ok=True, ignore=shutil.ignore_patterns('__pycache__'))
    data = TARGET/'data'
    if not data.exists():
        data.mkdir(mode=0o755)
        os.chown(data, 10001, 10001)
    subprocess.run(compose('build', 'updater'), check=True)
    values['RU_TEMPLATE'] = '/config/template.json'
    values['RU_OUTPUT_DIR'] = '/data'
    write_config(TARGET/'routing-updater.env', values)
    if template or not (TARGET/'template.json').exists():
        shutil.copyfile(template or ROOT/'panel/template.json', TARGET/'template.json')
        (TARGET/'template.json').chmod(0o644)
    subprocess.run(compose('run', '--rm', '--no-deps', 'updater', 'check'), check=True)


def systemd_install(values, template):
    if not shutil.which('systemctl'):
        raise ValueError('Нужен systemd')
    backup([CONF, Path('/usr/local/sbin/pasarguard-routing-updater'),
            Path('/etc/systemd/system/pasarguard-routing-updater.service'),
            Path('/etc/systemd/system/pasarguard-routing-updater.timer')])
    CONF.mkdir(mode=0o750, parents=True, exist_ok=True)
    values['RU_TEMPLATE'] = str(CONF/'template.json')
    values['RU_OUTPUT_DIR'] = '/var/lib/pasarguard-routing-updater'
    write_config(CONF/'routing-updater.env', values)
    if template or not (CONF/'template.json').exists():
        shutil.copyfile(template or ROOT/'panel/template.json', CONF/'template.json')
    subprocess.run(['bash', str(ROOT/'panel/routing-updater.sh'), 'install'],
                   env={**os.environ, 'RU_ENABLE_TIMER': 'false'}, check=True)
    # Передаём значения напрямую: проверяем ровно подготовленную конфигурацию.
    subprocess.run(['python3', '/usr/local/sbin/pasarguard-routing-updater', 'check'],
                   env={**os.environ, **values}, check=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime', choices=['docker', 'systemd'])
    parser.add_argument('--config', type=Path)
    parser.add_argument('--template', type=Path)
    parser.add_argument('--non-interactive', action='store_true')
    parser.add_argument('--enable', action='store_true', help='Явно разрешить записи в API по расписанию после check')
    parser.add_argument('--check-source', action='store_true')
    args = parser.parse_args(argv)
    if args.check_source:
        for path in [ROOT/'install.py', *list((ROOT/'panel').glob('*.py'))]:
            compile(path.read_text(encoding='utf-8'), str(path), 'exec')
        for name in ['Dockerfile', 'compose.yaml', '.dockerignore', 'panel/template.json', 'LICENSE', 'NOTICE']:
            if not (ROOT/name).is_file():
                raise ValueError('Отсутствует файл модуля')
        subprocess.run(['bash', '-n', str(ROOT/'panel/routing-updater.sh')], check=True)
        print('PASS: исходники проверены; система не изменена')
        return
    if sys.platform != 'linux' or os.geteuid() != 0:
        raise ValueError('Нужен root на Linux')
    runtime = args.runtime or ('docker' if (TARGET/'routing-updater.env').exists() else
                               'systemd' if (CONF/'routing-updater.env').exists() else 'docker')
    path = args.config or (TARGET/'routing-updater.env' if runtime == 'docker' else CONF/'routing-updater.env')
    values = read_config(path if path.exists() else ROOT/'panel/routing-updater.env.example')
    if args.non_interactive and not path.exists():
        raise ValueError('Укажите готовый --config FILE для автоматической установки')
    if not args.non_interactive:
        if not sys.stdin.isatty():
            raise ValueError('Нужен терминал SSH -t либо --non-interactive --config FILE')
        values = wizard(values)
    # При обновлении работающий планировщик не должен писать одновременно с check.
    # Остановку существующего расписания выполняет оператор по README до обновления.
    if runtime == 'docker':
        if (TARGET/'compose.yaml').exists() and subprocess.check_output(compose('ps', '-q', 'scheduler'), text=True).strip():
            raise ValueError('Перед обновлением остановите scheduler по README; файлы ещё не изменены')
        docker_install(values, args.template)
    else:
        active = subprocess.run(['systemctl', 'is-active', '--quiet', 'pasarguard-routing-updater.timer']).returncode == 0
        running = subprocess.run(['systemctl', 'is-active', '--quiet', 'pasarguard-routing-updater.service']).returncode == 0
        if active or running:
            raise ValueError('Перед обновлением остановите timer и дождитесь завершения service по README')
        systemd_install(values, args.template)
    enable = args.enable
    if not args.non_interactive and not enable:
        enable = input('Check завершён. Разрешить обновления PasarGuard по расписанию? [y/N]: ').strip().lower() in {'y', 'yes', 'да'}
    if enable:
        if runtime == 'docker':
            subprocess.run(compose('--profile', 'enabled', 'up', '-d', '--no-build', 'scheduler'), check=True)
        else:
            subprocess.run(['systemctl', 'enable', '--now', 'pasarguard-routing-updater.timer'], check=True)
    print('PASS: установка завершена; расписание '+('включено' if enable else 'не включено'))


if __name__ == '__main__':
    try:
        main()
    except ValueError as error:
        print('FAIL: '+str(error), file=sys.stderr)
        sys.exit(1)
    except (OSError, subprocess.SubprocessError):
        print('FAIL: установка остановлена; проверьте настройки, Docker/systemd и предыдущий вывод', file=sys.stderr)
        sys.exit(1)
