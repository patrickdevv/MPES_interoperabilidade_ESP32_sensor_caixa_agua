// Service worker da Nível: guarda a casca do sistema (HTML, CSS, JS, ícones e fontes) para o app instalado abrir rápido.
// Os dados NUNCA passam por aqui: login, banco em tempo real e qualquer chamada do Firebase vão direto à rede.
// Ao publicar uma versão nova da casca, troque o número do CACHE: o cache antigo é apagado na ativação.
const CACHE = "nivel-casca-v1";
const CASCA = [
  "./", "index.html", "estilo.css", "tema.js", "app.js", "visual.js", "telas.js", "banco.js", "config.js",
  "manifest.webmanifest", "icones/icone-192.png", "icones/icone-512.png", "icones/apple-touch-icon.png",
];
// de fora da casa, só bibliotecas e fontes com endereço fixo (nada de dado)
const DE_FORA = [/^https:\/\/fonts\.googleapis\.com\/css2/, /^https:\/\/fonts\.gstatic\.com\//, /^https:\/\/www\.gstatic\.com\/firebasejs\//];
const LOCAL = ["localhost", "127.0.0.1"].includes(self.location.hostname);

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
    const resposta = await fetch(pedido);
    if (resposta.ok) cache.put(pedido, resposta.clone());
    return resposta;
  } catch {
    return (await cache.match(pedido)) || (await cache.match("index.html")) || Response.error();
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
  // a página sempre tenta a rede primeiro, para a versão nova aparecer logo. Em localhost, tudo vem da rede (desenvolvimento)
  if (pedido.mode === "navigate" || LOCAL) { e.respondWith(redePrimeiro(pedido)); return; }
  e.respondWith(cacheEAtualiza(pedido));
});
