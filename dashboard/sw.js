// Service worker da Nível: guarda a casca do sistema (HTML, CSS, JS, ícones e fontes) para o app instalado abrir rápido.
// Os dados NUNCA passam por aqui: login, banco em tempo real e qualquer chamada do Firebase vão direto à rede.
// Os arquivos da casa vêm sempre da rede primeiro, e o cache só serve para abrir sem internet: um deploy novo chega
// inteiro (nunca o HTML novo com o JS velho) sem trocar nada aqui. Mudar o nome do CACHE só apaga o cache antigo.
const CACHE = "nivel-casca-v2";
const CASCA = [
  "./", "index.html", "base.css", "capa.css", "sistema.css", "tema.js", "app.js", "visual.js", "telas.js", "banco.js", "regras.js", "config.js",
  "manifest.webmanifest", "icones/icone-192.png", "icones/icone-512.png", "icones/apple-touch-icon.png",
];
// de fora da casa, só bibliotecas e fontes com a versão no endereço (nada de dado), que podem vir do cache
const DE_FORA = [/^https:\/\/fonts\.googleapis\.com\/css2/, /^https:\/\/fonts\.gstatic\.com\//, /^https:\/\/www\.gstatic\.com\/firebasejs\//];

self.addEventListener("install", (e) => {
  // um arquivo que falhar (o config.js, por exemplo) não impede a instalação
  e.waitUntil(caches.open(CACHE).then((c) => Promise.all(CASCA.map((u) => c.add(u).catch(() => {})))).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys()
    .then((nomes) => Promise.all(nomes.filter((n) => n.startsWith("nivel-") && n !== CACHE).map((n) => caches.delete(n))))
    .then(() => self.clients.claim()));
});

function guardavel(url) {
  if (url.origin === self.location.origin) {
    // /__/ são os endereços reservados do Firebase Hosting, e docs/ guarda o PDF, que não precisa ocupar o cache
    return !url.pathname.startsWith("/__/") && !url.pathname.startsWith("/docs/");
  }
  return DE_FORA.some((r) => r.test(url.href));
}

async function redePrimeiro(pedido) {
  const cache = await caches.open(CACHE);
  try {
    // no-cache: o navegador confere com o servidor (304 se nada mudou) em vez de usar a cópia de até 1 h dele
    const resposta = await fetch(pedido, { cache: "no-cache" });
    if (resposta.ok) cache.put(pedido, resposta.clone());
    return resposta;
  } catch {
    const pagina = pedido.mode === "navigate" ? await cache.match("index.html") : undefined;
    return (await cache.match(pedido)) || pagina || Response.error();
  }
}

async function cacheEAtualiza(pedido) {
  const cache = await caches.open(CACHE);
  const guardada = await cache.match(pedido);
  const daRede = fetch(pedido).then((resposta) => {
    if (resposta.ok || resposta.type === "opaque") cache.put(pedido, resposta.clone());
    return resposta;
  }).catch(() => guardada || Response.error());
  return guardada || daRede;
}

self.addEventListener("fetch", (e) => {
  const pedido = e.request;
  if (pedido.method !== "GET") return;
  const url = new URL(pedido.url);
  if (!guardavel(url)) return; // Firebase (Auth, Realtime Database, googleapis, firebaseio) e o resto: direto à rede, sem cache
  e.respondWith(url.origin === self.location.origin ? redePrimeiro(pedido) : cacheEAtualiza(pedido));
});
