"use strict";
/* Termux Araç Paneli — istemci */

const $ = (s, k = document) => k.querySelector(s);
const el = (etiket, ozellik = {}, ...cocuklar) => {
  const e = document.createElement(etiket);
  for (const [k, v] of Object.entries(ozellik)) {
    if (v == null || v === false) continue;
    if (k === "class") e.className = v;
    else if (k === "text") e.textContent = v;
    else if (k === "style") e.style.cssText = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else e.setAttribute(k, v === true ? "" : v);
  }
  for (const c of cocuklar.flat()) if (c != null && c !== false) e.append(c.nodeType ? c : document.createTextNode(c));
  return e;
};
// replaceChildren, null/false öğeleri "null" metni olarak basar; onları ayıkla
const doldur = (kutu, ...cocuklar) => kutu.replaceChildren(...cocuklar.flat().filter((c) => c != null && c !== false));

const durum = {
  token: "",
  araclar: [],
  kategoriler: {},
  secili: null,       // araç detayı
  eylem: null,
  isler: new Map(),   // id -> {ozet, ekran, kaynak, i}
  aktifIs: null,
};

/* ------------------------------------------------------------ API */
async function api(yol, govde) {
  const secenek = { headers: { "X-Token": durum.token } };
  if (govde !== undefined) {
    secenek.method = "POST";
    secenek.headers["Content-Type"] = "application/json";
    secenek.body = JSON.stringify(govde);
  }
  const c = await fetch(yol, secenek);
  const veri = await c.json().catch(() => ({ hata: "Geçersiz yanıt" }));
  if (c.status === 401) { anahtarIste(); throw new Error(veri.hata); }
  if (!c.ok) throw new Error(veri.hata || c.statusText);
  return veri;
}

function bildir(mesaj, hata = false) {
  const b = $("#bildirim");
  b.textContent = mesaj;
  b.className = "bildirim" + (hata ? " hata" : "");
  clearTimeout(bildir.z);
  bildir.z = setTimeout(() => b.classList.add("gizli"), hata ? 5000 : 2500);
}

/* ------------------------------------------------------------ anahtar */
function anahtarAl() {
  const m = location.hash.match(/t=([\w-]+)/);
  if (m) {
    localStorage.setItem("panel-token", m[1]);
    history.replaceState(null, "", location.pathname);
  }
  durum.token = localStorage.getItem("panel-token") || "";
  return durum.token;
}
function anahtarIste() { $("#anahtar-modal").classList.remove("gizli"); $("#anahtar").focus(); }
$("#anahtar-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const t = $("#anahtar").value.trim().replace(/^.*t=/, "");
  if (!t) return;
  localStorage.setItem("panel-token", t);
  durum.token = t;
  $("#anahtar-modal").classList.add("gizli");
  basla();
});

/* ------------------------------------------------------------ menü */
function kategoriBilgi(ad) {
  return durum.kategoriler[ad] || { renk: "#94a3b8", ikon: "•" };
}
function aracIkon(a) { return a.ikon || kategoriBilgi(a.kategori).ikon; }

async function araclariYukle() {
  const v = await api("/api/araclar");
  durum.araclar = v.araclar;
  durum.kategoriler = v.kategoriler;
  $("#sunucu-bilgi").textContent = `Araç klasörü: ${v.arac_dizini}` + (v.pty ? "" : " · PTY yok (sınırlı terminal)");
  menuCiz();
  kartlariCiz();
  hizliTuslariCiz();
}

/* ana sayfadaki araç kartları */
function kartlariCiz() {
  const kutu = $("#arac-kartlari");
  const sira = Object.keys(durum.kategoriler);
  const liste = [...durum.araclar].filter((a) => !a.calismaz)
    .sort((x, y) => (sira.indexOf(x.kategori) + 1 || 99) - (sira.indexOf(y.kategori) + 1 || 99));
  doldur(kutu, liste.map((a) => {
    const kb = kategoriBilgi(a.kategori);
    return el("button", { class: "arac-kart" + (a.kurulu ? "" : " kurulu-degil"), style: `--renk:${kb.renk}`, onclick: () => aracSec(a.id) },
      el("span", { class: "ust-satir" }, el("span", { text: aracIkon(a) }), a.ad,
        el("span", { class: "durum", title: a.kurulu ? "Kurulu" : "Kurulu değil" })),
      el("p", { text: a.ozet }));
  }));
}

function anaSayfa() {
  menuAc(false);
  durum.secili = null;
  document.body.className = "";
  document.documentElement.style.removeProperty("--vurgu");
  localStorage.removeItem("panel-son-arac");
  $("#arac").classList.add("gizli");
  $("#karsilama").classList.remove("gizli");
  menuCiz();
}
$("#ana-sayfa").addEventListener("click", anaSayfa);

async function hepsiniKur() {
  const msf = $("#msf-dahil").checked;
  const ollama = $("#ollama-dahil").checked;
  if (!confirm("Termux'ta çalışan tüm araçlar ek paketleriyle kurulsun/güncellensin mi?\n\n" +
    "İlk kurulum 10-30 dakika sürebilir ve birkaç yüz MB indirir" + (msf ? " (Metasploit ile ~1 GB daha)" : "") +
    ".\nİlerleme alttaki terminalde görünür; bu sırada paneli kapatma.")) return;
  try {
    const v = await api("/api/kur-hepsi", { metasploit: msf, ollama });
    isEkle(v.is, true);
    durum.kurulumIsi = { is: v.is.id, arac: null };
  } catch (e) { bildir(e.message, true); }
}
$("#hepsini-kur").addEventListener("click", hepsiniKur);
$("#menu-kur").addEventListener("click", () => { anaSayfa(); hepsiniKur(); });

