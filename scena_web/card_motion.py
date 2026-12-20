"""Keep manual card turns separate from automatic portrait motion.

The platform calls this adapter only on the SHA-checked editor export.
Its shared stylesheet is also embedded in the HTML saved by the user.
"""
_STYLE = """
.personal-card[data-turn]{perspective:1500px}
.personal-card[data-turn=full] .personal-card-front{transform:translateZ(1px)}
.personal-card[data-turn=full] .personal-card-flipper{
  transform-style:preserve-3d;
  transition:transform .76s cubic-bezier(.22,.75,.18,1)!important
}
.personal-card[data-turn=reduced] .personal-card-flipper{
  transition:none!important;transform:none;transform-style:flat
}
/* A flat turn swaps visibility. Give both faces their own stacking context
   at the same depth so that the visible controls receive pointer events. */
.personal-card[data-turn=reduced] :is(.personal-card-front,.personal-card-back){
  transform:translateZ(0);-webkit-backface-visibility:visible;backface-visibility:visible
}
.personal-card[data-turn=reduced] :is(.personal-card-front,.personal-card-back)[aria-hidden=true]{
  visibility:hidden;pointer-events:none
}
.personal-card[data-turn] .personal-card-front .personal-card-top{gap:6px}
.personal-card .personal-card-top .turn-switch{
  flex:none;margin-left:auto;display:inline-flex;gap:4px;align-items:center;
  justify-content:center;min-width:46px;padding:0 5px;font:600 12px/1 Arial,sans-serif;
  background:#16131beb;color:white;border-radius:24px
}
.personal-card .turn-switch:before{content:"";width:6px;height:6px;border-radius:50%;
  box-sizing:border-box;border:1px solid currentColor}
.personal-card .turn-switch[aria-pressed=true]:before{background:#ffe3c4;box-shadow:0 0 5px #ffdb95}
@media(prefers-reduced-motion:reduce){
  .personal-card .personal-card-art img{animation:none!important}
  .personal-card-motion{display:none!important}
}
"""
# A manual, user-initiated turn uses the Makeup default. Never restart ambient
# animation, undo a pause, change the operating system or export a local choice.
_RUNTIME = """
function sceneReadTurn(){
  try {return localStorage.getItem("scena.turn.v1") !== "reduced"}catch{return true}
}
function sceneSaveTurn(on){
  try {localStorage.setItem("scena.turn.v1", on?"full":"reduced")}catch{}
}
"""
_HOOK = """
const [turnOn,setTurn]=Qa.useState(sceneReadTurn);
Qa.useEffect(()=>{
  const read=event=>setTurn(event.detail);
  window.addEventListener("scena:manual-turn",read);
  return ()=>window.removeEventListener("scena:manual-turn",read);
},[]);
const turnButton=A && !a && Qa.createElement("button",{
  type:"button",className:"turn-switch","data-card-action":"turn-mode",
  "aria-label":s==="ru"?"3D-переворот":"Rotire 3D",
  "aria-pressed":turnOn,
  onClick:()=>{
    const on=!turnOn;
    sceneSaveTurn(on);
    window.dispatchEvent(new CustomEvent("scena:manual-turn",{detail:on}));
  }
},"3D");
"""
_OFFLINE = _RUNTIME + """
const turnButton=card.querySelector(".turn-switch");
function renderTurn(on){
  card.dataset.turn=on?"full":"reduced";
  turnButton?.setAttribute("aria-pressed",String(on));
}
renderTurn(sceneReadTurn());
turnButton?.addEventListener("click",()=>{
  const on=card.dataset.turn!=="full";
  renderTurn(on);sceneSaveTurn(on);
});
"""


def apply_card_motion(markup, once):
    """Patch shared React view and its standalone HTML writer, never PDF/data."""
    start = markup.index('@media(prefers-reduced-motion:reduce){.personal-card .personal-card-art img')
    end = markup.index('`' + ';var N=oe(Ne(),1);', start)
    markup = once(markup, markup[start:end], _STYLE)
    # A card without contact details still has a name and a reverse.
    # Do not invent a QR, a link, or any field the author did not enter.
    for old, new in (
        ('A=t&&!!(x||l);', 'A=t&&!!(x||l||e.name.trim());'),
        ('(x||l)&&(0,N.jsx)("div",{className:"personal-card-contact"',
         '(A||x||l)&&(0,N.jsx)("div",{className:"personal-card-contact"'),
        ('(l?n("Перевернуть карту"):', '((l||!x)?n("Перевернуть карту"):'),
        ('"data-card-action":"photo",onClick:()=>k(!0),"aria-label":n(',
         '"data-card-action":"photo",onClick:()=>k(!0),"aria-label":!x?n("Перевернуть карту"):n('),
        ('className:"personal-card-back-label",children:n(l?',
         'className:"personal-card-back-label",children:!l&&!x?'
         '(e.tagline.trim()||e.city.trim()||(s==="ru"?"Моя сцена":"Scena mea")):n(l?'),
        ('function _r({draft:e,', _RUNTIME + 'function _r({draft:e,'),
        ('let v=u??g;function L()', _HOOK + 'let v=u??g;function L()'),
        ('"data-flipped":i,"data-motion":', '"data-flipped":i,"data-turn":turnOn?"full":"reduced","data-motion":'),
        ('e.photo&&e.motion&&(0,N.jsx)("button",{className:"personal-card-motion"',
         'turnButton,e.photo&&e.motion&&(0,N.jsx)("button",{className:"personal-card-motion"'),
        ('u.dataset.motion=a.motion?"on":"off";',
         'u.dataset.motion=a.motion?"on":"off";u.dataset.turn="full";'
         'u.querySelector(".turn-switch")?.setAttribute("aria-pressed","true");'),
        ("let paused=false;card.addEventListener('click',e=>{",
         _OFFLINE + "let paused=false;card.addEventListener('click',e=>{"),
    ):
        markup = once(markup, old, new)
    return markup
