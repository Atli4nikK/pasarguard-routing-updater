#!/usr/bin/env bash
# Скачать только публичный модуль и открыть мастер через терминал.
set -euo pipefail
if [[ "${1:-}" == --help ]]; then
  echo 'install.sh [--runtime docker|systemd] [--check-source] [--non-interactive --config FILE] [--template FILE] [--enable]'
  exit 0
fi
command -v python3 >/dev/null || { echo 'Нужен python3'; exit 1; }
stage=$(mktemp -d)
trap 'rm -rf -- "$stage"' EXIT
python3 - "$stage" <<'PY'
import io, pathlib, sys, urllib.request, zipfile
url = 'https://codeload.github.com/Atli4nikK/pasarguard-routing-updater/zip/refs/heads/master'
with urllib.request.urlopen(url, timeout=60) as response:
    data = response.read(8 * 1024 * 1024 + 1)
if len(data) > 8 * 1024 * 1024:
    raise SystemExit('Архив слишком большой')
archive = zipfile.ZipFile(io.BytesIO(data))
for name in ['install.py', 'Dockerfile', 'compose.yaml', '.dockerignore', 'LICENSE', 'NOTICE', 'README.md',
             'panel/routing_updater.py', 'panel/container_runner.py', 'panel/routing-updater.sh',
             'panel/routing-updater.env.example', 'panel/template.json']:
    path = pathlib.Path(sys.argv[1])/name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(archive.read('pasarguard-routing-updater-master/'+name))
PY
case " ${*} " in
  *' --check-source '*|*' --non-interactive '*) python3 "$stage/install.py" "$@" ;;
  *) python3 "$stage/install.py" "$@" </dev/tty ;;
esac