function menuCiz() {
  const filtre = $("#ara").value.trim().toLocaleLowerCase("tr");
  const kutu = $("#menu-liste");
  kutu.replaceChildren();
  const sira = Object.keys(durum.kategoriler);
  const gruplar = new Map();
  for (const a of durum.araclar) {
    const metin = (a.ad + " " + a.ozet + " " + a.kategori).toLocaleLowerCase("tr");
    if (filtre && !metin.includes(filtre)) continue;
    if (!gruplar.has(a.kategori)) gruplar.set(a.kategori, []);
    gruplar.get(a.kategori).push(a);
  }
  const anahtarlar = [...gruplar.keys()].sort((x, y) => (sira.indexOf(x) + 1 || 99) - (sira.indexOf(y) + 1 || 99));
  for (const kat of anahtarlar) {
    const kb = kategoriBilgi(kat);
    kutu.append(el("div", { class: "kategori-baslik", title: kb.aciklama || "" },
      el("span", { class: "nokta", style: `background:${kb.renk}` }), kat));
    for (const a of gruplar.get(kat)) {
      const oge = el("div", {
        class: "menu-oge" + (a.kurulu ? "" : " kurulu-degil") + (a.calismaz ? " calismaz" : "") + (durum.secili?.id === a.id ? " secili" : ""),
        style: `--renk:${kb.renk}`, title: a.ozet,
        onclick: () => aracSec(a.id),
      },
        el("span", { class: "ikon", text: aracIkon(a) }),
        el("span", { class: "ad", text: a.ad }),
        el("span", { class: "durum", title: a.kurulu ? "Kurulu" : "Kurulu değil" }),
        el("button", {
          class: "i-dugme", title: "Bilgi", text: "i",
          onclick: (e) => { e.stopPropagation(); bilgiGoster(a.id); },
        }));
      kutu.append(oge);
    }
  }
  if (!kutu.children.length) kutu.append(el("p", { class: "soluk", style: "padding:14px", text: "Eşleşen araç yok." }));
}

$("#ara").addEventListener("input", menuCiz);
$("#yenile").addEventListener("click", () => araclariYukle().then(() => bildir("Liste yenilendi")).catch((e) => bildir(e.message, true)));
$("#menu-ac").addEventListener("click", () => menuAc(true));
$("#perde").addEventListener("click", () => menuAc(false));
function menuAc(acik) {
  $("#menu").classList.toggle("acik", acik);
  $("#perde").classList.toggle("acik", acik);
}

