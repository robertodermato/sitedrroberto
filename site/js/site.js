/* Tema, menu do celular, mapa, avisos de data especial e avaliações. Nenhum texto de tela mora aqui: tudo é lido do HTML. */
(function () {
  'use strict';
  var raiz = document.documentElement;
  function um(seletor, dentro) { return (dentro || document).querySelector(seletor); }

  /* ---------- Tema: vale a escolha da pessoa; sem escolha, acompanha o sistema ---------- */
  function temaEscolhido() {
    try { return localStorage.getItem('tema'); } catch (e) { return null; }
  }
  um('[data-tema-botao]').addEventListener('click', function () {
    var novo = raiz.getAttribute('data-tema') === 'escuro' ? 'claro' : 'escuro';
    raiz.setAttribute('data-tema', novo);
    try { localStorage.setItem('tema', novo); } catch (e) {}
  });
  var sistema = matchMedia('(prefers-color-scheme: dark)');
  if (sistema.addEventListener) {
    sistema.addEventListener('change', function (e) {
      if (!temaEscolhido()) raiz.setAttribute('data-tema', e.matches ? 'escuro' : 'claro');
    });
  }

  /* ---------- Menu do celular ---------- */
  var abre = um('.abre-menu');
  var menu = um('#menu');
  if (!menu) return; /* a política de privacidade só tem o tema: o resto é da página principal */
  function mostrarMenu(aberto) {
    abre.setAttribute('aria-expanded', String(aberto));
    menu.classList.toggle('aberto', aberto);
  }
  abre.addEventListener('click', function () {
    mostrarMenu(abre.getAttribute('aria-expanded') !== 'true');
  });
  menu.addEventListener('click', function (e) {
    if (e.target.closest('a')) mostrarMenu(false);
  });
  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape' && abre.getAttribute('aria-expanded') === 'true') {
      mostrarMenu(false);
      abre.focus();
    }
  });

  /* ---------- Mapa: só é pedido ao Google depois do clique ---------- */
  var verMapa = um('[data-ver-mapa]');
  verMapa.addEventListener('click', function () {
    var mapa = um('#mapa');
    var quadro = document.createElement('iframe');
    quadro.src = mapa.getAttribute('data-endereco');
    quadro.title = mapa.getAttribute('data-titulo');
    quadro.referrerPolicy = 'no-referrer-when-downgrade';
    mapa.appendChild(quadro);
    mapa.hidden = false;
    verMapa.hidden = true;
    quadro.focus();
  });

  /* ---------- Avisos de data especial, acima da tabela de horário ---------- */
  var idioma = raiz.lang;
  var UM_DIA = 24 * 60 * 60 * 1000;
  var AVISAR_ANTES = 15 * UM_DIA;
  var MAXIMO_DE_AVISOS = 3;
  var HORA = /^([01]\d|2[0-3]):[0-5]\d$/;

  /* "2027-02-02" em milissegundos, para comparar dias. NaN se a data não existe: nenhuma comparação com NaN passa. */
  function contar(texto) {
    var data = new Date(texto + 'T00:00:00Z');
    return !isNaN(data) && data.toISOString().slice(0, 10) === texto ? +data : NaN;
  }
  /* 02/02 em português, February 2 em inglês. O espaço não quebra a linha. */
  function escreverDia(texto) {
    var formato = idioma === 'en' ? { month: 'long', day: 'numeric' } : { day: '2-digit', month: '2-digit' };
    formato.timeZone = 'UTC';
    return new Intl.DateTimeFormat(idioma, formato).format(contar(texto)).replace(' ', '\u00a0');
  }
  /* "08:45" como na tabela da página: 8h45 em português, 8:45 am em inglês. */
  function escreverHora(texto) {
    var horas = +texto.slice(0, 2);
    var minutos = texto.slice(3) === '00' ? '' : texto.slice(3);
    if (idioma !== 'en') return horas + 'h' + minutos;
    return (horas % 12 || 12) + (minutos && ':' + minutos) + '\u00a0' + (horas < 12 ? 'am' : 'pm');
  }
  function escreverAviso(caixa, h) {
    var umDia = h.de === h.ate;
    var trocado = !h.fechado;
    if (trocado && !(umDia && HORA.test(h.abre) && HORA.test(h.fecha))) return '';
    var frase = caixa.getAttribute(trocado ? 'data-horario' : umDia ? 'data-dia' : 'data-periodo')
      .replace('{de}', escreverDia(h.de)).replace('{ate}', escreverDia(h.ate));
    return trocado ? frase.replace('{abre}', escreverHora(h.abre)).replace('{fecha}', escreverHora(h.fecha)) : frase;
  }

  function mostrarAvisos(dados) {
    var caixa = um('[data-avisos]');
    /* O dia de hoje em Porto Alegre, qualquer que seja o fuso do visitante. "sv" escreve 2027-02-02. */
    var hoje = contar(new Date().toLocaleDateString('sv', { timeZone: 'America/Sao_Paulo' }));
    var frases = dados.horarios.filter(function (h) {
      return h && contar(h.de) <= contar(h.ate) && contar(h.de) - hoje <= AVISAR_ANTES && hoje <= contar(h.ate);
    }).sort(function (a, b) {
      return contar(a.de) - contar(b.de);
    }).map(function (h) { return escreverAviso(caixa, h); }).filter(Boolean).slice(0, MAXIMO_DE_AVISOS);
    frases.forEach(function (frase) {
      caixa.appendChild(document.createElement('p')).textContent = frase;
    });
    caixa.hidden = !frases.length;
  }

  /* ---------- Avaliações ---------- */
  var MAXIMO = 6;
  var VALIDADE = 30 * UM_DIA; /* prazo do Google: 30 dias */
  var lista = um('[data-avaliacoes]');
  var cartoes = um('[data-cartoes]'); /* a página em inglês não tem cartões: só a média e o total */

  function lerData(texto) {
    var p = /^(\d{4})-(\d{2})-(\d{2})/.exec(texto);
    return p ? new Date(+p[1], p[2] - 1, +p[3]) : null;
  }
  function serve(a) {
    return a && typeof a.autor === 'string' && a.autor.trim() &&
      typeof a.texto === 'string' && a.texto.trim() &&
      a.nota >= 1 && a.nota <= 5 && lerData(a.data);
  }

  function montar(a) {
    var cartao = document.importNode(um('#modelo-avaliacao').content, true).firstElementChild;
    var estrelas = um('[data-estrelas]', cartao);
    var nota = Math.round(a.nota);
    estrelas.setAttribute('aria-label', estrelas.getAttribute('data-estrelas').replace('{n}', nota));
    [].forEach.call(estrelas.children, function (e, i) { e.classList.toggle('vazia', i >= nota); });
    /* textContent: o que vem do arquivo entra como texto, nunca como HTML */
    um('[data-texto]', cartao).textContent = a.texto;
    um('[data-autor]', cartao).textContent = a.autor;
    var data = um('[data-data]', cartao);
    data.dateTime = a.data.slice(0, 10);
    data.textContent = new Intl.DateTimeFormat(idioma, { day: 'numeric', month: 'long', year: 'numeric' }).format(lerData(a.data));
    if (/^https:\/\//.test(a.link)) um('[data-link]', cartao).href = a.link;
    um('[data-ler-mais]', cartao).addEventListener('click', function (e) {
      var aberto = cartao.classList.toggle('inteiro');
      e.currentTarget.setAttribute('aria-expanded', String(aberto));
    });
    return cartao;
  }

  /* "Ler mais" só aparece no cartão em que o texto não coube.
     Compara a altura do texto cortado com a do texto inteiro: o Safari não informa a parte cortada em scrollHeight. */
  function conferirCortes() {
    [].forEach.call(cartoes.children, function (cartao) {
      if (cartao.classList.contains('inteiro')) return;
      var texto = um('[data-texto]', cartao);
      var cortado = texto.clientHeight;
      if (!cortado) return; /* cartão ainda guardado pelo "Mostrar mais" */
      cartao.classList.add('inteiro');
      var inteiro = texto.clientHeight;
      cartao.classList.remove('inteiro');
      um('[data-ler-mais]', cartao).hidden = inteiro <= cortado + 2;
    });
  }

  function mostrarNota(dados) {
    um('[data-media]').textContent = dados.media.toLocaleString(idioma, { minimumFractionDigits: 1, maximumFractionDigits: 1 });
    um('[data-total]').textContent = dados.total.toLocaleString(idioma);
    um('[data-nota-geral]').hidden = false;
  }

  function mostrarAvaliacoes(dados) {
    var idade = Date.now() - Date.parse(dados.gerado_em);
    if (!(idade <= VALIDADE)) return;
    if (typeof dados.media !== 'number' || typeof dados.total !== 'number') return;
    if (!cartoes) { mostrarNota(dados); return; }
    var boas = dados.avaliacoes.filter(serve).sort(function (a, b) {
      return lerData(b.data) - lerData(a.data);
    }).slice(0, MAXIMO);
    if (!boas.length) return;

    boas.map(montar).forEach(function (c) { cartoes.appendChild(c); });
    mostrarNota(dados);
    lista.hidden = false;

    var mais = um('[data-mostrar-mais]');
    mais.hidden = boas.length <= 3;
    mais.addEventListener('click', function () {
      cartoes.classList.add('todos');
      mais.hidden = true;
      conferirCortes();
      var quarto = cartoes.children[3];
      quarto.tabIndex = -1;
      quarto.focus();
    });

    conferirCortes();
    window.addEventListener('resize', conferirCortes);
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(conferirCortes);
  }

  /* ---------- O arquivo do serviço: os avisos e as avaliações não dependem um do outro ---------- */
  var arquivo = fetch(lista.getAttribute('data-avaliacoes'), { cache: 'no-cache' })
    .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); });
  arquivo.then(mostrarAvisos).catch(function () { /* sem avisos: fica só a tabela de horário */ });
  arquivo.then(mostrarAvaliacoes).catch(function () { /* sem avaliações: ficam o texto e os dois botões do Google */ });
})();
