"""Adapt the four-step editor inside the verified SCENA.LIFE platform document."""
from pathlib import Path

HERE = Path(__file__).parent


def render_editor(markup, replace_once):
    """Fail closed on a changed export. The device viewer and /newcard bypass this."""
    css = (HERE / 'anketa.css').read_text(encoding='utf-8')
    js = (HERE / 'anketa.js').read_text(encoding='utf-8')
    markup = replace_once(markup, '<style id="scena-polish">',
                          f'<style id="scena-editor">{css}</style><style id="scena-polish">')
    markup = replace_once(markup, 'function Qg({children:e})', js + '\nfunction Qg({children:e})')
    start = markup.index('className:"journey-text-button",href:"https://makeup.scena.life/"')
    end = markup.index('," ",(0,w.jsx)(Na', start)
    markup = replace_once(markup, markup[start:end],
                          'className:"journey-text-button",href:studioCardUrl(l),target:"_blank",'
                          'rel:"noopener noreferrer",children:[studioCardLabel(l)')
    # Qg holds the React locale. Keep the mounted form, including unsaved fields.
    pairs = (
        # The preview is a sibling of the editor. Keep the export's original heading.
        ('className:"personal-card-copy",children:[(0,N.jsx)("h3",{children:e.name.trim()',
         'className:"personal-card-copy",children:[(0,N.jsx)(r?"h2":"h3",{children:e.name.trim()'),
        ('const clone = element.cloneNode(true);',
         'const clone = element.cloneNode(true);restoreExportHeading(clone);'),
        ('let[a,t]=(0,fl.useState)(eC);', 'let[a,t]=(0,fl.useState)(eC);useEditorLocale(a,t);'),
        ('setLocale:l=>window.location.assign(l==="ru"?"/ru/":"/")',
         'setLocale:l=>changeSceneLocale(l,a,t)'),
        ('className:"form-cover-back",type:"button",onClick:e,',
         'className:"form-cover-back",type:"button","aria-label":l==="ru"?"К началу":"La început",onClick:e,'),
        (r'/^[+\d ()-]{7,30}$/.test(e)&&e.replace(/\D/g,"").length>=7', 'validIntakePhone(e)'),
        ('contact:o,consent:s', 'contact:o.trim(),consent:s'),
        ('D({id:d.current,delivered:Se.delivered===!0})',
         'D({id:d.current,delivered:Se.delivered===true&&Number.isSafeInteger(Se.messageId)&&Se.messageId>0})'),
        ('if(!Se.stored){if(!Se.uploadToken)', 'if(Se.stored===false){if(!Se.uploadToken)'),
        ('if(!Se.stored)throw new Error(', 'if(Se.stored!==true)throw new Error('),
        ('id:"request-error",role:"alert",children:u(f)', 'id:"request-error",role:"alert",children:intakeMessage(f,l,u)'),
        ('return b?(0,Ae.jsxs)("div",{className:"request-receipt"',
         'if(!b&&i!==true)return ga.createElement(IntakeNotice,{locale:l,preview:a,busy:i===null,retry:checkAgain});'
         'return b?(0,Ae.jsxs)("div",{className:"request-receipt"'),
        ('id:"request-contact",value:o,', 'id:"request-contact",value:o,readOnly:g,'),
        ('id:"request-consent",type:"checkbox",checked:s,onChange:v=>n(v.target.checked)',
         'id:"request-consent",type:"checkbox",checked:s,disabled:g,onChange:v=>{n(v.target.checked);if(errorField.current!=="contact")S("")}'),
    )
    for old, new in pairs:
        markup = replace_once(markup, old, new)

    # jf is the optional request component. Limit all slices to that one component.
    start = markup.index('function jf({draft:e,previewOnly:a,goal:t})')
    end = markup.index('disabled:i!==!0||g,children:', start)
    component = markup[start:end]
    for first, stop, replacement in (
        ('(0,ga.useEffect)(()=>{if(a)', 'async function k(v)',
         'const checkAgain=useIntakeCheck(a,c);const errorField=useRequestFocus(i,x,f,b);'),
        ('features:[', ',style:e.theme', 'features:t==="booking"?["Визитка и QR","Запись на услуги"]:["Визитка и QR"]'),
        ('notes:`', '${p}.', 'notes:`Запрос клиента — '),
        ('let B=async(De,je)=>', ',$,we=[]', 'let B=(url,options)=>intakeFetch(url,options,d.current)'),
        ('catch(B){S(B instanceof Error', '}finally{m(!1)}',
         'catch(B){S(B instanceof IntakeFailure?B.code:"service_error");'
         'errorField.current=B.code==="invalid_contact"?"contact":"";if(errorField.current)focusInView(x.current)'),
        ('i===!1&&(0,Ae.jsx)("p",{className:"journey-hint"', '(0,Ae.jsxs)("button",{className:"journey-primary"', ''),
    ):
        left = component.index(first)
        right = component.index(stop, left)
        component = replace_once(component, component[left:right], replacement)
    return _editor_controls(markup[:start] + component + markup[end:], replace_once)


