// Página de conexão do piloto: etapas, consentimento, perfil e o widget oficial da Pluggy.
// O estado de cada participante fica no servidor (pela sessão ou pelo link de convite), não no navegador.
// Assim, quem autoriza no app do banco pelo celular e volta para a página continua de onde parou.
(() => {
  const $ = (s) => document.querySelector(s);
  const $$ = (s) => [...document.querySelectorAll(s)];
  // O convite vem no caminho (/c/XYZ) ou, nos links antigos, em ?c=XYZ. A volta do app do banco
  // pode grudar parâmetros no endereço, então só vale o trecho com cara de convite. Se ele sumir,
  // usa o último guardado neste celular.
  const RE_CONVITE = /^[A-Za-z0-9_-]{16,64}/;
  const doEndereco = (location.pathname.match(/^\/c\/([^/?#]+)/) || [])[1]
    || new URLSearchParams(location.search).get("c") || "";
  const lido = (doEndereco.match(RE_CONVITE) || [])[0] || null;
  const guardado = (() => { try { return localStorage.getItem("tempi-convite"); } catch (e) { return null; } })();
  const estado = { c: lido || guardado, perfil: null, sandbox: false, publico: false, sessao: null, vigia: null };

  // ---------- etapas ----------
  function ir(n, foco = true) {
    $$(".etapa").forEach((e) => (e.hidden = Number(e.dataset.etapa) !== n));
    $("#passos").hidden = n >= 7;
    $$(".passos li").forEach((li) => {
      const p = Number(li.dataset.passo);
      li.classList.toggle("atual", p === n);
      li.classList.toggle("feito", p < n);
      if (p === n) li.setAttribute("aria-current", "step"); else li.removeAttribute("aria-current");
    });
    if (n === 5) $("#codigo").textContent = (estado.sessao && estado.sessao.codigo) || "";
    window.scrollTo({ top: 0 });
    const titulo = $(`.etapa[data-etapa="${n}"] h1, .etapa[data-etapa="${n}"] h2`);
    if (titulo && foco) { titulo.tabIndex = -1; titulo.focus({ preventScroll: true }); }
  }
  $$("[data-ir]").forEach((b) => b.addEventListener("click", () => ir(Number(b.dataset.ir))));

  // ---------- consentimento ----------
  const consentimento = () => ({
    c: estado.c, termo: $("#c-termo").checked, uso: $("#c-uso").checked,
    ia: $("#c-ia").checked, perfil: estado.perfil,
  });
  const atualizarConsent = () => { $("#ok-consent").disabled = !($("#c-termo").checked && $("#c-uso").checked); };
  ["#c-termo", "#c-uso"].forEach((s) => $(s).addEventListener("change", atualizarConsent));

  function montarPerfis(perfis) {
    const caixa = $("#perfis");
    caixa.innerHTML = "";
    Object.entries(perfis).forEach(([chave, texto]) => {
      const l = document.createElement("label");
      l.className = "perfil";
      const i = document.createElement("input");
      i.type = "radio"; i.name = "perfil"; i.value = chave;
      i.addEventListener("change", () => { estado.perfil = chave; $("#ok-perfil").disabled = false; });
      const s = document.createElement("span");
      s.textContent = texto;
      l.append(i, s);
      caixa.append(l);
    });
  }

  // ---------- servidor ----------
  async function post(caminho, corpo) {
    const r = await fetch(caminho, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(corpo) });
    const dados = await r.json().catch(() => ({}));
    if (r.status === 403) { ir(9); throw new Error(dados.erro || "Link inválido."); }
    if (!r.ok) throw new Error(dados.erro || "Algo deu errado. Tente de novo.");
    return dados;
  }

  // ---------- bancos ----------
  const ROTULO = { processando: "baixando e protegendo…", ok: "conectado e protegido", erro: "não deu certo, conecte de novo" };
  function erro(msg) { const e = $("#erro"); e.textContent = msg || ""; e.hidden = !msg; }

  function aplicar(s) {
    estado.sessao = s;
    const ul = $("#bancos");
    ul.innerHTML = "";
    (s.bancos || []).forEach((b) => {
      const li = document.createElement("li");
      if (b.estado === "erro") li.className = "erro-item";
      const nome = document.createElement("strong");
      nome.textContent = b.nome;
      const det = document.createElement("span");
      det.className = "nota";
      det.textContent = ROTULO[b.estado] || "";
      li.append(nome, det);
      if (b.estado === "erro" && b.motivo) {  // o porquê, em linguagem simples
        const m = document.createElement("p");
        m.className = "motivo";
        m.textContent = b.motivo;
        li.append(m);
      }
      ul.append(li);
    });
    const processando = (s.bancos || []).some((b) => b.estado === "processando");
    const algumOk = (s.bancos || []).some((b) => b.estado === "ok");
    $("#processando").hidden = !processando;
    $("#terminei").disabled = processando || !algumOk;
    $("#conectar").textContent = (s.bancos || []).length ? "Conectar outro banco" : "Conectar um banco";
    // quem já tem banco conectado pode sair e apagar tudo, pelo mesmo link
    $$("[data-sair]").forEach((b) => { if (b.closest('[data-etapa="4"]')) b.hidden = !(s.bancos || []).length; });

    const f = $("#falta");
    if (s.faltam && s.faltam.length && !processando) {
      f.innerHTML = "";
      const t = document.createElement("p");
      t.innerHTML = "<strong>Vimos transferências suas vindas de outros bancos:</strong> ";
      t.append(document.createTextNode(s.faltam.join(", ") + "."));
      const n = document.createElement("p");
      n.className = "nota";
      n.textContent = "Se você usa esses bancos no dia a dia, conecte também. Sem eles, a previsão vê só parte do seu dinheiro.";
      f.append(t, n);
      f.hidden = false;
    } else {
      f.hidden = true;
    }
    // acompanha enquanto há banco sendo baixado
    if (processando && !estado.vigia) estado.vigia = setInterval(atualizar, 3000);
    if (!processando && estado.vigia) { clearInterval(estado.vigia); estado.vigia = null; }
  }

  async function atualizar() {
    try {
      const r = await fetch(`/api/estado?c=${encodeURIComponent(estado.c)}`);
      const s = await r.json();
      if (!s.valido) { ir(9); return; }
      aplicar(s);
    } catch (e) { /* sem rede por um instante: tenta de novo no próximo ciclo */ }
  }

  async function avisarItem(item, nome) {
    if (!item || !item.id) return;
    try { aplicar(await post("/api/item", { c: estado.c, item_id: item.id, nome })); } catch (e) { erro(e.message); }
  }

  async function conectar() {
    erro("");
    if (typeof PluggyConnect === "undefined") { erro("O componente da Pluggy não carregou. Confira a internet e recarregue a página."); return; }
    let token;
    try { token = (await post("/api/token", consentimento())).token; } catch (e) { erro(e.message); return; }
    const nomeDe = (item) => (item && item.connector && item.connector.name) || null;
    const w = new PluggyConnect({
      connectToken: token,
      includeSandbox: estado.sandbox,
      connectorTypes: ["PERSONAL_BANK"],
      products: ["ACCOUNTS", "TRANSACTIONS", "CREDIT_CARDS"],
      language: "pt",
      // a conexão é registrada assim que existe, antes de a pessoa ir para o app do banco
      onEvent: (ev) => {
        const item = ev && (ev.item || (ev.data && ev.data.item));
        if (item && item.id) avisarItem(item, nomeDe(item));
      },
      onSuccess: (data) => {
        const item = (data && data.item) || data || {};
        avisarItem(item, nomeDe(item));
      },
      onError: (e) => {
        const item = (e && e.data && e.data.item) || {};
        const codigo = (e && e.code) || item.executionStatus || "";
        console.error("[Tempi] erro da Pluggy", e);
        const texto = `${(e && e.message) || ""} ${codigo}`.toLowerCase();
        if (item.executionStatus === "USER_AUTHORIZATION_PENDING") erro("Falta concluir a autorização no app do seu banco.");
        else if (/already|duplicad|já existe|ja existe/.test(texto))
          erro("Este banco já está conectado com a Tempi. Se você saiu do piloto há pouco, espere alguns minutos e tente de novo, ou fale com a gente por stemarq.contato@gmail.com.");
        else erro("A conexão não foi concluída. Você pode tentar de novo ou escolher outro banco."
                  + (codigo ? ` (código da Pluggy: ${codigo})` : ""));
        atualizar();
      },
      onClose: () => atualizar(),
    });
    w.init();
  }
  $("#conectar").addEventListener("click", conectar);

  // ---------- sair do piloto ----------
  let voltarPara = 5;
  $$("[data-sair]").forEach((b) => b.addEventListener("click", () => {
    voltarPara = Number(b.closest(".etapa").dataset.etapa);
    $("#erro-sair").hidden = true;
    ir(7);
  }));
  $("#sair-voltar").addEventListener("click", () => ir(voltarPara));
  $("#sair-confirma").addEventListener("click", async () => {
    const botao = $("#sair-confirma");
    botao.disabled = true; botao.textContent = "Apagando…";
    try {
      await post("/api/sair", { c: estado.c });
      if (estado.vigia) { clearInterval(estado.vigia); estado.vigia = null; }
      try { localStorage.removeItem("tempi-convite"); } catch (e) { /* navegação privada */ }
      history.replaceState(null, "", "/");
      ir(8);
    } catch (e) {
      const el = $("#erro-sair");
      el.textContent = "Não conseguimos apagar agora. Tente de novo em instantes ou escreva para stemarq.contato@gmail.com.";
      el.hidden = false;
      botao.disabled = false; botao.textContent = "Apagar meus dados";
    }
  });

  // ---------- encerrar ----------
  $("#limpar").addEventListener("click", () => { location.href = "/"; });

  // ---------- início ----------
  async function iniciar() {
    try {
      const c = await (await fetch("/api/config")).json();
      estado.sandbox = !!c.sandbox;
      estado.publico = !!c.publico;
      $("#aviso-sandbox").hidden = !estado.sandbox;
      montarPerfis(c.perfis || {});
      // no modo público quem fecha é o participante, no celular dele: não há tela para limpar
      $("#limpar").hidden = estado.publico;
      $("#pode-fechar").hidden = !estado.publico;
      $(".dica").hidden = !estado.publico;
      const s = await post("/api/sessao", { c: estado.c });
      estado.c = s.c;
      if (estado.publico) {
        try { localStorage.setItem("tempi-convite", s.c); } catch (e) { /* navegação privada */ }
        // deixa o endereço limpo e no formato novo, para recarregar sem perder o convite
        if (location.pathname !== `/c/${s.c}` || location.search) history.replaceState(null, "", `/c/${s.c}`);
      }
      if (s.consentiu && (s.bancos || []).length) {  // voltou do app do banco, ou abriu o link de novo
        aplicar(s);
        ir(4, false);
        return;
      }
      ir(0, false);
    } catch (e) {
      if (!$('.etapa[data-etapa="9"]').hidden) return;
      ir(0, false);
      erro("O servidor da página não respondeu. Rode python conectar.py de novo.");
    }
  }
  iniciar();
})();
