import unittest
from pathlib import Path
from abenext_merchant import __version__, hooks


class FoundationTest(unittest.TestCase):
    def test_identity(self):
        self.assertEqual(__version__, '0.1.0')
        self.assertEqual(hooks.app_name, 'abenext_merchant')
        self.assertEqual(hooks.app_title, 'Abenext Merchant')
        self.assertEqual(hooks.app_publisher, 'Abenext')

    def test_non_disruptive_hooks(self):
        self.assertEqual(hooks.fixtures, [])
        for name in ('doc_events', 'scheduler_events', 'after_install', 'after_migrate'):
            self.assertFalse(getattr(hooks, name, None))

    def test_private_exports_ignored(self):
        ignore = (Path(__file__).resolve().parents[1] / '.gitignore').read_text().splitlines()
        for pattern in ('_review/', 'backups/', '.env', 'site_config.json'):
            self.assertIn(pattern, ignore)


if __name__ == '__main__':
    unittest.main()
