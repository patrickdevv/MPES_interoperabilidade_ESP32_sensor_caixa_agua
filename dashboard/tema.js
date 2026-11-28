// Tema da Nível: claro ou escuro como o sistema da pessoa, ou o que ela escolheu no botão de luz (guardado no navegador).
// Vai no <head>, sem defer, para o tema certo já estar na primeira pintura, sem piscar.
(() => {
  const raiz = document.documentElement;
  raiz.classList.add("js"); // com JavaScript, a capa pode esconder o que aparece ao rolar
  const escuroNoSistema = matchMedia("(prefers-color-scheme: dark)");
  const guardado = () => {
    try { return localStorage.getItem("nivel-tema"); } catch { return null; } // navegação privada: segue o sistema
  };
  const guarda = (valor) => {
    try { localStorage.setItem("nivel-tema", valor); } catch { /* sem armazenamento, vale só nesta visita */ }
  };
  const aplica = (tema) => {
    raiz.dataset.tema = tema;
    // há um theme-color por esquema do sistema; o tema escolhido no botão vale para os dois
    document.querySelectorAll('meta[name="theme-color"]').forEach((m) => m.setAttribute("content", tema === "escuro" ? "#0B1522" : "#FFFFFF"));
  };
  aplica(guardado() || (escuroNoSistema.matches ? "escuro" : "claro"));
  // sem escolha guardada, acompanha o sistema quando ele muda
  escuroNoSistema.addEventListener("change", (e) => guardado() || aplica(e.matches ? "escuro" : "claro"));

  document.addEventListener("click", (evento) => {
    const botao = evento.target.closest("[data-alterna-tema]");
    if (!botao) return;
    const novo = raiz.dataset.tema === "escuro" ? "claro" : "escuro";
    guarda(novo);
    if (!document.startViewTransition || matchMedia("(prefers-reduced-motion: reduce)").matches) {
      aplica(novo);
      return;
    }
    // o tema novo aparece num círculo que cresce do clique. Pelo teclado não há clique, e o círculo sai do botão
    const caixa = botao.getBoundingClientRect();
    const x = evento.clientX || caixa.left + caixa.width / 2;
    const y = evento.clientY || caixa.top + caixa.height / 2;
    const raio = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y));
    // as partes com transição própria entre telas (o topo, o conteúdo) entram no círculo junto com o resto
    raiz.classList.add("trocando-tema");
    const troca = document.startViewTransition(() => aplica(novo));
    troca.ready
      .then(() => raiz.animate(
        { clipPath: [`circle(0px at ${x}px ${y}px)`, `circle(${raio}px at ${x}px ${y}px)`] },
        { duration: 550, easing: "cubic-bezier(.4, 0, .2, 1)", pseudoElement: "::view-transition-new(root)" },
      ))
      .catch(() => {}); // o navegador pode pular a transição, e o tema já foi aplicado
    troca.finished.finally(() => raiz.classList.remove("trocando-tema"));
  });
})();