/* ------------------------------------------------------------ araç seçimi / şekillenen arayüz */
async function aracSec(id, { betik, yenile } = {}) {
  menuAc(false);
  let d;
  try {
    const q = new URLSearchParams({ id });
    if (betik) q.set("betik", betik);
    if (yenile) q.set("yenile", "1");
    $("#eylem-aciklama").textContent = "Araç inceleniyor…";
    d = await api("/api/arac?" + q);
  } catch (e) { return bildir(e.message, true); }
  durum.secili = d;
  localStorage.setItem("panel-son-arac", id);
  const kb = kategoriBilgi(d.kategori);
  document.documentElement.style.setProperty("--vurgu", kb.renk);
  document.body.className = "kip-" + d.tur;
  // Araç sayfası açılınca: Terminal aracında terminal tam ekran, diğerlerinde telefonda küçülür (form rahat görünsün)
  if (d.tur === "kabuk") terminalHal(mobil() ? "tam" : "yarim");
  else if (mobil()) terminalHal("kucuk");

  $("#karsilama").classList.add("gizli");
  $("#arac").classList.remove("gizli");
  $("#arac-ikon").textContent = aracIkon(d);
  $("#arac-ad").textContent = d.ad;
  $("#arac-ozet").textContent = d.bilgi?.ozet || "";
  rozetCiz($("#arac-rozetler"), d);

  const kur = $("#kur-dugme");
  kur.classList.toggle("gizli", !d.kurulum_var);
  kur.textContent = d.kurulu ? "⟳ Güncelle" : "⬇ Kur";
  kur.onclick = () => kurulumBaslat(d);
  $("#tara-dugme").classList.toggle("gizli", !d.kurulu || ["kabuk", "belge"].includes(d.tur));
  $("#tara-dugme").onclick = () => aracSec(d.id, { betik: d.secili_betik, yenile: true });
  $("#bilgi-dugme").onclick = () => bilgiGoster(d.id, d);

  const uyari = $("#arac-uyari");
  const uyarilar = [];
  if (!d.kurulu && !d.calismaz) uyarilar.push(d.kurulum_var ? "Bu araç kurulu değil. Yukarıdaki «⬇ Kur» düğmesine bas (ya da ana sayfadan «Tüm araçları kur»)." : "Bu araç kurulu değil.");
  if (d.uyari) uyarilar.push(d.uyari);
  if (d.bilgi?.root && !d.calismaz) uyarilar.push("Bu araç Android'de normalde root ister; aşağıdaki «Sahte root» kutusu çoğu zaman yeterlidir, ama gerçek root isteyen özellikleri çalışmaz.");
  uyari.textContent = uyarilar.join(" ");
  uyari.classList.toggle("gizli", !uyarilar.length);

  // Termux'ta çalışmayan araç: nedenini göster, çalıştırma alanlarını gizle
  const cz = $("#calismaz-kutu");
  cz.classList.toggle("gizli", !d.calismaz);
  if (d.calismaz) doldur(cz, el("b", { text: "⛔ Bu araç Termux'ta çalışmaz" }), d.calismaz, yerineDugme(d));

  // Nasıl kullanılır? — kayıttaki adımlar, yoksa eylemlerden üretilmiş genel adımlar
  const adimlar = d.kullanim?.length ? d.kullanim : genelAdimlar(d);
  doldur($("#kullanim-adimlar"), adimlar.map((s) => el("li", { text: s })));
  $("#kullanim").classList.toggle("gizli", !!d.calismaz || !adimlar.length);

  // koleksiyon: betik seçimi
  const bs = $("#betik-secim");
  bs.classList.toggle("gizli", !d.betikler);
  if (d.betikler) {
    const sec = $("#betik");
    sec.replaceChildren(el("option", { value: "", text: `— betik seç (${d.betikler.length}) —` }),
      ...d.betikler.map((b) => el("option", { value: b, text: b, selected: b === d.secili_betik })));
    sec.onchange = () => aracSec(d.id, { betik: sec.value || undefined });
  }

  // belge
  const belge = $("#belge");
  belge.classList.toggle("gizli", d.tur !== "belge");
  if (d.tur === "belge") belge.textContent = d.readme || (d.kurulu ? "README bulunamadı." : "Önce kur.");

  // eylem kartları: "Ne yapmak istiyorsun?"
  const TIP_ADI = { sablon: "form", otomatik: "tüm seçenekler", senaryo: "soruları otomatik yanıtlar", etkilesimli: "etkileşimli" };
  doldur($("#sekmeler"), d.eylemler.map((e) =>
    el("button", { class: "eylem-kart", "data-id": e.id, onclick: () => eylemSec(e.id, true) },
      el("b", { text: e.etiket }),
      e.aciklama ? el("span", { text: e.aciklama }) : null,
      el("em", { class: "tip", text: TIP_ADI[e.tip] || e.tip }))));
  const varsayilan = d.eylemler.find((e) => e.id === localStorage.getItem("panel-eylem-" + d.id)) || d.eylemler[0];
  if (varsayilan) eylemSec(varsayilan.id);
  else {
    durum.eylem = null;
    $("#form").replaceChildren();
    $("#eylem-aciklama").textContent = d.tur === "belge" || d.calismaz ? "" :
      (d.kurulu && d.betikler ? "Yukarıdan bir betik seç; form o betiğe göre oluşturulacak." : "");
  }
  $("#calistir-kutu").classList.toggle("gizli", !durum.eylem);
  $("#eylem-baslik").classList.toggle("gizli", d.eylemler.length < 2 || d.tur === "kabuk");
  $("#sekmeler").classList.toggle("gizli", d.eylemler.length < 2 || d.tur === "kabuk");
  const pk = $("#proot-kutu");
  pk.classList.toggle("gizli", !d.kurulu || ["kabuk", "belge", "yerlesik"].includes(d.tur) || !!d.calismaz);
  $("#proot").checked = localStorage.getItem("panel-proot-" + d.id) === "1" || (!!d.bilgi?.root && localStorage.getItem("panel-proot-" + d.id) === null);
  $("#proot-eksik").classList.toggle("gizli", !!d.proot_var);
  menuCiz();

  if (d.tur === "kabuk") kabukAc(d);
}

function rozetCiz(kutu, d) {
  const b = d.bilgi || {};
  doldur(kutu,
    el("span", { class: "rozet vurgu", text: d.kategori }),
    el("span", { class: "rozet " + (d.kurulu ? "yesil" : "kirmizi"), text: d.kurulu ? "kurulu" : "kurulu değil" }),
    b.root ? el("span", { class: "rozet kirmizi", text: "root gerekir" }) : null,
    b.internet ? el("span", { class: "rozet", text: "internet" }) : null,
    d.otomatik ? el("span", { class: "rozet", text: "otomatik keşfedildi" }) : null,
  );
}

function genelAdimlar(d) {
  if (d.tur === "belge") return ["Belgeyi aşağıda oku.", "Denemek istediğin komutu Termux Terminali'ne yapıştır."];
  if (!d.eylemler.length) return [];
  const s = [];
  if (!d.kurulu) s.push("Önce yukarıdaki «⬇ Kur» düğmesiyle aracı kur.");
  if (d.eylemler.some((e) => e.tip === "otomatik"))
    s.push("«Tüm seçenekler» kartı aracın kendi yardımından üretildi: her kutunun altındaki açıklama o seçeneğin ne yaptığını söyler.");
  s.push("Bir kart seç, gerekli (*) alanları doldur ve ▶ Çalıştır'a bas.");
  s.push("Araç soru sorarsa ya da form yoksa «Etkileşimli» kartından başlat ve soruları terminalin altındaki satırdan yanıtla.");
  s.push("Ne yaptığından emin değilsen sağ üstteki i düğmesine ve aracın yardım çıktısına bak.");
  return s;
}

