// Tempi — comportamento da landing:
// O cenário fica em cenario.js (expõe window.TempiCenario com passo() e ancora()).
// 1. A história do Rafael: um gráfico fixo que muda a cada capítulo da rolagem.
// 2. Painel em camadas: a rolagem atravessa os 4 passos.
// 3. O pingo: sai do logo na abertura e salta de seção em seção, pousando no que importa em cada uma.
(function () {
  'use strict';
  var reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var raiz = document.documentElement;
  var celular = window.matchMedia('(max-width: 960px)');
  var brl = function (v) { return 'R$ ' + v.toLocaleString('pt-BR'); };

  /* ============ 1. A HISTÓRIA DO RAFAEL ============ */
  // O gráfico fica parado; cada capítulo muda o que ele mostra.
  // 0 só a parcela fixa · 1 quanto sobra · 2 onde falta · 3 aperto previsto · 4 parcela ajustada · 5 resultado
  var BASE = 600, TETO = 900, MARGEM = 0.85, ESC = 1500;
  var MESES = ['jan', 'fev', 'mar', 'abr', 'mai', 'jun', 'jul', 'ago', 'set', 'out', 'nov', 'dez'];
  var SOBRA = [1150, 980, 420, 510, 1300, 1250, 760, 380, 900, 1400, 1100, 640];

  // alivia os meses apertados e compensa nos bons, sem mudar o total
  function planoAjuste(s) {
    var soma = function (a) { return a.reduce(function (x, y) { return x + y; }, 0); };
    var p = s.map(function (v) { return Math.min(BASE, Math.floor(v * MARGEM / 10) * 10); });
    var falta = BASE * s.length - soma(p);
    var folga = s.map(function (v, i) { return p[i] < BASE ? 0 : Math.max(0, Math.min(TETO, v * MARGEM) - BASE); });
    var tf = soma(folga);
    p = p.map(function (v, i) { return v + Math.floor(falta * folga[i] / tf / 10) * 10; });
    var resto = BASE * s.length - soma(p);
    for (var i = 0; resto > 0 && i < 400; i++) {
      var k = i % s.length;
      if (folga[k] > 0 && p[k] + 10 <= Math.min(TETO, s[k] * MARGEM)) { p[k] += 10; resto -= 10; }
    }
    return p;
  }
  var TEMPI = planoAjuste(SOBRA);

  var graf = document.getElementById('graf');
  var grafSticky = document.querySelector('.graf-sticky');
  var colsEl = document.getElementById('cols');
  var caps = Array.prototype.slice.call(document.querySelectorAll('#historia .cap'));
  var cols = MESES.map(function (m, i) {
    var c = document.createElement('div');
    c.className = 'col';
    c.innerHTML = '<div class="area"><div class="sobra"></div><div class="falta"></div>' +
      '<div class="parcela"><i class="ancora"></i></div><span class="tag"></span></div>' +
      '<span class="m">' + m + '</span><span class="v"></span>';
    colsEl.appendChild(c);
    return { el: c, sobra: c.querySelector('.sobra'), falta: c.querySelector('.falta'), parcela: c.querySelector('.parcela'),
      ancora: c.querySelector('.ancora'), tag: c.querySelector('.tag'), v: c.querySelector('.v') };
  });
  var pct = function (v) { return (v / ESC * 100) + '%'; };
  var TITULOS = ['As 12 parcelas do Rafael', 'Quanto sobra para ele em cada mês', 'Parcela fixa: 3 meses em atraso',
    'A Tempi prevê os meses apertados', 'Parcela ajustada pela Tempi', 'Parcela ajustada pela Tempi'];

  var cap = -1;
  function contar(c) {
    graf.setAttribute('data-cap', c);
    document.getElementById('graf-titulo').textContent = TITULOS[c];
    var placar = document.getElementById('graf-placar');
    placar.className = 'graf-placar' + (c >= 2 && c < 4 ? ' ruim' : c >= 4 ? ' bom' : '');
    placar.textContent = c >= 2 && c < 4 ? '3 atrasos' : c === 5 ? '0 atrasos · R$ 7.200 pagos' : c === 4 ? '0 atrasos' : '';
    cols.forEach(function (o, i) {
      var s = SOBRA[i], p = c >= 4 ? TEMPI[i] : BASE, ruim = s < BASE;
      var estado = '', tag = '';
      if (c === 2 && ruim) { estado = 'ruim'; tag = 'falta\nR$ ' + (p - s); }
      else if (c === 3 && ruim) { estado = 'aviso'; tag = 'aperto'; }
      else if (c >= 4) { estado = ruim ? 'cabe' : 'ok'; tag = ruim ? 'cabe' : ''; }
      o.el.className = 'col ' + estado;
      o.sobra.style.height = c >= 1 ? pct(s) : '0%';
      o.parcela.style.bottom = pct(p);
      o.falta.style.bottom = pct(s);
      o.falta.style.height = (c === 2 || c === 3) && ruim ? pct(p - s) : '0%';
      o.tag.textContent = tag;
      o.tag.style.bottom = pct(Math.max(c >= 1 ? s : 0, p));
      o.v.textContent = 'R$ ' + p;
    });
    pingoRealvo();
  }
  function historiaPasso() {
    var linha = window.innerHeight * 0.55, c = 0;
    if (celular.matches) linha = Math.max(linha, grafSticky.getBoundingClientRect().bottom + 60);
    caps.forEach(function (el, i) { if (el.getBoundingClientRect().top < linha) c = i; });
    caps.forEach(function (el, i) { el.classList.toggle('ativo', i === c); });
    if (c !== cap) { cap = c; contar(c); }
  }
  // onde o pingo pousa em cada capítulo
  function ancoraHistoria() {
    switch (cap) {
      case 0: return document.getElementById('ancora-cap0');
      case 1: return cols[9].ancora;   // outubro, o melhor mês
      case 2: return cols[7].ancora;   // agosto, o pior
      default: return cols[2].ancora;  // março: previsto, ajustado, resolvido
    }
  }

  /* ============ 2. PAINEL EM CAMADAS ============ */
  var painel = document.getElementById('como-funciona');
  var passos = Array.prototype.slice.call(document.querySelectorAll('#passos li'));
  var camadas = Array.prototype.slice.call(document.querySelectorAll('.camada'));
  var pilha = document.getElementById('pilha');
  var passo = -1;
  var barra = document.getElementById('passos-barra');
  function painelPasso() {
    var r = painel.getBoundingClientRect();
    var prog = Math.min(1, Math.max(0, -r.top / Math.max(1, r.height - window.innerHeight)));
    barra.style.width = (prog * 100) + '%';
    var p = Math.min(3, Math.floor(prog * 4));
    if (p === passo) return;
    passo = p;
    passos.forEach(function (li, i) { li.classList.toggle('ativo', i === p); });
    // as telas já vistas ficam empilhadas por baixo (opacas: nada vaza);
    // as que ainda não chegaram esperam acima, invisíveis. No passo 04 a última fica de frente.
    var frente = p === 3;
    pilha.style.transform = frente ? 'none' : celular.matches ? 'rotateX(42deg) rotateZ(-18deg)' : 'rotateX(50deg) rotateZ(-32deg)';
    var passoZ = celular.matches ? 30 : 46;
    camadas.forEach(function (c, i) {
      var z, op;
      if (frente) { z = i === 3 ? 0 : -40; op = i === 3 ? 1 : 0; }
      else if (i <= p) { z = i * passoZ + (i === p ? 24 : 0); op = 1; }
      else { z = i * passoZ + 200; op = 0; }
      c.style.transform = 'translateZ(' + z + 'px)';
      c.style.opacity = op;
      c.classList.toggle('ativa', i === p);
    });
    pingoRealvo();
  }

  // pontos de parada da rolagem (scroll-snap): um no meio de cada passo
  var marcas = [0, 1, 2, 3].map(function () {
    var m = document.createElement('div');
    m.className = 'parada';
    m.setAttribute('aria-hidden', 'true');
    painel.appendChild(m);
    return m;
  });
  function posicionarMarcas() {
    // no celular, o texto de cada capítulo para logo abaixo do gráfico fixo
    raiz.style.setProperty('--graf-h', grafSticky.offsetHeight + 'px');
    var curso = painel.offsetHeight - window.innerHeight;
    marcas.forEach(function (m, i) { m.style.top = Math.round(curso * (i + 0.5) / 4) + 'px'; });
  }

  /* ============ 3. O PINGO ============ */
  var pingo = document.getElementById('pingo');
  var secoes = Array.prototype.slice.call(document.querySelectorAll('[data-secao]'));
  var ANCORAS = {
    hero: function () { return document.getElementById('ancora-hero'); },
    historia: ancoraHistoria,
    painel: function () { return document.querySelector('.ancora-ui[data-ancora="' + Math.max(0, passo) + '"]'); },
    cenario: function () { return window.TempiCenario ? window.TempiCenario.ancora() : null; },
    valor: function () { return document.getElementById('ancora-valor'); },
    contato: function () { return document.getElementById('ancora-contato'); },
    rodape: function () { return document.getElementById('ancora-rodape'); }
  };
  var PINGO_BASE = 28; // o elemento tem tamanho fixo; o tamanho visível vem da escala
  var P = { ativo: false, x: 0, y: 0, s: 14, el: null, salto: null, pouso: 0 };

  function secaoAtiva() {
    var meio = window.innerHeight * 0.5, achou = secoes[0];
    for (var i = 0; i < secoes.length; i++) {
      var r = secoes[i].getBoundingClientRect();
      if (r.top <= meio) achou = secoes[i];
    }
    // perto do fim da página, o rodapé assume
    if ((window.innerHeight + window.scrollY) >= document.documentElement.scrollHeight - 4) achou = secoes[secoes.length - 1];
    return achou.getAttribute('data-secao');
  }
  function alvo(el) {
    var r = el.getBoundingClientRect();
    return { x: r.left + r.width / 2, y: r.top + r.height / 2, s: Math.max(8, Math.min(28, r.width)) };
  }
  function pingoRealvo() { P.forcar = true; }
  window.tempiRealvo = pingoRealvo;  // o cenário (cenario.js) avisa quando o pingo deve mudar de alvo

  var easeIO = function (k) { return k < 0.5 ? 4 * k * k * k : 1 - Math.pow(-2 * k + 2, 3) / 2; };
  function quadro(agora) {
    if (P.ativo) {
      var el = ANCORAS[secaoAtiva()]();
      if (el && (el !== P.el || P.forcar)) {
        if (el !== P.el) P.salto = reduce ? null : { t0: agora, x: P.x, y: P.y, s: P.s, dur: 620 };
        P.el = el; P.forcar = false;
      }
      if (P.el) {
        var a = alvo(P.el), sx = 1, sy = 1;
        if (P.salto) {
          var k = Math.min(1, (agora - P.salto.t0) / P.salto.dur), e = easeIO(k);
          var dist = Math.hypot(a.x - P.salto.x, a.y - P.salto.y);
          var h = Math.min(160, dist * 0.35) + 24;
          P.x = P.salto.x + (a.x - P.salto.x) * e;
          P.y = P.salto.y + (a.y - P.salto.y) * e - h * 4 * k * (1 - k);
          P.s = P.salto.s + (a.s - P.salto.s) * e;
          if (k >= 1) { P.salto = null; P.pouso = agora; }
        } else { P.x = a.x; P.y = a.y; P.s = a.s; }
        var q = (agora - P.pouso) / 260;
        if (P.pouso && q < 1) { var w = Math.sin(Math.PI * q) * 0.28; sx = 1 + w; sy = 1 - w; }
        var esc = P.s / PINGO_BASE;
        pingo.style.transform = 'translate3d(' + (P.x - PINGO_BASE / 2) + 'px,' + (P.y - PINGO_BASE / 2) + 'px,0) scale(' + (esc * sx) + ',' + (esc * sy) + ')';
      }
    }
    requestAnimationFrame(quadro);
  }

  function ligarPingo(origem) {
    if (P.ativo) return;
    P.ativo = true;
    var el = ANCORAS.hero(), a = alvo(el);
    if (origem && !reduce) { P.x = origem.x; P.y = origem.y; P.s = origem.s; P.el = null; }
    else { P.x = a.x; P.y = a.y; P.s = a.s; P.el = el; }
    raiz.classList.add('pingo-on');
    pingo.classList.add('visivel');
  }
  window.addEventListener('tempi:intro-fim', function (e) { ligarPingo(e.detail); });
  var semIntro = reduce || raiz.classList.contains('sem-intro');
  if (semIntro) ligarPingo(null);
  else setTimeout(function () { ligarPingo(null); }, 7600); // garantia, caso a abertura não rode

  /* ============ início ============ */
  var pedido = false;
  function rolar() { pedido = false; if (window.TempiCenario) window.TempiCenario.passo(); historiaPasso(); painelPasso(); }
  function pedirRolar() { if (!pedido) { pedido = true; requestAnimationFrame(rolar); } }
  var largura = window.innerWidth;
  function redimensionar() {
    posicionarMarcas();
    // no celular, a barra de endereço some e volta: só refaz o painel quando a largura muda
    if (window.innerWidth !== largura) { largura = window.innerWidth; passo = -1; }
    pedirRolar();
  }
  window.addEventListener('scroll', pedirRolar, { passive: true });
  window.addEventListener('resize', redimensionar);
  posicionarMarcas();
  rolar();
  requestAnimationFrame(quadro);
})();
