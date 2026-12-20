// A single File per card and language. Never upload the portrait or encode contact data in a URL.
(() => {
  const files = new WeakMap();
  const strings = {
    ru: ["Готовим PDF…","PDF готов. Нажмите «Поделиться» ещё раз.","PDF скачан. Откройте его и выберите «Поделиться».","Не удалось создать PDF. Повторите попытку.","Нажмите PDF и поделитесь из меню файла.","PDF готов."],
    ro: ["Pregătim PDF-ul…","PDF-ul este gata. Apasă din nou «Distribuie».","Deschide fișierul descărcat și alege „Partajează”.","Nu am putut crea PDF-ul. Încearcă din nou.","Apasă PDF și distribuie din meniul fișierului.","PDF-ul este gata."],
    en: ["Preparing PDF…","Your PDF is ready. Tap Share again.","Open the downloaded PDF and choose Share.","PDF creation failed. Try again.","Tap PDF and share from the file menu.","Your PDF is ready."]
  };
  function model(root) {
    const text = sel => root.querySelector(sel)?.textContent.trim() || "";
    const art = root.querySelector(".personal-card");
    const contacts = Array.from(root.querySelectorAll("[data-qr-contact]"), view => ({
      label:view.getAttribute("aria-label"),
      value:view.querySelector(".scena-qr-destination")?.textContent.trim() || "",
      href:view.querySelector(".scena-qr-open").getAttribute("href")
    }));
    return { name:text(".personal-card-copy h3"),profession:text(".personal-card-profession"),
      city:text(".personal-card-city"),tagline:text(".personal-card-tagline"),
      photo:art.querySelector(".personal-card-art img")?.src || "", theme:art.dataset.theme,
      photoY:parseFloat(art.style.getPropertyValue("--photo-y")),
      photoScale:parseFloat(art.style.getPropertyValue("--photo-scale")),
      lang:document.documentElement.lang,contacts,brandURL:art.querySelector(".personal-card-brand")?.href || "https://scena.life/" };
  }
  function download(file) {
    const link=document.createElement("a");
    link.href=URL.createObjectURL(file);link.download=file.name;
    document.body.append(link);link.click();link.remove();
    setTimeout(()=>URL.revokeObjectURL(link.href),90000);
  }
  async function makeFile(box,button) {
    if (box.hasAttribute("data-mmc-edition")) {
      const response=await fetch("https://scena.life/card-pdf/mmc-v1.pdf",{credentials:"omit",referrerPolicy:"no-referrer",integrity:"sha384-__MMC_HASH__"});
      if (!response.ok) throw Error("MMC");
      return new File([await response.blob()],"MMC-Programare.pdf",{type:"application/pdf"});
    }
    const m=box.hasAttribute("data-scena-create") ? createModel(button) : model(box.closest("main") || document);
    for (const c of m.contacts) if (/^mailto:/i.test(c.href)) {
      try {c.value=decodeURIComponent(c.href.slice(7))} catch {}
    }
    const stem=m.name.normalize("NFC").replace(/[^\p{L}\p{N}\p{M}]+/gu,"-").replace(/^-|-$/g,"");
    return new File([await globalThis.scenaRenderPDF(m)],(stem||"Card")+"-SCENA.pdf",{type:"application/pdf"});
  }
  globalThis.scenaPDF=async button=>{
    const box=button.parentNode, note=box.querySelector("[data-scena-note]");
    const lang=document.querySelector(".locale:checked")?.id||document.documentElement.lang;
    const msg=strings[lang]||strings.ro;
    const key=lang+":"+Boolean(document.querySelector("#light:checked"))+":"+document.documentElement.dataset.theme;
    const send=button.hasAttribute("data-scena-send");
    try {
      let entry=files.get(box);
      if (!entry || entry.key!==key) {
        note.textContent=msg[0];
        entry={key,file:await makeFile(box,button)};
        files.set(box,entry);
      }
      const file=entry.file, data={files:[file]};
      if (!send) {download(file);note.textContent=msg[5];return}
      let supported=false;
      try { supported=!!navigator.share && navigator.canShare?.(data)===true } catch {}
      if (!supported) {
        download(file);note.textContent=msg[2];return;
      }
      if (navigator.userActivation?.isActive===false) {note.textContent=msg[1];return}
      try {await navigator.share(data);note.textContent=""}
      catch(e) {
        note.textContent=e.name==="AbortError" ? "" : e.name==="NotAllowedError" && !box.dataset.shareRetry ? (box.dataset.shareRetry="1",msg[1]) : msg[4];
      }
    } catch(e) { note.textContent=msg[3] }
  };
})();
