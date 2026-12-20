"""Use the card editor's validated links in both the retry key and the request."""


def render_contacts(markup, replace_once):
    """Run after render_state on the reviewed public bundle, never in the offline export."""
    start = markup.index('function scenaRequestSummary(draft) {')
    stop = markup.index('function ScenaContactsEditor(', start)
    # Only submit answers collected by the short form. Do not persist the long
    # form's defaults or expose UI-only identifiers and duplicate raw input.
    markup = replace_once(markup, markup[start:stop], """
function sceneCardAnswers(draft, {name, specialty, city, features, languages, style, about, notes, contact, consent}) {
  const cardContacts = scenaValidContacts(draft).map(({type, label, href}) => ({
    type, label: label.trim(), href
  }));
  return {name, specialty, city, features, languages, style, about, notes, contact, consent, cardContacts};
}
""")
    markup = replace_once(markup, 'inspiration:scenaRequestSummary(e)', 'inspiration:""')
    return replace_once(
        markup, 'sceneRequestIdentity(t,L.data,we,l,submitVersion)',
        'sceneRequestIdentity(t,sceneCardAnswers(e,L.data),we,l,submitVersion)',
    )
