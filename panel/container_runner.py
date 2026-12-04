#!/usr/bin/env python3
"""Docker: защищённый env → UID 10001 → flock → check/run/расписание.

Постоянные файлы живут в /data; блокировка общая для ручных и фоновых запусков.
"""
import fcntl
import os
from pathlib import Path
import shlex
import signal
import sys
import time

import routing_updater as updater


def read_config(path):
    values = {}
    for line in Path(path).read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        key, separator, value = line.partition('=')
        key, value = key.strip(), value.strip()
        if not separator or not key.startswith(('PASARGUARD_', 'RU_')) or not key.replace('_', '').isalnum():
            raise ValueError('Недопустимая строка конфигурации')
        if value.startswith(('"', "'")):
            parts = shlex.split(value, comments=False)
            if len(parts) != 1:
                raise ValueError('Неверные кавычки конфигурации')
            value = parts[0]
        values[key] = value
    return values


def locked_run(command):
    # flock освобождается ядром и при аварийном завершении процесса.
    with open('/data/.updater.lock', 'a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print('Другой запуск routing-updater уже выполняется', flush=True)
            return 1
        return updater.main(command)


def main():
    try:
        values = read_config('/run/secrets/routing-updater.env')
        os.environ.update(values)
        os.environ['RU_TEMPLATE'] = '/config/template.json'
        os.environ['RU_OUTPUT_DIR'] = '/data'
        if os.geteuid() == 0:
            os.setgroups([])
            os.setgid(10001)
            os.setuid(10001)
        command = sys.argv[1:] or ['check']
        if command[0] != 'schedule':
            return locked_run(command)
        interval = int(values.get('RU_INTERVAL_SECONDS', '3600'))
        if interval < 60:
            raise ValueError('Интервал должен быть не меньше 60 секунд')
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
        while True:
            result = locked_run(['run'])
            print('Проход завершён; код: '+str(result), flush=True)
            Path('/tmp/last-attempt').touch()
            # После ошибки повторяем попытку через тот же интервал.
            time.sleep(interval)
    except (OSError, ValueError):
        print('FAIL: проверьте настройки, права файлов и интервал', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
