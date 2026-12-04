"""Проверки секретов и запрета неявного включения записей установщиком."""
import importlib.util
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('routing_install', ROOT/'install.py')
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)


class InstallerTests(unittest.TestCase):
    def test_literal_config_roundtrip(self):
        values = {'PASARGUARD_PASSWORD': 'secret "quoted" $dollar \\slash # space',
                  'RU_CLIENTS': 'happ incy'}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'settings.env'
            path.write_text(installer.config_text(values), encoding='utf-8')
            self.assertEqual(installer.read_config(path), values)

    def test_env_example_keeps_word_lists(self):
        self.assertEqual(installer.read_config(ROOT/'panel/routing-updater.env.example')['RU_CLIENTS'], 'happ incy')

    def test_core_env_parser_reads_wizard_password(self):
        core_spec = importlib.util.spec_from_file_location('routing_core', ROOT/'panel/routing_updater.py')
        core = importlib.util.module_from_spec(core_spec)
        core_spec.loader.exec_module(core)
        values = {'PASARGUARD_PASSWORD': 'secret "quoted" $dollar \\slash # space'}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'settings.env'
            path.write_text(installer.config_text(values), encoding='utf-8')
            with patch.dict(os.environ, {}, clear=True):
                core.load_env_file(path)
                self.assertEqual(os.environ['PASARGUARD_PASSWORD'], values['PASARGUARD_PASSWORD'])

    def test_config_cannot_inject_process_environment(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'settings.env'
            path.write_text('PYTHONPATH=/unexpected\n', encoding='utf-8')
            with self.assertRaises(ValueError):
                installer.read_config(path)

    def test_config_cannot_inject_new_line(self):
        with self.assertRaises(ValueError):
            installer.config_text({'PASARGUARD_PASSWORD': 'secret\nRU_EXTRA=1'})

    def test_docker_rejects_loopback_before_changes(self):
        with patch.object(installer.subprocess, 'run') as run:
            with self.assertRaises(ValueError):
                installer.docker_install({'PASARGUARD_URL': 'http://127.0.0.1:8000'}, None)
            run.assert_not_called()

    def test_update_keeps_previous_image_after_compose_down(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory)/'target'
            target.mkdir()
            (target/'compose.yaml').write_text('services: {}', encoding='utf-8')
            # Пустой ps после down; образ всё ещё доступен по локальному тегу.
            with patch.object(installer, 'TARGET', target), patch.object(installer, 'BACKUPS', Path(directory)/'backups'), \
                 patch.object(installer.subprocess, 'check_output', side_effect=['', 'sha256:previous']), \
                 patch.object(installer.subprocess, 'run') as run, patch.object(installer, 'write_config'), \
                 patch.object(installer.os, 'chown', create=True):
                installer.docker_install({'PASARGUARD_URL': 'https://panel.example.com'}, None)
            image_backup = list((Path(directory)/'backups').glob('*/image-before.txt'))
            self.assertEqual(len(image_backup), 1)
            self.assertTrue(any(call.args[0][:3] == ['docker', 'tag', 'sha256:previous'] for call in run.call_args_list))

    @unittest.skipUnless(os.name == 'posix', 'Linux root API')
    def test_noninteractive_does_not_enable_writes_implicitly(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory)
            config = target/'input.env'
            config.write_text('PASARGUARD_URL=https://panel.example.com\n', encoding='utf-8')
            with patch.object(installer, 'TARGET', target/'target'), patch.object(installer.os, 'geteuid', return_value=0), \
                 patch.object(installer, 'docker_install') as install, patch.object(installer.subprocess, 'run') as run:
                installer.main(['--runtime', 'docker', '--non-interactive', '--config', str(config)])
                install.assert_called_once()
                run.assert_not_called()


if __name__ == '__main__':
    unittest.main()
