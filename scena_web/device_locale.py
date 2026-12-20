"""Keep the PDF in a saved card scoped to the language it was rendered in."""


def render_device_locale(markup, replace_once):
    """Apply to both the editor and viewer in the hash-checked platform export.

    Unlabelled v1 cards are still readable. The viewer can build a localized
    PDF from their validated draft without a network call. One PDF per card
    keeps the current storage limit and the existing quota fallback intact.
    """
    for old, new in (
        ('scenaRememberDevice(draft, dataUrl);',
         'scenaRememberDevice(draft, dataUrl, locale);'),
        ('{ version: 1, draft: portableDraft }',
         '{ version: 1, draft: portableDraft, pdfLocale: locale }'),
        ('const pdf = JSON.parse(raw).pdf;\n'
         '    return { draft: restored.draft, pdf: scenaPdfData(pdf) ? pdf : "" };',
         'const { pdf, pdfLocale } = JSON.parse(raw);\n'
         '    if ((pdfLocale === "ro" || pdfLocale === "ru") && scenaPdfData(pdf)) {\n'
         '      return { draft: restored.draft, pdf, pdfLocale };\n'
         '    }\n'
         '    return { draft: restored.draft };'),
        ('function scenaRememberDevice(draft, pdf = "")',
         'function scenaRememberDevice(draft, pdf = "", pdfLocale = "")'),
        ('JSON.stringify({ ...JSON.parse(key), pdf })',
         'JSON.stringify({ ...JSON.parse(key), pdf, pdfLocale })'),
        ('draft: { ...backup.draft, photo }, pdf }',
         'draft: { ...backup.draft, photo }, pdf, pdfLocale: backup.pdfLocale }'),
        ('scenaRememberDevice(card.draft, card.pdf);',
         'scenaRememberDevice(card.draft, card.pdf, card.pdfLocale);'),
        ('const file = saved.pdf ? scenaPdfFile(saved.pdf, saved.draft) :',
         'const file = saved.pdf && saved.pdfLocale === locale\n'
         '          ? scenaPdfFile(saved.pdf, saved.draft) :'),
    ):
        markup = replace_once(markup, old, new)
    return markup
