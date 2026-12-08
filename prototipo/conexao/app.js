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
  const ROTULO_ARQUIVO = { processando: "lendo e protegendo…", ok: "extrato enviado e protegido" };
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
      det.textContent = (b.arquivo ? ROTULO_ARQUIVO[b.estado] : ROTULO[b.estado]) || "";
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
    const ok = (s.bancos || []).filter((b) => b.estado === "ok").length;
    $("#processando").hidden = !processando;
    // sem banco ok: só o botão de conectar. Com banco ok: a pergunta, com duas respostas do mesmo peso.
    $("#acoes-conectar").hidden = ok > 0;
    $("#conectar").textContent = (s.bancos || []).length ? "Conectar outro banco" : "Conectar um banco";
    $("#outro").hidden = !ok || processando;
    $("#anexo").hidden = processando;
    // a pessoa costuma achar o outro banco redundante: quando boa parte do dinheiro vem de lá, mostra o número dela
    const faltam = s.faltam || [];
    const parte = faltam.length && s.parte_faltam >= 0.2 ? Math.round(s.parte_faltam * 100) : 0;
    const lista = faltam.length > 1 ? `${faltam.slice(0, -1).join(", ")} e ${faltam[faltam.length - 1]}` : faltam[0];
    $("#outro-titulo").textContent = parte ? (faltam.length > 1 ? "Faltam bancos importantes" : `Falta conectar ${lista}`)
      : ok >= 2 ? "Você usa mais algum banco?" : "Você usa outro banco?";
    $("#outro-nao").textContent = parte ? "Agora não" : ok >= 2 ? "Não, terminei" : "Não, só uso este";
    $("#outro-sim").textContent = parte && faltam.length === 1 ? `Conectar ${lista}` : "Sim, conectar outro banco";
    const vimos = $("#outro-vimos");
    vimos.textContent = parte
      ? `${parte}% do dinheiro que entrou nas contas que você conectou veio de outras contas suas (${lista}). ` +
        "Se a sua renda cai lá, sem conectar a previsão só vê o que você gasta, e não quanto sobra."
      : faltam.length ? `Vimos transferências vindas de ${lista}.` : "";
    vimos.hidden = !vimos.textContent;
    $("#outro-geral").hidden = !!parte;
    // quem já tem banco conectado pode sair e apagar tudo, pelo mesmo link
    $$("[data-sair]").forEach((b) => { if (b.closest('[data-etapa="4"]')) b.hidden = !(s.bancos || []).length; });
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
    let token, conectores;
    try { ({ token, conectores } = await post("/api/token", consentimento())); } catch (e) { erro(e.message); return; }
    const nomeDe = (item) => (item && item.connector && item.connector.name) || null;
    const avisados = new Set();  // o widget repete eventos do mesmo banco; o servidor só precisa do primeiro
    const w = new PluggyConnect({
      connectToken: token,
      includeSandbox: estado.sandbox,
      connectorTypes: ["PERSONAL_BANK"],
      // só bancos pelo Open Finance: a autorização é no app do banco e ninguém digita a senha do banco
      ...(Array.isArray(conectores) && conectores.length ? { connectorIds: conectores } : {}),
      products: ["ACCOUNTS", "TRANSACTIONS", "CREDIT_CARDS"],
      language: "pt",
      // a conexão é registrada assim que existe, antes de a pessoa ir para o app do banco
      onEvent: (ev) => {
        const item = ev && (ev.item || (ev.data && ev.data.item));
        if (!item || !item.id || avisados.has(item.id)) return;
        avisados.add(item.id);
        avisarItem(item, nomeDe(item));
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
  $("#outro-sim").addEventListener("click", conectar);
  $("#outro-nao").addEventListener("click", async () => {
    erro("");
    const ok = ((estado.sessao && estado.sessao.bancos) || []).filter((b) => b.estado === "ok").length;
    if (ok < 2) {  // só um banco: guarda a resposta, para a análise saber que a pessoa não tem outro
      try { aplicar(await post("/api/segundo_banco", { c: estado.c, resposta: "so_tem_um" })); }
      catch (e) { erro(e.message); return; }
    }
    ir(5);
  });

  // ---------- extrato em arquivo ----------
  function montarBancosArquivo(bancos) {
    const sel = $("#anexo-banco");
    for (const nome of [...bancos, "Outro"]) {
      const o = document.createElement("option");
      o.value = nome === "Outro" ? "__outro" : nome; o.textContent = nome;
      sel.append(o);
    }
    sel.addEventListener("change", () => { $("#anexo-outro-l").hidden = sel.value !== "__outro"; });
  }
  function erroAnexo(msg) { const e = $("#anexo-erro"); e.textContent = msg || ""; e.hidden = !msg; }
  $("#anexo-enviar").addEventListener("click", async () => {
    erroAnexo("");
    const sel = $("#anexo-banco").value;
    const banco = sel === "__outro" ? $("#anexo-outro").value.trim() : sel;
    const arq = $("#anexo-arquivo").files[0];
    if (!banco) { erroAnexo("Escolha de qual banco é o extrato."); return; }
    if (!arq) { erroAnexo("Escolha o arquivo do extrato."); return; }
    if (arq.size > 10 * 1024 * 1024) { erroAnexo("O arquivo passa de 10 MB. Envie só o extrato da conta."); return; }
    const botao = $("#anexo-enviar");
    botao.disabled = true; botao.textContent = "Lendo e protegendo…";
    try {
      await post("/api/consentimento", consentimento());  // quem não abriu o widget ainda não gravou o consentimento
      const r = await fetch("/api/extrato", {
        method: "POST", body: arq,
        headers: { "Content-Type": "application/octet-stream", "X-Convite": estado.c, "X-Banco": encodeURIComponent(banco) },
      });
      const dados = await r.json().catch(() => ({}));
      if (r.status === 403) { ir(9); return; }
      if (!r.ok) { erroAnexo(dados.erro || "Não conseguimos ler este arquivo. Tente de novo."); return; }
      aplicar(dados);
      $("#anexo").open = false;
      $("#anexo-arquivo").value = ""; $("#anexo-banco").value = ""; $("#anexo-outro").value = "";
      $("#anexo-outro-l").hidden = true;
    } catch (e) { erroAnexo(e.message); }
    finally { botao.disabled = false; botao.textContent = "Enviar extrato"; }
  });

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
      montarBancosArquivo(c.bancos_arquivo || []);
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
        const baixando = s.bancos.some((b) => b.estado === "processando");
        ir(s.segundo_banco === "so_tem_um" && !baixando ? 5 : 4, false);  // já tinha terminado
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
