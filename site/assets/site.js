/* Tesseract website · behaviour. Plain script, no dependencies.
   - the opening: the name and what it is from the first frame; below them the 「豁然」 mark at the
     scale of the page, and out of its opening the app itself, widening to its full size as the
     page is read (scroll-linked, smoothed, finished once it lands);
   - the pictures: the app's own pages in the visitor's language (assets/shots);
   - falling back: two stills of the fallback order and a switch for Vanguard, played once when
     first seen, then the visitor's own;
   - the nine languages: the markup is Chinese, every other language comes from i18n.js; the
     letter in the languages section can be read in any of them;
   - the latest release: asked of GitHub once; the page keeps the release it was built with when
     the answer does not come, is not newer, or looks wrong.
   Nothing loops while the page is still (DESIGN §7 rule 7). */
(function () {
  'use strict';

  var doc = document;
  var root = doc.documentElement;
  var I18N = window.TESSERACT_I18N || { languages: [{ code: 'zh-CN', name: '简体中文', short: '中文' }], strings: {} };
  var REPO = 'definitlynotme/Tesseract';
  var STORE = 'tesseract.site.lang';
  var reduceMQ = window.matchMedia ? window.matchMedia('(prefers-reduced-motion: reduce)') : null;
  var reduced = function () { return !!(reduceMQ && reduceMQ.matches); };
  var $ = function (sel, el) { return (el || doc).querySelector(sel); };
  var $$ = function (sel, el) { return Array.prototype.slice.call((el || doc).querySelectorAll(sel)); };
  var clamp = function (v, a, b) { return Math.min(b, Math.max(a, v)); };
  var seg = function (p, a, b) { return clamp((p - a) / (b - a), 0, 1); };
  var easeInOut = function (x) { return x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2; };
  var now = function () { return (window.performance && performance.now) ? performance.now() : Date.now(); };

  if (reduced()) root.classList.add('still');

  // ---- language ------------------------------------------------------------------------------
  var CODES = I18N.languages.map(function (l) { return l.code; });
  var lang = CODES.indexOf(root.getAttribute('data-lang')) >= 0 ? root.getAttribute('data-lang') : 'zh-CN';
  var markup = {};   // the Chinese the markup was written in, by key
  $$('[data-i]').forEach(function (el) {
    var k = el.getAttribute('data-i');
    if (!(k in markup)) markup[k] = el.textContent;
  });
  function word(key) {
    var table = I18N.strings[lang] || {};
    if (typeof table[key] === 'string') return table[key];
    var zh = I18N.strings['zh-CN'] || {};
    return typeof zh[key] === 'string' ? zh[key] : (markup[key] || '');
  }
  var langButton = $('[data-lang-button]');
  var langMenu = $('[data-lang-menu]');
  var onLang = [];
  function applyLang(next) {
    lang = CODES.indexOf(next) >= 0 ? next : 'zh-CN';
    root.lang = lang;
    root.setAttribute('data-lang', lang);
    $$('[data-i]').forEach(function (el) { el.textContent = word(el.getAttribute('data-i')); });
    $$('[data-i-content]').forEach(function (el) { el.setAttribute('content', word(el.getAttribute('data-i-content'))); });
    $$('[data-i-aria-label]').forEach(function (el) { el.setAttribute('aria-label', word(el.getAttribute('data-i-aria-label'))); });
    doc.title = word('meta.title');
    var meta = I18N.languages[CODES.indexOf(lang)];
    var cur = $('[data-lang-current]');
    if (cur && meta) { cur.textContent = meta.short; cur.setAttribute('lang', meta.code); }
    $$('.lang-o', langMenu).forEach(function (o) { o.setAttribute('aria-selected', o.getAttribute('data-code') === lang ? 'true' : 'false'); });
    $$('[data-i-alt]').forEach(function (el) { el.setAttribute('alt', word(el.getAttribute('data-i-alt'))); });
    renderShots();
    renderDates();
    renderSizes();
    onLang.forEach(function (fn) { fn(); });
    root.classList.remove('lx');
  }

  // the menu: a listbox of the nine names, each in its own language
  if (langButton && langMenu) {
    I18N.languages.forEach(function (l) {
      var li = doc.createElement('li');
      li.className = 'lang-o';
      li.setAttribute('role', 'option');
      li.setAttribute('lang', l.code);
      li.setAttribute('data-code', l.code);
      li.id = 'lang-' + l.code;
      li.textContent = l.name;
      langMenu.appendChild(li);
    });
    var opts = $$('.lang-o', langMenu);
    var hl = -1;
    var highlight = function (i) {
      hl = (i + opts.length) % opts.length;
      opts.forEach(function (o, j) { o.classList.toggle('is-hl', j === hl); });
      langMenu.setAttribute('aria-activedescendant', opts[hl].id);
    };
    var isOpen = function () { return !langMenu.hidden; };
    var openMenu = function () {
      langMenu.hidden = false;
      langMenu.classList.remove('is-in');
      void langMenu.offsetWidth;
      langMenu.classList.add('is-in');
      langButton.setAttribute('aria-expanded', 'true');
      highlight(Math.max(0, CODES.indexOf(lang)));
      langMenu.focus({ preventScroll: true });
    };
    var closeMenu = function (refocus) {
      if (!isOpen()) return;
      langMenu.hidden = true;
      langButton.setAttribute('aria-expanded', 'false');
      if (refocus) langButton.focus({ preventScroll: true });
    };
    var choose = function (code) {
      try { localStorage.setItem(STORE, code); } catch (e) { /* a private window keeps the choice for this page only */ }
      closeMenu(true);
      if (code !== lang) applyLang(code);
    };
    langButton.addEventListener('click', function () { if (isOpen()) closeMenu(true); else openMenu(); });
    langButton.addEventListener('keydown', function (e) {
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); openMenu(); }
    });
    langMenu.addEventListener('keydown', function (e) {
      if (e.key === 'ArrowDown') { e.preventDefault(); highlight(hl + 1); }
      else if (e.key === 'ArrowUp') { e.preventDefault(); highlight(hl - 1); }
      else if (e.key === 'Home') { e.preventDefault(); highlight(0); }
      else if (e.key === 'End') { e.preventDefault(); highlight(opts.length - 1); }
      else if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); choose(opts[hl].getAttribute('data-code')); }
      else if (e.key === 'Escape' || e.key === 'Tab') { if (e.key === 'Escape') e.preventDefault(); closeMenu(e.key === 'Escape'); }
    });
    langMenu.addEventListener('mousemove', function (e) {
      var o = e.target.closest && e.target.closest('.lang-o');
      if (o) highlight(opts.indexOf(o));
    });
    langMenu.addEventListener('click', function (e) {
      var o = e.target.closest && e.target.closest('.lang-o');
      if (o) choose(o.getAttribute('data-code'));
    });
    doc.addEventListener('pointerdown', function (e) {
      if (isOpen() && !e.target.closest('[data-lang]')) closeMenu(false);
    });
  }

  // ---- the pictures of the app ---------------------------------------------------------------
  // Each is cut from the app's own pages in each of its languages (assets/shots/<language>/);
  // shots.js gives their pixel sizes, so a picture holds its place before it arrives.
  var SHOTS = window.TESSERACT_SHOTS || {};
  function shotSrc(l, name) { return 'assets/shots/' + l + '/' + name + '.webp'; }
  function setShot(img, l) {
    var name = img.getAttribute('data-shot');
    var size = SHOTS[l] && SHOTS[l][name];
    if (size) { img.setAttribute('width', size[0]); img.setAttribute('height', size[1]); }
    var src = shotSrc(l, name);
    if (img.getAttribute('src') !== src) img.setAttribute('src', src);
  }
  function renderShots() {
    $$('img[data-shot]:not([data-own])').forEach(function (img) { setShot(img, lang); });
    scaleGroups.forEach(fitGroup);
  }
  // pictures that stand side by side show the app at one scale: the one that fits its frame
  // least decides, and the others are drawn at the same ratio of their 2x pixels
  var scaleGroups = $$('[data-scale-group]');
  function fitGroup(g) {
    var imgs = $$('img[data-shot]', g);
    var k = Infinity;
    imgs.forEach(function (img) {
      var room = img.parentElement.clientWidth;
      var natural = Number(img.getAttribute('width')) / 2;
      if (room > 0 && natural > 0) k = Math.min(k, room / natural);
    });
    if (!isFinite(k)) return;
    imgs.forEach(function (img) { img.style.width = (Number(img.getAttribute('width')) / 2 * k).toFixed(1) + 'px'; });
  }
  if ('ResizeObserver' in window) {
    scaleGroups.forEach(function (g) { new ResizeObserver(function () { fitGroup(g); }).observe(g); });
  } else {
    window.addEventListener('resize', function () { scaleGroups.forEach(fitGroup); });
  }

  // ---- the opening ---------------------------------------------------------------------------
  // The name and what it is, centred under the bar from the first frame. Below them the mark at
  // the scale of the page: a narrow passage drawn up from the bottom of the window, a light at its
  // far end. Read on, and the far end comes nearer, the passage opens onto a horizon that runs out
  // to both edges, and out of the opening the app comes up and widens to its full size, where the
  // light was. Scroll-linked and smoothed, so the steps of a wheel glide; nothing runs once it has
  // landed.
  var pass = $('[data-pass]');
  var stage = $('[data-stage]');
  var topBar = $('[data-top]');
  var hero = $('[data-hero]');
  var win = $('[data-window]');
  var geo = $('[data-geo]');
  var light = $('[data-light]');
  var cue = $('[data-cue]');
  var walls = [$('[data-wall="l"]'), $('[data-wall="r"]')];
  var opens = [$('[data-open="l"]'), $('[data-open="r"]')];
  var G = null;
  var target = 0;
  var cur = 0;
  var raf = 0;
  var last = 0;
  var lastSolid = null;
  var t0 = now();
  var arriving = !root.classList.contains('still');
  var RATIO = 0.625;   // the overview is 1280 x 800

  function clearOpening() {
    if (hero) { hero.style.opacity = ''; hero.style.translate = ''; }
    if (win) { win.style.transform = ''; win.style.opacity = ''; }
    if (geo) geo.style.opacity = '';
  }

  function layout() {
    if (!stage || root.classList.contains('still')) { G = null; clearOpening(); return; }
    var W = stage.clientWidth;
    var H = stage.clientHeight;
    // wide: the words on the page's left edge, the passage the full height of the window on the
    // right; narrow: the words above, the passage under them (the same test as the stylesheet)
    var wide = window.matchMedia ? window.matchMedia('(min-width: 900px)').matches : W >= 900;
    var gut = W >= 768 ? 32 : 20;
    var topH = topBar ? topBar.offsetHeight : 64;
    var px, start, hy, textBottom;
    var gap = wide ? 40 : 30;
    var r = wide ? 46 : 30;
    var mouth = H - Math.max(28, Math.round(H * 0.04));
    if (wide) {
      stage.style.setProperty('--hero-top', Math.round(topH + Math.max(24, (H - topH - hero.offsetHeight) / 2 - 12)) + 'px');
      textBottom = hero.offsetTop + hero.offsetHeight;
      px = Math.round(Math.max(W * 0.7, hero.offsetLeft + hero.offsetWidth + 110));
      start = topH + 44;
      hy = Math.round(clamp(H * 0.6, start + 140, mouth - 100));
    } else {
      stage.style.setProperty('--hero-top', (topH + Math.round(clamp(H * 0.09, 28, 96))) + 'px');
      textBottom = hero.offsetTop + hero.offsetHeight;
      px = Math.round(W / 2);
      start = textBottom + 60;
      hy = Math.round(Math.min(Math.max(textBottom + 104, start + 36), mouth - 80));
    }
    if (hy < start) hy = start;   // a very short window: the passage is barely there
    stage.style.setProperty('--px', px + 'px');
    var end = Math.min(hy + r, mouth - 8);
    // where the app ends up: as large as the window allows, centred below the bar on a wide
    // window; on a narrow one, under the words, which stay
    var Wf, Hf, leftF, topF;
    if (wide) {
      Wf = Math.min(1120, W - 2 * gut - 48, (H - topH - 48) / RATIO);
      Hf = Wf * RATIO;
      leftF = (W - Wf) / 2;
      topF = topH + Math.max(20, (H - topH - Hf) / 2);
    } else {
      Wf = W - 2 * gut;
      Hf = Wf * RATIO;
      leftF = gut;
      topF = Math.min(textBottom + 40, H - Hf - 32);
    }
    G = {
      px: px, gap: gap, start: start, end: end, mouth: mouth, Wf: Wf, Hf: Hf,
      cx: leftF + Wf / 2, cy: topF + Hf / 2, fadeText: wide || topF < textBottom + 16
    };
    var xl = px - gap / 2;
    var xr = px + gap / 2;
    geo.setAttribute('viewBox', '0 0 ' + W + ' ' + H);
    walls[0].setAttribute('d', 'M' + xl + ' ' + mouth + 'V' + start);
    walls[1].setAttribute('d', 'M' + xr + ' ' + mouth + 'V' + start);
    opens[0].setAttribute('d', 'M' + xl + ' ' + end + 'A' + r + ' ' + r + ' 0 0 0 ' + (xl - r) + ' ' + hy + 'H-4');
    opens[1].setAttribute('d', 'M' + xr + ' ' + end + 'A' + r + ' ' + r + ' 0 0 1 ' + (xr + r) + ' ' + hy + 'H' + (W + 4));
    win.style.setProperty('--ww', Wf.toFixed(1) + 'px');
    win.style.setProperty('--wh', Hf.toFixed(1) + 'px');
    if (!G.fadeText) { hero.style.opacity = ''; hero.style.translate = ''; }
  }

  function measure() {
    if (!pass || root.classList.contains('still')) { target = 1; return; }
    var travel = pass.offsetHeight - stage.offsetHeight;
    var top = pass.getBoundingClientRect().top;
    target = travel > 0 ? clamp(-top / travel, 0, 1) : 1;
  }

  function render(p, arrival) {
    if (!G) return;
    // walking: the far end of the passage comes nearer, down to where it opens
    var walk = easeInOut(seg(p, 0, 0.26));
    var end = G.start + (G.end - G.start) * walk;
    var length = G.mouth - G.start;
    var shown = length > 0 ? clamp((G.mouth - end) / length, 0, 1) * arrival : 0;
    walls[0].style.strokeDashoffset = (1 - shown).toFixed(4);
    walls[1].style.strokeDashoffset = (1 - shown).toFixed(4);
    // the way opens: the walls turn into the horizon and run out to both edges
    var open = easeInOut(seg(p, 0.12, 0.34));
    opens[0].style.strokeDashoffset = (1 - open).toFixed(4);
    opens[1].style.strokeDashoffset = (1 - open).toFixed(4);
    // out of the opening, the app: it starts no wider than the passage, where the light is,
    // and widens to its full size (scaled evenly, so the growth reads as steady)
    var e = easeInOut(seg(p, 0.26, 0.88));
    var ly = end - 22;
    var s0 = Math.max(0.008, (G.gap - 14) / G.Wf);
    var s = Math.pow(s0, 1 - e);
    var cx = G.px + (G.cx - G.px) * e;
    var cy = ly + (G.cy - ly) * e;
    win.style.opacity = clamp(e / 0.14, 0, 1).toFixed(3);
    win.style.transform = 'translate(' + (cx - G.Wf * s / 2).toFixed(2) + 'px,' + (cy - G.Hf * s / 2).toFixed(2) + 'px) scale(' + s.toFixed(5) + ')';
    light.style.setProperty('--lx', G.px + 'px');
    light.style.setProperty('--ly', ly.toFixed(1) + 'px');
    light.style.setProperty('--ls', (1 + 0.3 * walk).toFixed(3));
    light.style.setProperty('--lo', (arrival * (1 - clamp(e / 0.12, 0, 1))).toFixed(3));
    // the drawing gives way to the app, and on a wide window the words step back for it
    geo.style.opacity = (1 - seg(e, 0.3, 0.8)).toFixed(3);
    if (G.fadeText) {
      var t = seg(p, 0.4, 0.62);
      t = t * t;
      hero.style.opacity = (1 - t).toFixed(3);
      hero.style.translate = '0 ' + (-32 * t).toFixed(1) + 'px';
    }
    if (cue) cue.classList.toggle('is-gone', p > 0.02);
  }

  function arrivalAt(t) {
    if (!arriving) return 1;
    var a = clamp((t - t0 - 200) / 1200, 0, 1);
    if (a >= 1) arriving = false;
    return easeInOut(a);
  }

  function frame(t) {
    var dt = last ? Math.min(64, t - last) : 16;
    last = t;
    cur += (target - cur) * (1 - Math.exp(-dt / 95));
    if (Math.abs(target - cur) < 0.0005) cur = target;
    render(cur, arrivalAt(t));
    if (cur !== target || arriving) raf = requestAnimationFrame(frame);
    else { raf = 0; last = 0; }
  }

  function onScroll() {
    measure();
    if (G && !raf) raf = requestAnimationFrame(frame);
    if (topBar && pass) {
      // the bar takes its hairline once the page runs under it (in the still layout, as soon as it moves)
      var solid = pass.getBoundingClientRect().bottom <= topBar.offsetHeight + 1 || (!G && window.scrollY > 8);
      if (solid !== lastSolid) { topBar.classList.toggle('is-solid', solid); lastSolid = solid; }
    }
  }

  if (stage) {
    var relayout = function () { layout(); measure(); render(cur, arriving ? 0 : 1); onScroll(); };
    layout();
    measure();
    cur = target;
    render(cur, arriving ? 0 : 1);
    onScroll();
    window.addEventListener('scroll', onScroll, { passive: true });
    window.addEventListener('resize', relayout);
    if (doc.fonts && doc.fonts.ready) doc.fonts.ready.then(relayout);
    onLang.push(relayout);
    if (reduceMQ && reduceMQ.addEventListener) {
      reduceMQ.addEventListener('change', function () {
        root.classList.toggle('still', reduced());
        if (reduced()) arriving = false;
        relayout();
      });
    }
  }

  // ---- reveal, once, as a block comes into view ------------------------------------------------
  var blocks = $$('[data-reveal]');
  blocks.forEach(function (el) {
    var sibs = Array.prototype.filter.call(el.parentElement.children, function (s) { return s.hasAttribute('data-reveal'); });
    var i = sibs.indexOf(el);
    if (i > 0) el.style.setProperty('--rd', Math.min(i * 110, 330) + 'ms');
  });
  if ('IntersectionObserver' in window && !reduced()) {
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (en) {
        if (!en.isIntersecting) return;
        en.target.classList.add('is-in');
        io.unobserve(en.target);
      });
    }, { rootMargin: '0px 0px -8% 0px', threshold: 0.1 });
    blocks.forEach(function (el) { io.observe(el); });
  } else {
    blocks.forEach(function (el) { el.classList.add('is-in'); });
  }

  // ---- falling back: Vanguard stops, the order steps down; it returns, the order steps back ----
  var fall = $('[data-fall]');
  var fallCtl = $('[data-fall-ctl]');
  var fallSwitch = $('[data-fall-switch]');
  var fallState = $('[data-fall-state]');
  var fallDemo = [];
  function setFall(up) {
    if (!fall || !fallCtl) return;
    fall.classList.toggle('is-down', !up);
    fallCtl.classList.toggle('is-down', !up);
    fallSwitch.setAttribute('aria-checked', up ? 'true' : 'false');
    fallState.setAttribute('data-i', up ? 'fall.on' : 'fall.off');
    fallState.textContent = word(up ? 'fall.on' : 'fall.off');
  }
  if (fall && fallSwitch) {
    fallSwitch.addEventListener('click', function () {
      fallDemo.forEach(clearTimeout);
      fallDemo = [];
      setFall(fallSwitch.getAttribute('aria-checked') !== 'true');
    });
    // once, the first time it is seen: Vanguard stops, and a little later it returns
    if ('IntersectionObserver' in window && !reduced()) {
      var seenFall = new IntersectionObserver(function (entries) {
        if (!entries.some(function (en) { return en.isIntersecting; })) return;
        seenFall.disconnect();
        fallDemo.push(setTimeout(function () { setFall(false); }, 1400));
        fallDemo.push(setTimeout(function () { setFall(true); }, 4600));
      }, { threshold: 0.6 });
      seenFall.observe(fall);
    }
  }

  // ---- nine languages: the letter in whichever the visitor picks ---------------------------
  var langsBox = $('[data-langs]');
  var letterFig = $('[data-letter]');
  var letterImg = letterFig ? $('img', letterFig) : null;
  var chips = [];
  function showLetter(code) {
    chips.forEach(function (b) {
      var on = b.getAttribute('data-code') === code;
      b.setAttribute('aria-checked', on ? 'true' : 'false');
      b.tabIndex = on ? 0 : -1;
    });
    if (!letterImg) return;
    var src = shotSrc(code, 'letter');
    if (letterImg.getAttribute('src') === src) return;
    var size = SHOTS[code] && SHOTS[code].letter;
    letterFig.classList.add('is-loading');
    var done = function () { letterFig.classList.remove('is-loading'); };
    letterImg.onload = done;
    letterImg.onerror = done;
    if (size) { letterImg.setAttribute('width', size[0]); letterImg.setAttribute('height', size[1]); }
    letterImg.setAttribute('src', src);
  }
  if (langsBox) {
    I18N.languages.forEach(function (l) {
      var b = doc.createElement('button');
      b.type = 'button';
      b.className = 'lang-c';
      b.setAttribute('role', 'radio');
      b.setAttribute('lang', l.code);
      b.setAttribute('data-code', l.code);
      b.textContent = l.short;
      langsBox.appendChild(b);
      chips.push(b);
    });
    langsBox.addEventListener('click', function (e) {
      var b = e.target.closest && e.target.closest('.lang-c');
      if (b) showLetter(b.getAttribute('data-code'));
    });
    langsBox.addEventListener('keydown', function (e) {
      var i = chips.indexOf(doc.activeElement);
      if (i < 0) return;
      var j = -1;
      if (e.key === 'ArrowRight' || e.key === 'ArrowDown') j = (i + 1) % chips.length;
      else if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') j = (i - 1 + chips.length) % chips.length;
      else if (e.key === 'Home') j = 0;
      else if (e.key === 'End') j = chips.length - 1;
      if (j < 0) return;
      e.preventDefault();
      chips[j].focus();
      showLetter(chips[j].getAttribute('data-code'));
    });
    onLang.push(function () { showLetter(lang); });
  }

  // ---- the tiers: the order lights Vanguard, Sentinel, Bastion in turn, then settles on the first
  var roles = $$('[data-role]');
  if (roles.length) {
    var roleOf = {};
    roles.forEach(function (r) { roleOf[r.getAttribute('data-role')] = r; });
    var ORDER = ['vanguard', 'sentinel', 'bastion'];
    var settleRoles = function () {
      roles.forEach(function (r) { r.classList.remove('is-past'); r.classList.toggle('is-lit', r.getAttribute('data-role') === 'vanguard'); });
    };
    if ('IntersectionObserver' in window && !reduced()) {
      var seenRoles = new IntersectionObserver(function (entries) {
        if (!entries.some(function (en) { return en.isIntersecting; })) return;
        seenRoles.disconnect();
        ORDER.forEach(function (id, k) {
          setTimeout(function () {
            if (k > 0) roleOf[ORDER[k - 1]].classList.add('is-past');
            roleOf[id].classList.add('is-lit');
          }, 420 + k * 560);
        });
        setTimeout(settleRoles, 420 + ORDER.length * 560 + 520);
      }, { threshold: 0.6 });
      seenRoles.observe(roles[0].parentElement);
    } else {
      settleRoles();
    }
  }

  // ---- the protocols arrive one after another ---------------------------------------------------
  $$('.proto-list li').forEach(function (li, i) { li.style.setProperty('--n', i); });

  // ---- Bastion: the pool that fills itself ------------------------------------------------------
  // Candidates come down from the three kinds of public source, stop at the line where each one
  // is tried, and either settle into the pool (it works) or fade (it does not), until the pool
  // has what it needs and stands by. A fixed, seeded draw, so it reads the same every time;
  // played once when first seen, and again on request. The words around it are the app's.
  var hv = $('[data-harvest]');
  var hvCanvas = hv ? $('[data-harvest-canvas]', hv) : null;
  var hvCtx = hvCanvas && hvCanvas.getContext ? hvCanvas.getContext('2d') : null;
  if (hv && hvCtx) {
    var hvSrcs = $$('.hv-src', hv);
    var hvPool = $('[data-harvest-pool]', hv);
    var hvN = $('[data-harvest-n]', hv);
    var hvState = $('[data-harvest-state]', hv);
    var hvMin = $('[data-harvest-min]', hv);
    var hvAgain = $('[data-harvest-again]', hv);
    var HV_TARGET = 25;
    var HV_MIN = 3;
    var HV_COUNT = 54;
    var HV_LEAD = 420;
    var HV_STEP = 96;
    var HV_FALL = 780;
    var HV_TEST = 320;
    var HV_SETTLE = 680;
    var HV_FADE = 540;
    var HV_END = HV_LEAD + (HV_COUNT - 1) * HV_STEP + HV_FALL + HV_TEST + HV_SETTLE + 80;
    var COLOR = { line: 'rgba(21,23,26,.13)', slot: 'rgba(21,23,26,.16)', drop: '#8F96A1', test: '#4F5560', ok: '#5A6B8C', err: '#B27A71' };
    var seed = 20261121;
    var rnd = function () { seed = (seed * 16807) % 2147483647; return (seed - 1) / 2147483646; };
    var cands = [];
    var kept = 0;
    for (var ci = 0; ci < HV_COUNT; ci++) {
      var left = HV_COUNT - ci;
      var need = HV_TARGET - kept;
      // the first two do not work: a public node often does not
      var works = ci < 2 ? false : (need >= left ? true : (need <= 0 ? false : rnd() < need / left));
      cands.push({ src: Math.floor(rnd() * 3), jx: rnd() - 0.5, works: works, slot: works ? kept : -1 });
      if (works) kept++;
    }
    var hvG = null;
    var hvRaf = 0;
    var hvT0 = 0;
    var hvShown = -1;
    var hvPlayed = false;
    var hvDone = false;
    var hvLit = [];

    var hvMeasure = function () {
      var W = hv.clientWidth;
      var H = hv.clientHeight;
      if (!W || !H) { hvG = null; return; }
      var dpr = Math.min(2, window.devicePixelRatio || 1);
      hvCanvas.width = Math.round(W * dpr);
      hvCanvas.height = Math.round(H * dpr);
      hvCtx.setTransform(dpr, 0, 0, dpr, 0, 0);
      var box = hv.getBoundingClientRect();
      var cols = [];
      var srcBottom = 0;
      hvSrcs.forEach(function (s) {
        var b = s.getBoundingClientRect();
        cols.push({ x: b.left - box.left + b.width / 2, w: b.width });
        srcBottom = Math.max(srcBottom, b.bottom - box.top);
      });
      var poolTop = hvPool.offsetTop;
      var poolH = hvPool.offsetHeight;
      var gateY = Math.round(srcBottom + (poolTop - srcBottom) * 0.56);
      hv.style.setProperty('--gate-y', gateY + 'px');
      var narrow = W < 420;
      var padX = narrow ? 16 : 20;
      var top = poolTop + (narrow ? 48 : 56);
      var bottom = poolTop + poolH - (narrow ? 36 : 40);
      var room = W - padX * 2;
      var pitch = clamp(room / 13, 14, 20);
      var perRow = Math.max(5, Math.floor(room / pitch));
      var rows = Math.ceil(HV_TARGET / perRow);
      var rowH = Math.min(pitch, (bottom - top) / rows);
      var y0 = top + (bottom - top - rows * rowH) / 2 + rowH / 2;
      var slots = [];
      for (var k = 0; k < HV_TARGET; k++) slots.push({ x: padX + pitch / 2 + (k % perRow) * pitch, y: y0 + Math.floor(k / perRow) * rowH });
      hvG = { W: W, H: H, cols: cols, spawnY: srcBottom + 12, gateY: gateY, slots: slots, r: narrow ? 3 : 3.5 };
    };

    var dot = function (x, y, r, color, alpha) {
      hvCtx.globalAlpha = alpha;
      hvCtx.fillStyle = color;
      hvCtx.beginPath();
      hvCtx.arc(x, y, r, 0, Math.PI * 2);
      hvCtx.fill();
    };
    var ring = function (x, y, r, color, alpha, width) {
      hvCtx.globalAlpha = alpha;
      hvCtx.strokeStyle = color;
      hvCtx.lineWidth = width;
      hvCtx.beginPath();
      hvCtx.arc(x, y, r, 0, Math.PI * 2);
      hvCtx.stroke();
    };
    var setShown = function (n) {
      if (n === hvShown) return;
      var up = n > hvShown && hvShown >= 0;
      hvShown = n;
      hvN.textContent = String(n);
      if (up) { hvN.classList.remove('is-bump'); void hvN.offsetWidth; hvN.classList.add('is-bump'); }
      hvMin.classList.toggle('is-met', n >= HV_MIN);
      var ready = n >= HV_TARGET;
      hvState.classList.toggle('is-ready', ready);
      hvState.setAttribute('data-i', ready ? 'bastion.standby' : 'bastion.filling');
      hvState.textContent = word(ready ? 'bastion.standby' : 'bastion.filling');
    };

    // draw the moment t (ms after the start); answers whether everything has landed
    var hvDraw = function (t) {
      var g = hvG;
      if (!g) return true;
      var c = hvCtx;
      c.clearRect(0, 0, g.W, g.H);
      c.globalAlpha = 1;
      c.strokeStyle = COLOR.line;
      c.lineWidth = 1;
      c.beginPath();
      c.moveTo(0, g.gateY + 0.5);
      c.lineTo(g.W, g.gateY + 0.5);
      c.stroke();
      g.slots.forEach(function (s) { ring(s.x, s.y, g.r, COLOR.slot, 1, 1); });
      var landed = 0;
      var lit = [false, false, false];
      cands.forEach(function (d, i) {
        var local = t - (HV_LEAD + i * HV_STEP);
        if (local < 0) return;
        var col = g.cols[d.src];
        var x = col.x + d.jx * col.w * 0.7;
        if (local < 260) lit[d.src] = true;
        if (local < HV_FALL) {
          var f = local / HV_FALL;
          dot(x, g.spawnY + (g.gateY - g.spawnY) * f * f, g.r, COLOR.drop, Math.min(1, local / 140));
          return;
        }
        if (local < HV_FALL + HV_TEST) {
          var q = (local - HV_FALL) / HV_TEST;
          ring(x, g.gateY, g.r + 9 * q, COLOR.test, 0.35 * (1 - q), 1);
          dot(x, g.gateY, g.r, COLOR.test, 1);
          return;
        }
        var after = local - HV_FALL - HV_TEST;
        if (d.works) {
          var s = g.slots[d.slot];
          var p = clamp(after / HV_SETTLE, 0, 1);
          if (p >= 1) { landed++; dot(s.x, s.y, g.r, COLOR.ok, 1); return; }
          var e = easeInOut(p);
          var cy = (g.gateY + s.y) / 2;
          var bx = (1 - e) * (1 - e) * x + 2 * (1 - e) * e * x + e * e * s.x;
          var by = (1 - e) * (1 - e) * g.gateY + 2 * (1 - e) * e * cy + e * e * s.y;
          dot(bx, by, g.r, COLOR.ok, 1);
        } else {
          var fq = clamp(after / HV_FADE, 0, 1);
          if (fq >= 1) return;
          ring(x, g.gateY + 16 * fq, g.r * (1 + 0.35 * fq), COLOR.err, 1 - fq, 1.4);
        }
      });
      c.globalAlpha = 1;
      lit.forEach(function (on, k) {
        if (hvLit[k] !== on && hvSrcs[k]) { hvSrcs[k].classList.toggle('is-on', on); hvLit[k] = on; }
      });
      setShown(landed);
      return t >= HV_END;
    };

    var hvFrame = function (stamp) {
      var finished = hvDraw(stamp - hvT0);
      if (finished) { hvRaf = 0; hvDone = true; hvAgain.classList.add('is-shown'); }
      else hvRaf = requestAnimationFrame(hvFrame);
    };
    var hvPlay = function () {
      if (hvRaf) cancelAnimationFrame(hvRaf);
      if (!hvG) hvMeasure();
      hvPlayed = true;
      hvDone = false;
      hvShown = -1;
      hvAgain.classList.remove('is-shown');
      hvT0 = now();
      hvRaf = requestAnimationFrame(hvFrame);
    };
    var hvRedraw = function () {
      hvMeasure();
      if (hvRaf) return;   // the running frame draws with the new measure
      hvDraw(hvPlayed || reduced() ? 1e9 : 0);
    };

    hvRedraw();
    hvAgain.addEventListener('click', hvPlay);
    window.addEventListener('resize', hvRedraw);
    if (doc.fonts && doc.fonts.ready) doc.fonts.ready.then(hvRedraw);
    onLang.push(hvRedraw);
    if ('IntersectionObserver' in window && !reduced()) {
      var seenHv = new IntersectionObserver(function (entries) {
        if (!entries.some(function (en) { return en.isIntersecting; })) return;
        seenHv.disconnect();
        hvPlay();
      }, { threshold: 0.45 });
      seenHv.observe(hv);
    } else {
      hvPlayed = true;
      hvRedraw();
    }
  }

  // ---- the letter, once, in each language in turn, back to the page's own -----------------------
  if (langsBox && letterFig && 'IntersectionObserver' in window && !reduced()) {
    var tour = [];
    var stopTour = function () { tour.forEach(clearTimeout); tour = []; };
    var seenLetter = new IntersectionObserver(function (entries) {
      if (!entries.some(function (en) { return en.isIntersecting; })) return;
      seenLetter.disconnect();
      var from = CODES.indexOf(lang);
      var seq = [];
      for (var k = 1; k <= CODES.length; k++) seq.push(CODES[(from + k) % CODES.length]);
      seq.forEach(function (code) { var im = new Image(); im.src = shotSrc(code, 'letter'); });
      seq.forEach(function (code, k) { tour.push(setTimeout(function () { showLetter(code); }, 1000 + k * 1150)); });
    }, { threshold: 0.55 });
    seenLetter.observe(letterFig);
    langsBox.addEventListener('pointerdown', stopTour);
    langsBox.addEventListener('keydown', stopTour);
    onLang.push(stopTour);
  }

  // ---- the release -------------------------------------------------------------------------------
  function renderDates() {
    $$('time[data-rel="date"]').forEach(function (el) {
      var iso = el.getAttribute('datetime') || '';
      var d = new Date(iso + 'T00:00:00Z');
      if (isNaN(d.getTime())) return;
      if (lang === 'zh-CN') { el.textContent = d.getUTCFullYear() + ' 年 ' + (d.getUTCMonth() + 1) + ' 月 ' + d.getUTCDate() + ' 日'; return; }
      try {
        el.textContent = new Intl.DateTimeFormat(lang, { year: 'numeric', month: 'long', day: 'numeric', timeZone: 'UTC' }).format(d);
      } catch (e) { el.textContent = iso; }
    });
  }
  // sizes in MB as the app counts them (1024-based), the number written the language's way and
  // the unit the app's own (fmt.unit.mb), kept together by a no-break space
  var sizes = $$('[data-size]');
  sizes.forEach(function (el) { el.setAttribute('data-mib', String(parseFloat(el.textContent) || '')); });
  function renderSizes() {
    var nf = null;
    try { nf = new Intl.NumberFormat(lang, { minimumFractionDigits: 1, maximumFractionDigits: 1 }); } catch (e) { nf = null; }
    sizes.forEach(function (el) {
      var mib = Number(el.getAttribute('data-mib'));
      if (!(mib > 0)) return;
      el.textContent = (nf ? nf.format(mib) : mib.toFixed(1)) + ' ' + (word('unit.mb') || 'MB');
    });
  }
  function newer(a, b) {
    var x = a.split('.').map(Number);
    var y = b.split('.').map(Number);
    for (var i = 0; i < 3; i++) { if (x[i] !== y[i]) return x[i] > y[i]; }
    return false;
  }
  function applyRelease(rel) {
    var m = /^v(\d+\.\d+\.\d+)$/.exec((rel && rel.tag_name) || '');
    if (!m || rel.draft || rel.prerelease) return;
    var version = m[1];
    var shownVersion = (($('[data-rel="version"]') || {}).textContent || '').trim();
    if (!/^\d+\.\d+\.\d+$/.test(shownVersion) || !newer(version, shownVersion)) return;
    var assets = {};
    (rel.assets || []).forEach(function (a) { if (a && typeof a.name === 'string') assets[a.name] = a; });
    var names = {
      exe: 'Tesseract-Setup-' + version + '-win-x64.exe',
      zip: 'Tesseract-' + version + '-win-x64-portable.zip',
      sums: 'SHA256SUMS.txt',
      sig: 'SHA256SUMS.txt.sig'
    };
    if (!assets[names.exe] || !assets[names.zip] || !assets[names.sums]) return;
    // links are built from the version and the known names, never taken from the answer
    var base = 'https://github.com/' + REPO + '/releases/download/v' + version + '/';
    Object.keys(names).forEach(function (k) {
      if (!assets[names[k]]) return;
      $$('[data-asset="' + k + '"]').forEach(function (a) { a.href = base + names[k]; });
    });
    $$('[data-asset="notes"]').forEach(function (a) { a.href = 'https://github.com/' + REPO + '/releases/tag/v' + version; });
    ['exe', 'zip'].forEach(function (k) {
      var size = Number(assets[names[k]].size);
      if (size > 0) $$('[data-size="' + k + '"]').forEach(function (el) { el.setAttribute('data-mib', (size / 1048576).toFixed(1)); });
    });
    $$('[data-rel="version"]').forEach(function (el) { el.textContent = version; });
    var day = /^(\d{4}-\d{2}-\d{2})T/.exec(rel.published_at || '');
    if (day) $$('time[data-rel="date"]').forEach(function (el) { el.setAttribute('datetime', day[1]); });
    renderDates();
    renderSizes();
  }
  function fetchLatest() {
    if (!window.fetch) return;
    var ctl = 'AbortController' in window ? new AbortController() : null;
    var timer = setTimeout(function () { if (ctl) ctl.abort(); }, 5000);
    fetch('https://api.github.com/repos/' + REPO + '/releases/latest', {
      headers: { Accept: 'application/vnd.github+json' },
      credentials: 'omit', referrerPolicy: 'no-referrer', signal: ctl ? ctl.signal : undefined
    }).then(function (r) { return r.ok ? r.json() : null; })
      .then(function (rel) { clearTimeout(timer); if (rel) applyRelease(rel); })
      .catch(function () { clearTimeout(timer); });
  }

  // ---- start ---------------------------------------------------------------------------------
  applyLang(lang);
  if (location.protocol === 'https:' || location.protocol === 'http:') fetchLatest();
})();
