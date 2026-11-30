// Abertura da Tempi (2D, SVG): o logotipo se desenha traço a traço; o pingo cai, quica e pousa no "i".
// No fim, a posição do pingo na tela vai para o app.js, que faz o pingo saltar do logo para o título.
(function () {
  'use strict';
  var intro = document.getElementById('intro');
  if (!intro) return;
  var raiz = document.documentElement;
  var reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  if (reduce || raiz.classList.contains('sem-intro')) { intro.remove(); return; }

  var tracos = Array.prototype.slice.call(intro.querySelectorAll('.traco'));
  var pingo = intro.querySelector('.intro-pingo');
  tracos.forEach(function (t) {
    t._L = t.getTotalLength();
    t.style.strokeDasharray = t._L + ' ' + t._L;
    t.style.strokeDashoffset = t._L;
  });

  // roteiro, em segundos
  var TRACO_INI = 0.15, TRACO_PASSO = 0.1, TRACO_DUR = 0.6;
  var QUEDA_INI = 1.25, QUEDA_DUR = 1.0, ALTURA = 190;
  var FIM = 2.7;

  var clamp01 = function (x) { return Math.min(1, Math.max(0, x)); };
  var easeOut = function (x) { return 1 - Math.pow(1 - x, 3); };
  var quique = function (x) { // easeOutBounce
    var n = 7.5625, d = 2.75;
    if (x < 1 / d) return n * x * x;
    if (x < 2 / d) return n * (x -= 1.5 / d) * x + 0.75;
    if (x < 2.5 / d) return n * (x -= 2.25 / d) * x + 0.9375;
    return n * (x -= 2.625 / d) * x + 0.984375;
  };
  // momentos em que o pingo toca o "i" (em fração da queda), para o achatamento
  var TOQUES = [1 / 2.75, 2 / 2.75, 2.5 / 2.75, 1];

  var acabou = false, t0 = null;
  function terminar() {
    if (acabou) return;
    acabou = true;
    try { sessionStorage.setItem('tempi-intro', '1'); } catch (e) { /* sem storage: tudo bem */ }
    pingo.setAttribute('cy', 14); pingo.setAttribute('rx', 10); pingo.setAttribute('ry', 10);
    var r = pingo.getBoundingClientRect();
    window.dispatchEvent(new CustomEvent('tempi:intro-fim', { detail: { x: r.left + r.width / 2, y: r.top + r.height / 2, s: r.width } }));
    intro.classList.add('fim');
    setTimeout(function () { intro.remove(); }, 800);
  }
  document.getElementById('intro-skip').addEventListener('click', terminar);

  function quadro(agora) {
    if (acabou) return;
    if (t0 === null) t0 = agora;
    var t = (agora - t0) / 1000;

    tracos.forEach(function (tr, i) {
      var k = easeOut(clamp01((t - TRACO_INI - i * TRACO_PASSO) / TRACO_DUR));
      tr.style.strokeDashoffset = tr._L * (1 - k);
    });

    var kQ = clamp01((t - QUEDA_INI) / QUEDA_DUR);
    var y = 14 - ALTURA * (1 - quique(kQ));
    // achata um pouco a cada toque no "i"
    var amasso = 0;
    TOQUES.forEach(function (q, j) {
      var d = Math.abs(kQ - q);
      if (d < 0.045) amasso = Math.max(amasso, (1 - d / 0.045) * (0.32 - j * 0.07));
    });
    pingo.setAttribute('cy', y + amasso * 10);
    pingo.setAttribute('rx', 10 * (1 + amasso));
    pingo.setAttribute('ry', 10 * (1 - amasso));
    pingo.style.opacity = t >= QUEDA_INI ? 1 : 0;

    if (t >= FIM) { terminar(); return; }
    requestAnimationFrame(quadro);
  }
  requestAnimationFrame(quadro);
})();
