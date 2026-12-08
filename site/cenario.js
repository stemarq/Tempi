// Cenário "o buraco que engole": um buraco anda pela cidade vista de cima, cresce com a rolagem e engole
// o que é menor que ele (boletos e cartões, depois carrinhos e carros, depois casas e lojas). No fim, fecha.
(function () {
  'use strict';
  var reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var sec = document.getElementById('cenario'), palco = document.getElementById('eng-palco');
  var campo = document.getElementById('eng-campo'), ctx = campo.getContext('2d');
  var centro = document.getElementById('eng-centro'), conta = document.getElementById('eng-conta');
  var bats = Array.prototype.slice.call(sec.querySelectorAll('.eng-bat'));
  var C = { tinta: '#17133A', ultra: '#4B2EFF', claro: '#8E7BFF', lav: '#E4E0FA', branco: '#FFFFFF', coral: '#FF6B4A' };
  var W = 0, H = 0, movel = false, objs = [], bat = -1, prog = 0, buraco = { x: 0, y: 0, r: 0 }, ativo = false;

  // ---------- as coisas da cidade (desenhadas em volta de 0,0, com tamanho s) ----------
  function rr(x, y, w, h, r) { ctx.beginPath(); ctx.roundRect ? ctx.roundRect(x, y, w, h, r) : ctx.rect(x, y, w, h); }
  var DESENHO = {
    boleto: function (s) { rr(-s * .35, -s * .5, s * .7, s, 2); ctx.fillStyle = C.branco; ctx.fill(); ctx.fillStyle = C.tinta;
      for (var i = 0; i < 5; i++) ctx.fillRect(-s * .25 + i * s * .1, s * .15, s * .05, s * .22); ctx.globalAlpha *= .35; ctx.fillRect(-s * .25, -s * .32, s * .5, s * .06); ctx.fillRect(-s * .25, -s * .18, s * .35, s * .06); },
    cartao: function (s) { rr(-s * .5, -s * .32, s, s * .64, s * .08); ctx.fillStyle = C.claro; ctx.fill(); ctx.fillStyle = C.tinta; ctx.fillRect(-s * .5, -s * .16, s, s * .12); ctx.fillStyle = C.branco; ctx.fillRect(-s * .36, s * .08, s * .22, s * .1); },
    moeda: function (s) { ctx.beginPath(); ctx.arc(0, 0, s * .5, 0, 6.283); ctx.fillStyle = C.claro; ctx.fill(); ctx.beginPath(); ctx.arc(0, 0, s * .32, 0, 6.283); ctx.fillStyle = C.lav; ctx.fill(); },
    carrinho: function (s) { ctx.strokeStyle = C.tinta; ctx.lineWidth = Math.max(1.5, s * .07); ctx.lineJoin = 'round';
      ctx.beginPath(); ctx.moveTo(-s * .5, -s * .35); ctx.lineTo(-s * .3, -s * .35); ctx.lineTo(-s * .15, s * .15); ctx.lineTo(s * .4, s * .15); ctx.lineTo(s * .5, -s * .22); ctx.lineTo(-s * .26, -s * .22); ctx.stroke();
      ctx.fillStyle = C.tinta; ctx.beginPath(); ctx.arc(-s * .08, s * .32, s * .08, 0, 6.283); ctx.arc(s * .32, s * .32, s * .08, 0, 6.283); ctx.fill(); },
    moto: function (s) { ctx.strokeStyle = C.tinta; ctx.lineWidth = Math.max(1.5, s * .07); ctx.beginPath(); ctx.arc(-s * .3, s * .15, s * .18, 0, 6.283); ctx.moveTo(s * .48, s * .15); ctx.arc(s * .3, s * .15, s * .18, 0, 6.283); ctx.stroke();
      ctx.fillStyle = C.ultra; rr(-s * .2, -s * .18, s * .45, s * .2, s * .06); ctx.fill(); ctx.fillStyle = C.tinta; ctx.fillRect(s * .18, -s * .36, s * .06, s * .22); },
    carro: function (s) { rr(-s * .5, -s * .28, s, s * .56, s * .14); ctx.fillStyle = C.ultra; ctx.fill(); ctx.fillStyle = 'rgba(255,255,255,.75)'; rr(-s * .22, -s * .2, s * .16, s * .4, s * .04); ctx.fill(); rr(s * .14, -s * .2, s * .14, s * .4, s * .04); ctx.fill(); },
    geladeira: function (s) { rr(-s * .3, -s * .5, s * .6, s, s * .08); ctx.fillStyle = C.branco; ctx.fill(); ctx.strokeStyle = C.tinta; ctx.lineWidth = Math.max(1, s * .04); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(-s * .3, -s * .12); ctx.lineTo(s * .3, -s * .12); ctx.stroke(); ctx.fillStyle = C.tinta; ctx.fillRect(s * .16, -s * .4, s * .05, s * .18); ctx.fillRect(s * .16, -s * .02, s * .05, s * .24); },
    casa: function (s) { ctx.fillStyle = C.claro; ctx.fillRect(-s * .42, -s * .1, s * .84, s * .58); ctx.fillStyle = C.ultra; ctx.beginPath(); ctx.moveTo(-s * .52, -s * .06); ctx.lineTo(0, -s * .5); ctx.lineTo(s * .52, -s * .06); ctx.fill();
      ctx.fillStyle = C.branco; ctx.fillRect(-s * .1, s * .14, s * .2, s * .34); ctx.fillRect(-s * .32, s * .04, s * .14, s * .14); ctx.fillRect(s * .18, s * .04, s * .14, s * .14); },
    loja: function (s) { ctx.fillStyle = C.branco; ctx.fillRect(-s * .5, -s * .2, s, s * .7); ctx.strokeStyle = C.tinta; ctx.lineWidth = Math.max(1, s * .03); ctx.strokeRect(-s * .5, -s * .2, s, s * .7);
      for (var i = 0; i < 6; i++) { ctx.fillStyle = i % 2 ? C.branco : C.ultra; ctx.fillRect(-s * .5 + i * s / 6, -s * .42, s / 6, s * .22); }
      ctx.fillStyle = C.lav; ctx.fillRect(-s * .38, -s * .06, s * .42, s * .3); ctx.fillStyle = C.tinta; ctx.fillRect(s * .14, 0, s * .22, s * .5); }
  };
  // tamanho → o buraco só engole o que é menor que ele
  var TIPOS = [['boleto', 18, 22], ['cartao', 20, 24], ['moeda', 16, 20], ['carrinho', 30, 36], ['moto', 34, 40], ['geladeira', 34, 40], ['carro', 40, 48], ['casa', 60, 74], ['loja', 66, 80]];
  var PESOS = [14, 14, 12, 10, 8, 7, 9, 6, 5];

  function semear() {
    // no celular a barra de endereço some e volta e dispara resize; o palco (100svh) não muda, então não há o que refazer
    if (palco.clientWidth === W && palco.clientHeight === H) return;
    var dpr = Math.min(2, window.devicePixelRatio || 1);
    W = palco.clientWidth; H = palco.clientHeight; movel = W < 760;
    desenhado = -1;
    campo.width = W * dpr; campo.height = H * dpr; ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    objs = [];
    var semente = 3, rnd = function () { semente = (semente * 16807) % 2147483647; return semente / 2147483647; };
    var soma = PESOS.reduce(function (a, b) { return a + b; }, 0);
    var passo = movel ? 58 : 76, esc = movel ? .75 : 1;
    for (var y = passo * .6; y < H + passo; y += passo) {
      for (var x = passo * .5; x < W + passo; x += passo) {
        // menos coisas onde fica o texto (esquerda no computador, topo no celular): o visual respira
        var naTexto = movel ? y < H * .42 : x < W * .44;
        if (rnd() < (naTexto ? .8 : .42)) continue;
        var u = rnd() * soma, k = 0; while (u > PESOS[k]) { u -= PESOS[k]; k++; }
        var t = TIPOS[k], s = (t[1] + rnd() * (t[2] - t[1])) * esc;
        objs.push({ tipo: t[0], s: s, x: x + (rnd() - .5) * passo * .5, y: y + (rnd() - .5) * passo * .5, rot: (rnd() - .5) * .5, t: 0 });
      }
    }
  }
  // o buraco passeia pela parte livre da tela e cresce
  var ease = function (k) { return k * k * (3 - 2 * k); };
  function posBuraco(p) {
    var cx = movel ? .5 : .7, cy = movel ? .74 : .55;
    var ax = movel ? .2 : .14, ay = movel ? .08 : .16;
    var x = W * (cx + ax * Math.sin(p * 7.5)), y = H * (cy + ay * Math.sin(p * 5.2 + 1));
    var medio = (movel ? .4 : .32) * Math.min(W, H) + 40, raio;
    if (p < .12) raio = 6 + (p / .12) * 14;
    else if (p < .58) raio = 20 + Math.pow((p - .12) / .46, 1.3) * (medio - 20);
    else if (p < .74) {
      // engole a tela inteira: cresce até passar do canto mais distante
      var k = ease(Math.min(1, (p - .58) / .12));
      var longe = Math.max(Math.hypot(x, y), Math.hypot(W - x, y), Math.hypot(x, H - y), Math.hypot(W - x, H - y)) + 60;
      raio = medio + (longe - medio) * k;
    } else if (p < .86) {
      var x1 = W * (cx + ax * Math.sin(.74 * 7.5)), y1 = H * (cy + ay * Math.sin(.74 * 5.2 + 1));
      var longe1 = Math.max(Math.hypot(x1, y1), Math.hypot(W - x1, y1), Math.hypot(x1, H - y1), Math.hypot(W - x1, H - y1)) + 60;
      x = x1; y = y1;  // parado enquanto fecha
      raio = longe1 * (1 - ease((p - .74) / .12));
    } else raio = 0;
    return { x: x, y: y, r: Math.max(0, raio) };
  }
  // só desenha quando algo muda: a rolagem andou ou ainda há coisas caindo/voltando
  var desenhado = -1, mexendo = true;
  function quadro() {
    if (!ativo) return;
    if (prog === desenhado && !mexendo) { requestAnimationFrame(quadro); return; }
    desenhado = prog; mexendo = false;
    buraco = posBuraco(prog);
    ctx.clearRect(0, 0, W, H);
    // quarteirões ao fundo
    ctx.fillStyle = 'rgba(255,255,255,.55)';
    var q = movel ? 116 : 152;
    for (var by = -20; by < H; by += q) for (var bx = -20; bx < W; bx += q) { rr(bx + 10, by + 10, q - 20, q - 20, 14); ctx.fill(); }
    // o buraco
    if (buraco.r > .5) {
      var g = ctx.createRadialGradient(buraco.x, buraco.y, buraco.r * .2, buraco.x, buraco.y, buraco.r);
      g.addColorStop(0, '#05040F'); g.addColorStop(1, C.tinta);
      ctx.beginPath(); ctx.arc(buraco.x, buraco.y, buraco.r, 0, 6.283); ctx.fillStyle = g; ctx.fill();
      ctx.lineWidth = Math.max(2, buraco.r * .05); ctx.strokeStyle = C.coral; ctx.stroke();
    }
    // as coisas: as que cabem no buraco e estão perto caem; se a rolagem volta, elas voltam
    objs.forEach(function (o) {
      var d = Math.hypot(o.x - buraco.x, o.y - buraco.y);
      var cai = buraco.r > o.s * .62 && d < buraco.r + o.s * .25;
      var alvo = cai ? 1 : 0;
      o.t += reduce ? (alvo - o.t) : (alvo - o.t) * (alvo ? .09 : .14);
      if (Math.abs(alvo - o.t) > .002) mexendo = true; else o.t = alvo;
      if (o.t > .995) return;
      var e = ease(Math.min(1, o.t));
      var x = o.x + (buraco.x - o.x) * e, y = o.y + (buraco.y - o.y) * e, esc = 1 - e;
      ctx.save(); ctx.translate(x, y); ctx.rotate(o.rot + e * 3.2); ctx.scale(esc, esc); ctx.globalAlpha = 1 - e * .3;
      // sombra leve
      ctx.save(); ctx.globalAlpha *= .12; ctx.fillStyle = C.tinta; ctx.beginPath(); ctx.ellipse(2, o.s * .45, o.s * .45, o.s * .12, 0, 0, 6.283); ctx.fill(); ctx.restore();
      DESENHO[o.tipo](o.s);
      ctx.restore();
    });
    centro.style.transform = 'translate(' + buraco.x + 'px,' + buraco.y + 'px)';
    var tx = movel ? W * .5 : W * .26, ty = movel ? H * .28 : H * .5;
    palco.classList.toggle('escuro', buraco.r > Math.hypot(buraco.x - tx, buraco.y - ty) + (movel ? 160 : 300));
    requestAnimationFrame(quadro);
  }
  function passoRolagem() {
    var r = sec.getBoundingClientRect();
    var dentro = r.bottom > 0 && r.top < window.innerHeight;
    if (dentro && !ativo) { ativo = true; requestAnimationFrame(quadro); }
    if (!dentro) ativo = false;
    prog = Math.min(0.9999, Math.max(0, -r.top / Math.max(1, r.height - window.innerHeight)));
    var limites = [0, .12, .4, .58, .74, .88], b = 0;
    limites.forEach(function (l, i) { if (prog >= l) b = i; });
    if (b !== bat) { bat = b; bats.forEach(function (el, i) { el.classList.toggle('ativo', i === b); }); if (window.tempiRealvo) window.tempiRealvo(); }
    if (b === 1) {
      var k = Math.min(1, (prog - .12) / (.4 - .12) / .85);
      conta.textContent = 'R$ ' + (597.4 * k).toLocaleString('pt-BR', { minimumFractionDigits: 1, maximumFractionDigits: 1 }) + ' bi';
    }
  }
  function ancora() {
    if (bat === 4) return centro;  // a Tempi no lugar do buraco
    return document.getElementById(bat >= 5 ? 'ancora-cenario' : 'ancora-en' + Math.max(0, bat));
  }
  /* ---------- rolagem automática ----------
     Dentro do cenário, quando a rolagem para entre duas falas, a página desliza sozinha até a próxima,
     no sentido em que a pessoa rolava. Qualquer toque, roda do mouse ou tecla interrompe na hora.
     Paradas em fração do percurso, cada uma onde a cena daquela fala já está completa. */
  var PARADAS = [0, .36, .49, .68, .85, .95];
  var auto = null, dedo = false, espera = 0, repouso = window.scrollY;
  function inicioSec() { return sec.getBoundingClientRect().top + window.scrollY; }
  function curso() { return Math.max(1, sec.offsetHeight - window.innerHeight); }
  var suave = function (k) { return k < .5 ? 4 * k * k * k : 1 - Math.pow(-2 * k + 2, 3) / 2; };
  function deslizar(destino) {
    var y0 = window.scrollY, dist = destino - y0, t0 = null;
    var dur = Math.min(1500, Math.max(700, Math.abs(dist) * .55));
    auto = { destino: destino };
    var este = auto;
    function passo(agora) {
      if (auto !== este) return;  // interrompido
      if (t0 === null) t0 = agora;
      var k = Math.min(1, (agora - t0) / dur);
      window.scrollTo({ top: y0 + dist * suave(k), behavior: 'instant' });
      if (k < 1) requestAnimationFrame(passo);
      else { auto = null; repouso = window.scrollY; }
    }
    requestAnimationFrame(passo);
  }
  function parar() { if (auto) { auto = null; repouso = window.scrollY; } }
  function assentou() {
    if (auto || dedo || reduce) return;
    var y = window.scrollY, ini = inicioSec(), c = curso();
    var p = (y - ini) / c, pAntes = (repouso - ini) / c;
    var ultimo = PARADAS[PARADAS.length - 1];
    var dir = y > repouso + 4 ? 1 : y < repouso - 4 ? -1 : 0;
    repouso = y;
    if (!dir || p < 0 || p > ultimo + .002) return;  // fora do cenário: rolagem livre
    // nunca puxa contra o sentido da rolagem. Quem acabou de entrar por cima fica na primeira fala.
    if (dir > 0 && pAntes < 0 && p < .12) return;
    var alvo = null;
    if (dir > 0) { for (var i = 0; i < PARADAS.length; i++) if (PARADAS[i] > p + .003) { alvo = PARADAS[i]; break; } }
    else { for (var j = PARADAS.length - 1; j >= 0; j--) if (PARADAS[j] < p - .003) { alvo = PARADAS[j]; break; } }
    if (alvo === null) return;
    var destino = Math.round(ini + alvo * c);
    if (Math.abs(destino - y) > 3) deslizar(destino);
  }
  function aoRolar() {
    if (auto) return;
    clearTimeout(espera);
    espera = setTimeout(assentou, 160);
  }
  window.addEventListener('scroll', aoRolar, { passive: true });
  window.addEventListener('touchstart', function () { dedo = true; parar(); clearTimeout(espera); }, { passive: true });
  window.addEventListener('touchend', function () { dedo = false; aoRolar(); }, { passive: true });
  window.addEventListener('touchcancel', function () { dedo = false; aoRolar(); }, { passive: true });
  ['wheel', 'mousedown', 'keydown'].forEach(function (ev) { window.addEventListener(ev, parar, { passive: true }); });

  semear();
  window.addEventListener('resize', function () { semear(); passoRolagem(); });
  window.TempiCenario = { passo: passoRolagem, ancora: ancora };
})();
