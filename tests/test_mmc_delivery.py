"""Fail the release if the public file or a prepared email regresses."""
import json
from pathlib import Path
import tempfile
import unittest
from tools.mmc_card import ATTACHMENT, DESTINATION, MAX_BYTES, check, validate


HTML = (Path(__file__).resolve().parents[1] / DESTINATION).read_bytes()


class MmcDeliveryTest(unittest.TestCase):
    def test_production_artifact(self):
        self.assertLessEqual(validate(HTML)['bytes'], MAX_BYTES)
        self.assertIn(b'aria-pressed=', HTML)
        self.assertIn(b'data-html-save download="' + ATTACHMENT.encode() + b'"', HTML)
        self.assertIn(b'personal-card-flipper', HTML)
        self.assertIn(b'portrait-breathe', HTML)

    def test_pdf_even_if_small(self):
        for extra in [b'data:application/pdf;base64,JVBERi0=', b'<a data-share-pdf>', b'JVBERi0xLjQ=']:
            with self.subTest(extra=extra), self.assertRaisesRegex(ValueError, 'PDF'):
                validate(HTML.replace(b'</body>', extra + b'</body>'))

    def test_final_byte_count(self):
        exact = HTML.replace(b'</body>', b' ' * (MAX_BYTES - len(HTML)) + b'</body>')
        self.assertEqual(validate(exact)['bytes'], MAX_BYTES)
        with self.assertRaisesRegex(ValueError, '300000'):
            validate(exact.replace(b'</body>', b' </body>'))

    def test_broken_language_or_missing_cover(self):
        for marker in (b'data-content="ro"', b'data-lang="ru"', b'data-mmc-cover', b'data-qr-save='):
            with self.subTest(marker=marker), self.assertRaises(ValueError):
                validate(HTML.replace(marker, b'broken', 1))

    def test_substituted_attachment_and_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            page = root / DESTINATION
            page.parent.mkdir(parents=True)
            page.write_bytes(HTML)
            (root / ATTACHMENT).write_bytes(HTML)
            meta = {'attachment': ATTACHMENT, 'page': str(DESTINATION), **validate(HTML)}
            (root / 'delivery.json').write_text(json.dumps(meta))
            self.assertEqual(check(root), validate(HTML))
            other = HTML.replace(b'</body>', b' </body>')
            (root / ATTACHMENT).write_bytes(other)
            with self.assertRaisesRegex(ValueError, 'differ'):
                check(root)
            page.write_bytes(other)
            with self.assertRaisesRegex(ValueError, 'changed'):
                check(root)