function eylemSec(id, tiklandi) {
  const d = durum.secili;
  const e = d.eylemler.find((x) => x.id === id);
  durum.eylem = e;
  localStorage.setItem("panel-eylem-" + d.id, id);
  for (const s of $("#sekmeler").children) s.classList.toggle("secili", s.dataset.id === id);
  $("#eylem-aciklama").textContent = e.tip === "senaryo"
    ? (e.aciklama || "") + " Bu araç normalde soru sorar; panel cevapları bu formdan alıp sırayla yazar."
    : (e.aciklama || "");
  formCiz(e);
  $("#calistir-kutu").classList.toggle("gizli", e.tip === "etkilesimli" && d.tur === "kabuk");
  $("#ornek-doldur").classList.toggle("gizli", !e.ornek);
  const cal = $("#calistir");
  if (!d.kurulu) cal.textContent = d.kurulum_var ? "⬇ Önce kur" : "Kurulu değil";
  else cal.textContent = e.tip === "etkilesimli" ? "▶ Başlat" : "▶ Çalıştır";
  onizle();
  if (tiklandi) $("#form").scrollIntoView({ behavior: "smooth", block: "nearest" });
}

$("#ornek-doldur").addEventListener("click", () => {
  const ornek = durum.eylem?.ornek || {};
  for (const [ad, deger] of Object.entries(ornek)) {
    const g = $("#form").querySelector(`[name="${CSS.escape(ad)}"]`);
    if (!g) continue;
    if (g.type === "checkbox") g.checked = !!deger; else g.value = deger;
  }
  onizle();
  bildir("Örnek değerler dolduruldu; kendi hedefinle değiştir.");
});
$("#form-temizle").addEventListener("click", () => {
  for (const a of durum.eylem?.alanlar || []) alanBellek(a.ad, null);
  formCiz(durum.eylem);
  $("#ek").value = "";
  onizle();
});

function formCiz(e) {
  const form = $("#form");
  form.replaceChildren();
  const alanlar = e.alanlar || [];
  if (!alanlar.length) {
    if (e.tip === "etkilesimli" && durum.secili.tur !== "kabuk")
      form.append(el("div", { class: "form-bos", text: "Bu kipte form yok. Başlattıktan sonra aracın sorularını terminalin altındaki giriş satırından yanıtla." }));
    return;
  }
  if (alanlar.length > 8) {
    form.append(el("div", { class: "alan form-ara" },
      el("input", { type: "text", placeholder: `${alanlar.length} seçenek içinde ara…`, oninput: (ev) => {
        const q = ev.target.value.toLocaleLowerCase("tr");
        for (const a of form.querySelectorAll("[data-alan]"))
          a.classList.toggle("gizli", !!q && !a.dataset.ara.includes(q));
      } })));
  }
  // zorunlu ve konumsal alanlar önce
  const sirali = [...alanlar].sort((x, y) => (y.zorunlu || y.konumsal ? 1 : 0) - (x.zorunlu || x.konumsal ? 1 : 0));
  for (const a of sirali) form.append(alanCiz(a));
}

function alanCiz(a) {
  const kimlik = "f-" + a.ad.replace(/[^\w-]/g, "_");
  const ara = (a.etiket + " " + (a.yardim || "")).toLocaleLowerCase("tr");
  const bellek = alanBellek(a.ad);
  const kayitli = bellek !== "" ? bellek : (a.varsayilan === undefined || a.varsayilan === true ? (a.varsayilan ? "1" : "") : String(a.varsayilan));
  if (a.tur === "bayrak") {
    return el("label", { class: "alan bayrak", "data-alan": a.ad, "data-ara": ara, for: kimlik },
      el("input", { type: "checkbox", id: kimlik, name: a.ad, checked: kayitli === "1" }),
      el("span", { class: "metin" },
        el("b", { text: a.etiket }),
        a.yardim ? el("span", { class: "ipucu", text: a.yardim }) : null));
  }
  let girdi;
  if (a.tur === "secim") {
    girdi = el("select", { id: kimlik, name: a.ad },
      a.zorunlu ? null : el("option", { value: "", text: "—" }),
      ...a.secenekler.map((s) => el("option", { value: s, text: s, selected: s === kayitli })));
  } else {
    girdi = el("input", {
      type: "text", inputmode: a.tur === "sayi" ? "decimal" : null, id: kimlik, name: a.ad,
      placeholder: a.ipucu || a.metavar || "", required: !!a.zorunlu, spellcheck: "false", autocapitalize: "off",
    });
    if (kayitli) girdi.value = kayitli;
  }
  return el("div", { class: "alan", "data-alan": a.ad, "data-ara": ara },
    el("label", { for: kimlik },
      a.etiket, a.zorunlu ? el("span", { class: "zorunlu", text: "*" }) : null,
      a.konumsal ? el("span", { class: "rozet", text: "konumsal" }) : null),
    girdi,
    a.yardim ? el("span", { class: "ipucu", text: a.yardim }) : null);
}

function alanBellek(ad, deger) {
  const k = `panel-alan-${durum.secili?.id}-${durum.eylem?.id}-${ad}`;
  if (deger === undefined) return localStorage.getItem(k) || "";
  if (deger === null || deger === "") localStorage.removeItem(k);
  else localStorage.setItem(k, deger === true ? "1" : deger === false ? "0" : deger);
}

function formDegerleri() {
  const degerler = {};
  for (const g of $("#form").querySelectorAll("input[name], select[name]")) {
    degerler[g.name] = g.type === "checkbox" ? g.checked : g.value;
  }
  return degerler;
}

function istekGovdesi() {
  const d = durum.secili;
  return { id: d.id, eylem: durum.eylem.id, alanlar: formDegerleri(), ek: $("#ek").value, betik: d.secili_betik,
    proot: !$("#proot-kutu").classList.contains("gizli") && $("#proot").checked };
}

