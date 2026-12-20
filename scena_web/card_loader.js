(()=>{let busy;document.addEventListener('click',async e=>{
let b=e.target.closest('[data-scena-send],[data-scena-pdf]');if(!b||busy)return;
let n=b.parentNode.querySelector('[data-scena-note]'),i=({ru:0,ro:1,en:2})[document.querySelector('.locale:checked')?.id||document.documentElement.lang]??1;
busy=true;b.setAttribute('aria-busy','true');
try{
if(!window.scenaPDF){
n.textContent=['Готовим PDF…','Pregătim PDF-ul…','Preparing PDF…'][i];
await new Promise((ok,no)=>{let s=document.createElement('script'),t=setTimeout(()=>{s.remove();no()},18000);
s.src='https://scena.life/card-pdf/v1.js';s.integrity='sha384-__HASH__';s.crossOrigin='anonymous';s.referrerPolicy='no-referrer';s.onload=()=>{clearTimeout(t);ok()};s.onerror=()=>{clearTimeout(t);s.remove();no()};document.head.append(s)})}
await window.scenaPDF(b)
}catch{n.textContent=['PDF недоступен. Проверьте интернет и повторите.','Verifică internetul și reîncearcă.','Check your connection and retry.'][i]}
finally{busy=false;b.removeAttribute('aria-busy')}
})})();