def _editor_controls(markup, once):
    """Bridge to the reviewed React export. Separate HTML and PDF downloads."""
    # Replace at unique semantic anchors in the hash-checked export only.
    def span(text, first, stop, replacement):
        start = text.index(first)
        end = text.index(stop, start)
        return once(text, text[start:end], replacement)

    # Only the public editor uses this writer. Keep the existing device viewer
    # able to import both legacy cards with cached PDFs and lightweight cards.
    markup = span(markup, '  let pdfAnchor = "";', '  const { photo, ...portableDraft }', '')
    markup = once(markup, ' + pdfAnchor + ', ' + ')
    markup = once(markup, 'draft: portableDraft, pdfLocale: locale', 'draft: portableDraft')
    markup = span(markup, '  const status = root.querySelector("[role=status]");',
                  '  // A contact action sits', '')
    markup = once(markup, 'new Blob([await Wx(je.current,r,l)],{type:"text/html;charset=utf-8"})',
                  'await sceneLightHtml(je.current,r,l)')
    markup = once(markup, 'b(Q instanceof Error&&Nl(Q.message)?',
                  'b(Q instanceof SceneExportLimit?sceneLimitMessage(l):Q instanceof Error&&Nl(Q.message)?')

    markup = span(markup, 'className:"journey-progress","aria-label":',
                  'D&&(0,w.jsxs)("div",{className:"journey-restored"',
                  'className:"journey-progress","aria-label":l==="ru"?"Шаги анкеты":"Pașii formularului",'
                  'children:editorSteps(l,n,X,Ga,x||k)}),')
    markup = span(markup, 'children:(0,w.jsx)(_r,{draft:r,compact:n!==3',
                  '}),(0,w.jsxs)("section",{className:"journey-editor"',
                  'children:Ce.createElement(EditorPreview,{draft:r,step:n,locale:l,cardRef:je})')
    markup = span(markup, 'children:[n===0?u(', ',(0,w.jsx)(pa,{size:18})]',
                  'children:[editorCopy(l,n,r.photo).action')
    markup = span(markup, 'className:"journey-qr-intro"},',
                  've.createElement("button",{className:"journey-primary",type:"button",onClick:()=>void Fe("html")',
                  'className:"journey-qr-intro"},editorCopy(l,3).download),')
    # Keep edits local to the constructor, including when translations are escaped.
    markup = span(markup, 'className:"journey-details identity-details"',
                  ',(0,O.jsx)("span",{children:s(',
                  'className:"journey-details identity-details",open:c,onToggle:f=>g(f.currentTarget.open),'
                  'children:[(0,O.jsxs)("summary",{children:[fieldLang==="ru"?"О себе":"Despre tine"')
    markup = span(markup, 'className:"journey-hint",children:s("', ')}),e.photo&&',
                  'className:"journey-hint",children:(fieldLang==="ru"?"Оставьте немного места вокруг лица. Так будет проще выбрать кадр.":'
                  '"Lasă puțin spațiu în jurul feței ca să poți ajusta încadrarea."')
    start = markup.index('ru ? ', markup.index('className: "scena-contacts-heading"'))
    start = markup.index('ru ? ', markup.index('className: "journey-hint"', start))
    end = markup.index('), /* @__PURE__ */ ve.createElement("div", { className: "scena-contact-list"', start)
    markup = once(markup, markup[start:end],
                  'ru ? "Добавьте телефон или ссылку. Для QR-кода можно выбрать один контакт." : '
                  '"Adaugă un număr de telefon sau un link. Poți alege un singur contact pentru codul QR."')
    markup = span(markup, 'ru ? "QR показывает выбранный контакт.', '), /* @__PURE__ */ ve.createElement("span",',
                  'ru ? "В PDF попадут все добавленные контакты." : "PDF-ul va include toate contactele adăugate."')
    markup = span(markup, 'className:"journey-online",children:[', '(0,w.jsxs)("button",{className:"journey-secondary"',
                  'className:"journey-online",children:[(0,w.jsx)("h3",{children:l==="ru"?"Нужна ссылка на визитку?":"Vrei un link pentru cartea ta de vizită?"}),'
                  '(0,w.jsx)("p",{children:l==="ru"?"Отправьте заявку. Команда SCENA.LIFE свяжется с вами, чтобы обсудить публикацию.":'
                  '"Trimite o cerere. Echipa SCENA.LIFE te va contacta pentru a discuta despre publicare."}),')
    markup = span(markup, 'className:"journey-publication-note",children:u(', '})]}),(0,w.jsx)("div",{className:"journey-feedback"',
                  'className:"journey-publication-note",children:l==="ru"?"Скачивание и отправка заявки не публикуют визитку.":'
                  '"Cartea de vizită rămâne privată după descărcare sau după trimiterea cererii."')
    # Keep the same spoken and visible pause label when its text is hidden on mobile.
    markup = span(markup, 'className:"stage-motion scene-motion","aria-label":',
                  ',"aria-pressed":S||D',
                  'className:"stage-motion scene-motion","aria-label":'
                  't(D?"Без анимации":S?"Продолжить движение":"Пауза анимации")')
    # Retain the visible language code in both the cover and the editor.
    for lang in ('ro', 'ru'):
        marker = 'lang:"'+lang+'","aria-label":'
        # The first declaration is on the two-language switcher.
        start = markup.index(marker, markup.index("function Rr(")) + len(marker)
        end = markup.index(',"aria-pressed":e===', start)
        label = markup[start:end]
        markup = once(markup, marker+label+',"aria-pressed":e===',
                      marker+'"'+lang.upper()+' — "+'+label+',"aria-pressed":e===')
    for goal in ('card', 'site', 'booking'):
        markup = once(markup, f'onClick:()=>$(U=>U==="{goal}"?null:"{goal}")',
                      f'onClick:event=>toggleRequest(event.currentTarget,B,"{goal}",$)')
    markup = span(markup, 'className:"card-request",onSubmit:k,',
                  '(0,Ae.jsxs)("div",{className:"journey-field",children:[(0,Ae.jsx)("label",{htmlFor:"request-contact"',
                  'className:"card-request",onSubmit:k,noValidate:true,"aria-labelledby":"request-heading",children:['
                  '(0,Ae.jsx)("h4",{id:"request-heading",tabIndex:-1,children:l==="ru"?'
                  '(t==="card"?"Обсудим публикацию визитки":t==="site"?"Обсудим ваш сайт":"Обсудим онлайн-запись"):'
                  '(t==="card"?"Discutăm despre publicarea cărții de vizită":t==="site"?"Discutăm despre site-ul tău":"Discutăm despre programările online")}),'
                  '(0,Ae.jsx)("p",{children:l==="ru"?'
                  '"Команда SCENA.LIFE получит вашу заявку, данные визитки и фото, если вы его добавили. Условия согласуем отдельно.":'
                  '"Echipa SCENA.LIFE va primi cererea, datele de pe cartea de vizită și fotografia, dacă ai adăugat una. Stabilim condițiile împreună."}),')
    start = markup.index('(0,Ae.jsx)("p",{className:"journey-hint"', markup.index('id:"request-contact"'))
    end = markup.index('})]}),(0,Ae.jsxs)("label",{className:"journey-check"', start)
    markup = once(markup, markup[start:end],
                  '(0,Ae.jsx)("p",{className:"journey-hint",children:l==="ru"?'
                  '"Этот контакт не появится на визитке.":"Acest contact nu va apărea pe cartea de vizită."')
    for old, new in (
        ('"Скачать визитку":"Descarcă-mi cartea de vizită"', '"Скачать визитку в HTML":"Descarcă în format HTML"'),
        ('"Скачать только PDF":"Descarcă doar PDF-ul"', '"Скачать PDF":"Descarcă PDF-ul"'),
        ('l==="ru"?"Хочу ссылку на всю карту":"Vreau un link către întreaga image card"', 'cardRequestLabel(l,B==="card")'),
        ('children:u(Db[n])', 'children:editorCopy(l,n).title'),
        ('children:u(Rb[n])', 'children:editorCopy(l,n).hint'),
        ('let{t:s}=Ua(),[n,i]=(0,so.useState)', 'let{t:s,locale:fieldLang}=Ua(),[n,i]=(0,so.useState)'),
        ('htmlFor:f,children:[s(S),!p', 'htmlFor:f,children:[f==="name"?editorNameLabel(fieldLang):s(S),!p'),
        ('we.field?Q?.scrollIntoView({block:"center"}):document.querySelector(".journey-header")?.scrollIntoView({block:"start"})',
         'keepStepVisible(Q,we.field,n)'),
        ('document.getElementById(pendingFocus.current)?.focus({ preventScroll: true });',
         'focusInView(document.getElementById(pendingFocus.current));'),
        ('addRef.current?.focus({ preventScroll: true });', 'focusInView(addRef.current);'),
        ('children:[e.name.trim().slice(0,1)||"S",e.theme===f.id',
         'children:[themeSample(e,f),e.theme===f.id'),
        ('if(!L.success){let B=L.error.issues[0];', 'if(!L.success){let B=L.error.issues[0];errorField.current=B.path[0];'),
        ('onChange:v=>{r(v.target.value),S("")}', 'onChange:v=>{r(v.target.value);if(errorField.current!=="consent")S("")}'),
        ('maxLength:160,required:!0,"aria-describedby":f?"request-error":void 0',
         'maxLength:160,required:true,...requestErrorProps(f,errorField,"contact")'),
        ('S("")},required:!0,"aria-describedby":f?"request-error":void 0',
         'S("")},required:true,...requestErrorProps(f,errorField,"consent")'),
    ):
        markup = once(markup, old, new)
    # Instrument validated transitions only. No inline analytics in the offline card.
    for before, after in (
        ('Kx(ee,Q),scenaRememberDevice(r)', 'Kx(ee,Q),U==="html"&&window.scenaFunnel?.exported(),scenaRememberDevice(r)'),
        ('i(U),f({}),b(""),Se({}),z(!1)', 'U===3&&n!==3&&window.scenaFunnel?.created(),i(U),f({}),b(""),Se({}),z(!1)'),
        ('function Xe(){fe.current++', 'function Xe(){window.scenaFunnel?.reset();fe.current++'),
    ):
        markup = once(markup, before, after)
    return markup