let onizleZaman;
function onizle() {
  clearTimeout(onizleZaman);
  onizleZaman = setTimeout(async () => {
    if (!durum.eylem) return;
    const kutu = $(".onizleme");
    try {
      const v = await api("/api/onizle", istekGovdesi());
      $("#onizleme").textContent = v.komut;
      kutu.classList.remove("hata");
    } catch (e) {
      $("#onizleme").textContent = e.message;
      kutu.classList.add("hata");
    }
  }, 200);
}
$("#form").addEventListener("input", onizle);
$("#form").addEventListener("change", onizle);
$("#ek").addEventListener("input", onizle);
$("#proot").addEventListener("change", () => {
  localStorage.setItem("panel-proot-" + durum.secili.id, $("#proot").checked ? "1" : "0");
  onizle();
});
$("#form").addEventListener("submit", (e) => { e.preventDefault(); calistir(); });
$("#calistir").addEventListener("click", calistir);

async function calistir() {
  if (!durum.eylem) return;
  const d = durum.secili;
  if (!d.kurulu) {
    if (d.kurulum_var) return kurulumBaslat(d);
    return bildir("Bu araç kurulu değil.", true);
  }
  const govde = istekGovdesi();
  try {
    const v = await api("/api/calistir", govde);
    for (const [ad, deger] of Object.entries(govde.alanlar)) alanBellek(ad, deger);
    isEkle(v.is, true);
    if (durum.eylem.tip === "senaryo") bildir("Çalıştı. Aracın soruları formdaki değerlerle otomatik yanıtlanıyor.");
    if (durum.eylem.tip === "etkilesimli" || d.hizli_tuslar?.length) {
      bildir(d.hizli_tuslar?.length ? "Başladı. Menü seçimleri için terminalin üstündeki düğmeleri kullan." :
        "Başladı. Aracın sorularını alttaki satıra yazıp Enter'a bas.");
      if (!mobil()) $("#girdi").focus();   // telefonda klavye açılıp sayfayı kaydırmasın
    }
  } catch (e) { bildir(e.message, true); }
}

/* aktif işin aracına ait hızlı menü düğmeleri */
function hizliTuslariCiz() {
  const kutu = $("#hizli-tuslar");
  const k = durum.isler.get(durum.aktifIs);
  const arac = k && durum.araclar.find((a) => a.id === k.ozet.arac);
  const tuslar = (k && k.ozet.kod == null && arac?.hizli_tuslar) || [];
  doldur(kutu, tuslar.map((t) => el("button", { text: t.etiket, title: "Gönder: " + JSON.stringify(t.gonder), onclick: () => aktifeYaz(t.gonder) })));
  kutu.classList.toggle("gizli", !tuslar.length);
}

async function kurulumBaslat(d) {
  const ne = d.kurulu ? "güncellensin" : "kurulsun";
  if (!confirm(`${d.ad} ${ne} mi?\nİşlem terminalde görünecek.`)) return;
  try {
    const v = await api("/api/kur", { id: d.id });
    isEkle(v.is, true);
    durum.kurulumIsi = { is: v.is.id, arac: d.id };
  } catch (e) { bildir(e.message, true); }
}

function kabukAc(d) {
  // Kabuk zaten açıksa ona geç, yoksa yeni oturum başlat
  for (const [id, i] of durum.isler) if (i.ozet.arac === d.id && i.ozet.kod == null) return isSec(id);
  calistir();
}

/* ------------------------------------------------------------ (i) bilgi penceresi */
// Çalışmayan aracın yerine yazılmış betiğe geçiş düğmesi
function yerineDugme(d, modal) {
  if (!d.yerine) return null;
  const hedef = durum.araclar.find((a) => a.id === d.yerine);
  const ad = hedef ? hedef.ad : d.yerine;
  return el("div", { class: "yerine-kutu" },
    el("span", { text: "Aynı işi Termux'ta yapan karşılığı: " }),
    el("button", { class: "ana-dugme", text: "→ " + ad + " aracını aç", onclick: () => { if (modal) $("#modal").classList.add("gizli"); aracSec(d.yerine); } }));
}

