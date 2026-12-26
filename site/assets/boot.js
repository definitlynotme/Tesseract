/* Tesseract website · boot (a blocking script in <head>, before the first paint).
   Picks the page language so nothing is painted in the wrong one: ?lang= first, then the
   visitor's earlier choice, then the browser's languages, else English. The markup is
   Chinese; any other language keeps the page hidden (.lx) until site.js has set its words,
   and it is shown after 1.5 s whatever happens. */
(function () {
  var root = document.documentElement;
  var CODES = ['zh-CN', 'en', 'de', 'es', 'fr', 'ja', 'ko', 'pt-BR', 'ru'];
  function match(tag) {
    if (!tag) return null;
    var t = String(tag).toLowerCase();
    for (var i = 0; i < CODES.length; i++) {
      var c = CODES[i].toLowerCase();
      if (t === c || t.split('-')[0] === c.split('-')[0]) return CODES[i];
    }
    return null;
  }
  var lang = null;
  try { lang = match(new URLSearchParams(location.search).get('lang')); } catch (e) { lang = null; }
  if (!lang) { try { lang = match(localStorage.getItem('tesseract.site.lang')); } catch (e) { lang = null; } }
  if (!lang) {
    var list = (navigator.languages && navigator.languages.length) ? navigator.languages : [navigator.language];
    for (var j = 0; j < list.length && !lang; j++) lang = match(list[j]);
  }
  lang = lang || 'en';
  root.classList.add('js');
  root.setAttribute('data-lang', lang);
  if (lang !== 'zh-CN') {
    root.lang = lang;
    root.classList.add('lx');
    setTimeout(function () { root.classList.remove('lx'); }, 1500);
  }
})();
