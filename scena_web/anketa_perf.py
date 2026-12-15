"""Share embedded assets and avoid showing the landing page on editor deep links."""
import re


_ARRIVAL = """
<script>
if (location.hash === "#anketa") {
  const page = document.documentElement;
  const observer = new MutationObserver(() => {
    if (document.getElementById("anketa")) finish();
  });
  const finish = () => {
    clearTimeout(timeout);
    observer.disconnect();
    page.classList.remove("scena-entering");
  };
  const timeout = setTimeout(finish, 4000);
  observer.observe(page, {childList:true, subtree:true});
  page.classList.add("scena-entering");
}
</script>
<style>
#scena-arrival, .scena-entering .scena-static {display:none}
.scena-entering #scena-arrival {
  display:block;position:fixed;inset:0;z-index:100;background:#25161f;color:#fff9fa;
  padding:calc(18px + env(safe-area-inset-top)) max(16px,env(safe-area-inset-left),calc(50% - 540px));
  font:400 16px/1.5 Manrope,Arial,sans-serif;
}
#scena-arrival strong {display:block;margin-bottom:18px;font:500 21px/1.25 Manrope,Arial,sans-serif;letter-spacing:-.04em}
</style>
"""


def compact_editor(markup, replace_once):
    """Run only after render_home and render_editor on the hash-checked document."""
    # The HTML download needs the full WOFF2, including offline. Resolve it
    # from the existing CSS only on export, without fetching a URL at startup.
    font = re.search(r"font-family: Manrope;\s*src: url\('(data:font/woff2;base64,[A-Za-z0-9+/=]+)'", markup)
    if font and f'var Xf="{font[1]}",Zf=' in markup:
        markup = replace_once(markup, '<style>/*! tailwindcss', '<style id="scena-base">/*! tailwindcss')
        markup = replace_once(markup, f'var Xf="{font[1]}",Zf=', 'var Zf=')
        start = markup.index('async function Tb(){if(Xf.startsWith("data:"))')
        end = markup.index('async function scenaOriginalCardHtml', start)
        markup = replace_once(markup, markup[start:end], (
            'async function Tb(){return document.getElementById("scena-base").textContent'
            r'.match(/data:font\/woff2;base64,[A-Za-z0-9+/=]+/)[0]}'
        ))
    # The fragment is only visible to JS. Leave the static home intact for
    # no-script readers and remove the overlay once the editor mounts.
    if '<body><div id="root">' in markup:
        label = 'Загружаем визитку…' if '<html lang="ru">' in markup else 'Se încarcă cartea de vizită…'
        markup = replace_once(markup, '</head><body><div id="root">', (
            _ARRIVAL + '</head><body><div id="scena-arrival" role="status">'
            f'<strong>SCENA.LIFE</strong>{label}</div><div id="root">'
        ))
    return markup