async function bilgiGoster(id, hazir) {
  let d = hazir;
  if (!d) {
    try { d = await api("/api/arac?id=" + encodeURIComponent(id)); }
    catch (e) { return bildir(e.message, true); }
  }
  const kb = kategoriBilgi(d.kategori);
  const b = d.bilgi || {};
  const depo = d.kaynak || d.kaynak_depo;
  const kutu = $("#modal-icerik");
  $("#modal .modal-kutu").style.setProperty("--renk", kb.renk);
  const otomatik = d.eylemler.find((e) => e.tip === "otomatik");
  const bolum = (baslik, ...icerik) => el("div", { class: "bilgi-bolum" }, el("h3", { text: baslik }), ...icerik);

  doldur(kutu,
    el("div", { class: "bilgi-ust" },
      el("div", { class: "arac-ikon", style: `--vurgu:${kb.renk}`, text: aracIkon(d) }),
      el("div", {}, el("h2", { text: d.ad }), (() => { const r = el("div", { class: "rozetler" }); rozetCiz(r, d); return r; })())),
    el("p", { text: b.ozet || "" }),
    d.calismaz ? el("div", { class: "calismaz-kutu" }, el("b", { text: "⛔ Termux'ta çalışmaz" }), d.calismaz, yerineDugme(d, true)) : null,
    d.yerine_gecer ? el("p", { class: "yerine-not", text: "↺ " + d.yerine_gecer + " aracının Termux'ta çalışan karşılığıdır (aynı mantık, root'suz)." }) : null,
    b.ne_yapar ? bolum("Ne yapar?", el("p", { text: b.ne_yapar })) : null,
    d.kullanim?.length ? bolum("Adım adım kullanım", el("ol", { class: "adimlar" }, d.kullanim.map((s) => el("li", { text: s })))) : null,
    b.nasil ? bolum("Dikkat edilecekler", el("p", { text: b.nasil })) : null,
    d.eylemler.length ? bolum("Bu panelde neler yapabilirsin?",
      el("ul", { class: "eylem-liste" }, ...d.eylemler.map((e) =>
        el("li", {}, el("b", { text: e.etiket }), e.aciklama ? " — " + e.aciklama : "")))) : null,
    bolum("Teknik bilgi",
      el("dl", { class: "bilgi-tablo" },
        el("dt", { text: "Durum" }), el("dd", { text: d.kurulu ? "Kurulu" : "Kurulu değil" }),
        el("dt", { text: "Tür" }), el("dd", { text: ({ dizin: "Depo (betik)", komut: "Sistem komutu", kabuk: "Kabuk", koleksiyon: "Betik koleksiyonu", belge: "Belge", yerlesik: "Panelle gelen betik" })[d.tur] || d.tur }),
        d.giris_metni ? el("dt", { text: "Komut" }) : null, d.giris_metni ? el("dd", {}, el("code", { text: d.giris_metni })) : null,
        d.dizin ? el("dt", { text: "Klasör" }) : null, d.dizin ? el("dd", {}, el("code", { text: d.dizin })) : null,
        el("dt", { text: "Root" }), el("dd", { text: b.root ? "Gerekir" : "Gerekmez" }),
        el("dt", { text: "İnternet" }), el("dd", { text: b.internet ? "Gerekir" : "Gerekmez" }),
        b.gereksinim?.length ? el("dt", { text: "Gereksinim" }) : null, b.gereksinim?.length ? el("dd", { text: b.gereksinim.join(", ") }) : null,
        otomatik ? el("dt", { text: "Algılanan" }) : null, otomatik ? el("dd", { text: `${otomatik.alanlar.length} seçenek (--help)` }) : null,
        depo ? el("dt", { text: "Kaynak" }) : null,
        depo ? el("dd", {}, el("a", { href: "https://github.com/" + depo, target: "_blank", rel: "noopener", text: depo })) : null,
        b.kaynak_url ? el("dt", { text: "Belgeler" }) : null,
        b.kaynak_url ? el("dd", {}, el("a", { href: b.kaynak_url, target: "_blank", rel: "noopener", text: b.kaynak_url })) : null)),
    d.yardim_ham ? el("details", {}, el("summary", { text: "Aracın kendi yardım çıktısı (--help)" }), el("pre", { text: d.yardim_ham })) : null,
    d.readme && d.tur !== "belge" ? el("details", {}, el("summary", { text: "README" }), el("pre", { text: d.readme })) : null,
    el("p", { class: "uyari-kutu", text: "Yalnızca kendi sistemlerinde ya da yazılı izin aldığın hedeflerde kullan. İzinsiz tarama ve bilgi toplama suçtur." }),
  );
  $("#modal").classList.remove("gizli");
}
$("#modal-kapat").addEventListener("click", () => $("#modal").classList.add("gizli"));
$("#modal").addEventListener("click", (e) => { if (e.target.id === "modal") $("#modal").classList.add("gizli"); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape") $("#modal").classList.add("gizli"); });

/* ------------------------------------------------------------ ANSI terminal ekranı */
const PALET = ["#1e293b", "#f87171", "#4ade80", "#facc15", "#60a5fa", "#e879f9", "#22d3ee", "#e2e8f0",
  "#64748b", "#fca5a5", "#86efac", "#fde047", "#93c5fd", "#f0abfc", "#67e8f9", "#ffffff"];
function renk256(n) {
  if (n < 16) return PALET[n];
  if (n >= 232) { const g = 8 + (n - 232) * 10; return `rgb(${g},${g},${g})`; }
  n -= 16;
  const c = (x) => (x ? 55 + x * 40 : 0);
  return `rgb(${c(Math.floor(n / 36))},${c(Math.floor(n / 6) % 6)},${c(n % 6)})`;
}

class Ekran {
  constructor() {
    this.el = el("div", { class: "ekran" });
    this.stil = {};
    this.artik = "";
    this.yeniSatir();
  }
  yeniSatir() {
    this.satir = el("div", { class: "satir" });
    this.el.append(this.satir);
    while (this.el.childElementCount > 4000) this.el.firstElementChild.remove();
  }
  temizle() { this.el.replaceChildren(); this.yeniSatir(); }
  yaz(metin) {
    const altta = this.el.scrollHeight - this.el.scrollTop - this.el.clientHeight < 40;
    metin = this.artik + metin;
    this.artik = "";
    const m0 = metin.match(/(\x1b[^a-zA-Z\x07]*|\r)$/);    // yarım kalan kaçış dizisi / \r
    if (m0) { this.artik = m0[0]; metin = metin.slice(0, -m0[0].length); }
    const re = /\x1b\[([0-9;?]*)([A-Za-z@`])|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[()][A-Z0-9]|\x1b[=>78DEMc]|\r\n|\r|\n|\x08|\x07/g;
    let son = 0, m;
    while ((m = re.exec(metin))) {
      if (m.index > son) this.duz(metin.slice(son, m.index));
      this.kontrol(m);
      son = re.lastIndex;
    }
    if (son < metin.length) this.duz(metin.slice(son));
    if (altta) this.el.scrollTop = this.el.scrollHeight;
  }
  duz(t) {
    const s = this.stil;
    if (!s.r && !s.z && !s.k && !s.s && !s.it && !s.a && !s.ters) { this.satir.append(t); return; }
    const sinif = ["k", "s", "it", "a", "ters"].filter((x) => s[x]).join(" ");
    const span = el("span", { class: sinif || null });
    if (s.r) span.style.color = s.r;
    if (s.z) span.style.background = s.z;
    span.textContent = t;
    this.satir.append(span);
  }
  kontrol(m) {
    const t = m[0];
    if (t === "\n" || t === "\r\n") return this.yeniSatir();
    if (t === "\r") return this.satir.replaceChildren();
    if (t === "\x08") {
      const sonDugum = this.satir.lastChild;
      if (sonDugum) {
        const hedef = sonDugum.nodeType === 3 ? sonDugum : sonDugum.firstChild;
        if (hedef) hedef.textContent = hedef.textContent.slice(0, -1);
      }
      return;
    }
    if (m[2] === "m") return this.sgr(m[1]);
    if (m[2] === "J" && (m[1] === "2" || m[1] === "3")) return this.temizle();
    if (m[2] === "K" && (m[1] === "2" || m[1] === "")) return; // satır silme: yok say
    if (t === "\x1bc") return this.temizle();
  }
  sgr(p) {
    const k = p === "" ? [0] : p.split(";").map(Number);
    for (let i = 0; i < k.length; i++) {
      const n = k[i];
      if (n === 0) this.stil = {};
      else if (n === 1) this.stil.k = true;
      else if (n === 2) this.stil.s = true;
      else if (n === 3) this.stil.it = true;
      else if (n === 4) this.stil.a = true;
      else if (n === 7) this.stil.ters = true;
      else if (n === 22) this.stil.k = this.stil.s = false;
      else if (n === 23) this.stil.it = false;
      else if (n === 24) this.stil.a = false;
      else if (n === 27) this.stil.ters = false;
      else if (n >= 30 && n <= 37) this.stil.r = PALET[n - 30];
      else if (n >= 90 && n <= 97) this.stil.r = PALET[n - 90 + 8];
      else if (n === 39) this.stil.r = null;
      else if (n >= 40 && n <= 47) this.stil.z = PALET[n - 40];
      else if (n >= 100 && n <= 107) this.stil.z = PALET[n - 100 + 8];
      else if (n === 49) this.stil.z = null;
      else if (n === 38 || n === 48) {
        const hedef = n === 38 ? "r" : "z";
        if (k[i + 1] === 5) { this.stil[hedef] = renk256(k[i + 2] || 0); i += 2; }
        else if (k[i + 1] === 2) { this.stil[hedef] = `rgb(${k[i + 2] || 0},${k[i + 3] || 0},${k[i + 4] || 0})`; i += 4; }
      }
    }
  }
}

/* ------------------------------------------------------------ işler */
function isEkle(ozet, sec) {
  if (durum.isler.has(ozet.id)) { if (sec) isSec(ozet.id); return; }
  const ekran = new Ekran();
  const kayit = { ozet, ekran, i: 0, kaynak: null };
  durum.isler.set(ozet.id, kayit);
  $("#ekranlar .bos")?.remove();
  $("#ekranlar").append(ekran.el);
  akisBagla(kayit);
  if (sec) terminalAc();
  if (sec || !durum.aktifIs) isSec(ozet.id);
  else { ekran.el.classList.add("gizli"); isSekmeleriCiz(); }
}

function akisBagla(kayit) {
  if (kayit.kaynak) kayit.kaynak.close();
  const q = new URLSearchParams({ is: kayit.ozet.id, i: kayit.i, t: durum.token });
  const es = new EventSource("/api/akis?" + q);
  kayit.kaynak = es;
  es.addEventListener("cikti", (e) => {
    const v = JSON.parse(e.data);
    kayit.i = v.i;
    kayit.ekran.yaz(v.m);
  });
  es.addEventListener("son", (e) => {
    const v = JSON.parse(e.data);
    kayit.ozet.kod = v.kod;
    es.close();
    kayit.kaynak = null;
    isSekmeleriCiz();
    if (durum.kurulumIsi?.is === kayit.ozet.id) {
      const aracId = durum.kurulumIsi.arac;
      durum.kurulumIsi = null;
      bildir(v.kod === 0 ? "Kurulum tamamlandı" : "Kurulum hata ile bitti", v.kod !== 0);
      araclariYukle().then(() => { if (durum.secili?.id === aracId) aracSec(aracId); });
    }
  });
  es.onerror = () => {
    es.close();
    kayit.kaynak = null;
    if (kayit.ozet.kod == null && durum.isler.has(kayit.ozet.id)) setTimeout(() => akisBagla(kayit), 1500);
  };
}

function isSec(id) {
  durum.aktifIs = id;
  for (const [k, v] of durum.isler) v.ekran.el.classList.toggle("gizli", k !== id);
  isSekmeleriCiz();
  const k = durum.isler.get(id);
  if (k) k.ekran.el.scrollTop = k.ekran.el.scrollHeight;
}

function isSekmeleriCiz() {
  const kutu = $("#is-sekmeleri");
  kutu.replaceChildren();
  let calisan = 0;
  for (const [id, k] of durum.isler) {
    const o = k.ozet;
    if (o.kod == null) calisan++;
    kutu.append(el("div", {
      class: "is-sekme" + (id === durum.aktifIs ? " secili" : "") + (o.kod == null ? "" : o.kod === 0 ? " bitti" : " hatali"),
      title: o.komut, onclick: (e) => { e.stopPropagation(); isSec(id); terminalAc(); },
    }, el("span", { class: "nokta" }), o.baslik));
  }
  $("#is-sayisi").textContent = calisan;
  hizliTuslariCiz();
}

async function aktifeYaz(metin) {
  const id = durum.aktifIs;
  if (!id) return bildir("Önce bir iş başlat", true);
  const k = durum.isler.get(id);
  if (k.ozet.kod != null) return bildir("Bu iş bitti", true);
  try { await api("/api/yaz", { is: id, metin }); } catch (e) { bildir(e.message, true); }
}

$("#girdi-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const g = $("#girdi");
  aktifeYaz(g.value + "\r");
  if (g.value.trim()) gecmisEkle(g.value);
  g.value = "";
});
// giriş satırı geçmişi (↑/↓)
const gecmis = JSON.parse(localStorage.getItem("panel-gecmis") || "[]");
let gecmisI = gecmis.length;
function gecmisEkle(s) {
  if (gecmis[gecmis.length - 1] !== s) gecmis.push(s);
  while (gecmis.length > 100) gecmis.shift();
  localStorage.setItem("panel-gecmis", JSON.stringify(gecmis));
  gecmisI = gecmis.length;
}
$("#girdi").addEventListener("keydown", (e) => {
  if (e.key === "ArrowUp" && gecmisI > 0) { e.preventDefault(); e.target.value = gecmis[--gecmisI]; }
  else if (e.key === "ArrowDown") { e.preventDefault(); gecmisI = Math.min(gecmis.length, gecmisI + 1); e.target.value = gecmis[gecmisI] || ""; }
  else if (e.key === "c" && e.ctrlKey && !window.getSelection().toString()) { e.preventDefault(); aktifeYaz("\x03"); }
  else if (e.key === "Tab") { e.preventDefault(); aktifeYaz(e.target.value + "\t"); e.target.value = ""; }
});
for (const b of document.querySelectorAll("[data-tus]")) b.addEventListener("click", () => aktifeYaz(b.dataset.tus));
$("#t-durdur").addEventListener("click", async () => {
  if (durum.aktifIs) try { await api("/api/durdur", { is: durum.aktifIs }); } catch (e) { bildir(e.message, true); }
});
$("#t-temizle").addEventListener("click", () => durum.isler.get(durum.aktifIs)?.ekran.temizle());
$("#t-kapat").addEventListener("click", async () => {
  const id = durum.aktifIs;
  if (!id) return;
  const k = durum.isler.get(id);
  if (k.ozet.kod == null && !confirm("İş hâlâ çalışıyor. Durdurulup kapatılsın mı?")) return;
  try { await api("/api/kapat", { is: id }); } catch (e) { /* zaten silinmiş olabilir */ }
  k.kaynak?.close();
  k.ekran.el.remove();
  durum.isler.delete(id);
  durum.aktifIs = null;
  const kalan = [...durum.isler.keys()];
  if (kalan.length) isSec(kalan[kalan.length - 1]);
  else { $("#ekranlar").append(el("div", { class: "bos soluk", text: "Henüz çalışan bir iş yok." })); isSekmeleriCiz(); }
});
/* ------------------------------------------------------------ terminal boyutu: kucuk | yarim | tam */
function mobil() { return innerWidth < 860; }
function terminalHal(hal) {
  const t = $("#terminal");
  for (const h of ["kucuk", "yarim", "tam"]) t.classList.toggle(h, h === hal);
  document.querySelectorAll(".terminal-dugmeler [data-hal]").forEach((b) => b.classList.toggle("secili", b.dataset.hal === hal));
  document.body.classList.toggle("terminal-tam", hal === "tam");
  const k = durum.isler.get(durum.aktifIs);
  if (k && hal !== "kucuk") requestAnimationFrame(() => { k.ekran.el.scrollTop = k.ekran.el.scrollHeight; });
}
function terminalAc() {   // bir iş başlayınca ya da sekmesine dokununca
  const t = $("#terminal");
  if (t.classList.contains("kucuk")) terminalHal(mobil() ? "tam" : "yarim");
}
document.querySelectorAll(".terminal-dugmeler [data-hal]").forEach((b) =>
  b.addEventListener("click", (e) => { e.stopPropagation(); terminalHal(b.dataset.hal); }));
$(".terminal-ust").addEventListener("click", () => { if ($("#terminal").classList.contains("kucuk")) terminalHal(mobil() ? "tam" : "yarim"); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && $("#terminal").classList.contains("tam")) terminalHal(mobil() ? "kucuk" : "yarim"); });
terminalHal("kucuk");
$("#isler-dugme").addEventListener("click", () => {
  terminalHal($("#terminal").classList.contains("kucuk") ? (mobil() ? "tam" : "yarim") : "kucuk");
});

/* ------------------------------------------------------------ başlangıç */
async function basla() {
  if (!anahtarAl()) return anahtarIste();
  try {
    await araclariYukle();
    const v = await api("/api/isler");
    for (const o of v.isler) isEkle(o, false);   // sayfa yenilense de işler kaybolmaz
    const son = localStorage.getItem("panel-son-arac");
    if (son && durum.araclar.some((a) => a.id === son)) aracSec(son);
  } catch (e) { bildir(e.message, true); }
}
basla();
