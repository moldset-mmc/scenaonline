"""Draft conflict checks and tab-scoped retry identity for the verified editor."""
from pathlib import Path


def render_state(markup, replace_once):
    """Apply after render_editor, before asset deduplication."""
    helpers = Path(__file__).with_suffix('.js').read_text(encoding='utf-8')
    changes = (
        # The editor's saved draft is shared between tabs. Bare theme defaults
        # are not content. A stale pagehide must never write an unedited draft.
        ('function _b(){try{return Tn(localStorage.getItem(Zl))}catch{return null}}',
         helpers + '\n'),
        ('[o]=(0,Ce.useState)(_b),[r,s]=',
         '[draftSlot]=Ce.useState(openSceneDraft),o=draftSlot.initial,[r,s]='),
        ('ke.current={draft:r,step:n,completed:c};',
         'ke.current={draft:r,step:n,completed:c};draftSlot.last??=ke.current;'
         'Ce.useEffect(()=>watchSceneDraft(draftSlot,h),[draftSlot,h]);'),
        ('function Re(){let{draft:U,step:Q,completed:ee}=ke.current;try{JSON.stringify(U)===JSON.stringify(Xl)?'
         'localStorage.removeItem(Zl):localStorage.setItem(Zl,Ox(U,Q,ee.filter(fu=>!Object.keys(jl(U,fu)).length))),'
         'h(!1)}catch{h(!0)}}', 'function Re(){saveSceneDraft(draftSlot,ke.current,h)}'),
        ('try{localStorage.removeItem(Zl)}catch{h(!0)}', 'resetSceneDraft(draftSlot,h)'),
        ('d&&(0,w.jsx)("p",{className:"journey-error",role:"alert",children:u(',
         'd&&(0,w.jsx)("p",{className:"journey-error",role:"alert",children:d==="conflict"?draftConflict(l):u('),
        # jf is the optional intake. Take a synchronous submit lock before
        # hashing photos and compute a stable retry identity after validation.
        ('if(v.preventDefault(),g||i!==!0)return;', 'if(v.preventDefault(),g||h.current||i!==!0)return;'),
        ('let z=JSON.stringify({answers:L.data,photo:e.photo});h.current!==z&&'
         '(d.current=crypto.randomUUID(),h.current=z),m(!0);try{',
         'h.current=true;m(!0);const submitVersion=sceneResetVersion;try{'),
        ('let Se=await B("/api/intake/start",',
         'const request=await sceneRequestIdentity(t,L.data,we,l,submitVersion);'
         'd.current=request.id;let Se=await B("/api/intake/start",'),
        ('id:d.current,answers:L.data,website:"",photos:we', 'id:d.current,answers:request.answers,website:"",photos:we'),
        ('}finally{m(!1)}', '}finally{h.current=false;m(!1)}'),
    )
    for before, after in changes:
        markup = replace_once(markup, before, after)
    return markup
