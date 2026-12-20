"""Regression checks for HTML export, import, and device PDF language selection."""
import shutil
import subprocess
import unittest

from scena_web.platform import document


class DeviceLocaleTests(unittest.TestCase):
    def test_export_is_compact_and_import_remains_backward_compatible(self):
        for locale in ("ro", "ru"):
            with self.subTest(locale=locale):
                editor = document(locale, home=True).decode()
                viewer = document(locale).decode()
                writer = editor[editor.index("async function scenaAttachShare("):editor.index("const SCENA_DEVICE_KEY =")]
                self.assertNotIn("scenaCardPdf(", writer)
                self.assertNotIn("data-share-pdf", writer)
                self.assertIn("draft: portableDraft", writer)
                self.assertIn('U==="pdf"?await scenaCardPdf(r,l):await sceneLightHtml(je.current,r,l)', editor)
                self.assertIn("const SCENE_HTML_LIMIT = 300000;", editor)
                self.assertNotIn("sceneLightHtml(", viewer)
                self.assertIn("scenaRememberDevice(draft, dataUrl, locale)", viewer)
                self.assertIn("pdfLocale: backup.pdfLocale", viewer)
                self.assertIn("scenaRememberDevice(card.draft, card.pdf, card.pdfLocale)", viewer)

    @unittest.skipUnless(shutil.which("node"), "Run device cache tests with Node installed")
    def test_render_or_reuse_pdf_in_the_selected_language(self):
        # Use the generated viewer's storage and selection code. Only the browser
        # storage, file construction and PDF encoder are replaced by test doubles.
        viewer = document("ro").decode()
        storage = viewer[viewer.index("const SCENA_DEVICE_KEY ="):viewer.index("function scenaPdfFile(")]
        select = viewer[viewer.index("const ready = async () => {"):viewer.index("ready().catch(")]
        script = storage + """
const assert = require("node:assert/strict");
const Tn = JSON.parse;
const draft = {name: "Ana"};
const pdf = "data:application/pdf;base64,JVBERi0=";
let raw;
const localStorage = {getItem: () => raw, setItem: (_, value) => { raw = value; }};
const scenaPdfFile = () => "cached";
const scenaCardPdfName = () => "fixture.pdf";
const scenaCardPdf = async (_, lang) => lang;
class File { constructor([lang]) { this.lang = lang; } }
async function choose(locale) {
  const saved = scenaLoadDevice(), active = true;
  let result;
  const setPdf = file => { result = file.lang || file; };
""" + select + """
  await ready();
  return result;
}
(async () => {
  for (const locale of ["ru", "ro"]) {
    const previous = locale === "ro" ? "ru" : "ro";
    assert.equal(scenaRememberDevice(draft, pdf, previous), true);
    assert.equal(scenaRememberDevice(draft), true);
    assert.equal(await choose(previous), "cached");
    assert.equal(await choose(locale), locale);
    raw = JSON.stringify({version: 1, draft, pdf});
    assert.equal(await choose(locale), locale);
    raw = JSON.stringify({version: 1, draft, pdfLocale: locale, pdf: "broken"});
    assert.equal(await choose(locale), locale);
  }
})().catch(e => { console.error(e); process.exitCode = 1; });
"""
        result = subprocess.run(
            ["node", "-"], input=script, capture_output=True, text=True, timeout=15
        )
        self.assertEqual(result.returncode, 0, result.stderr)
