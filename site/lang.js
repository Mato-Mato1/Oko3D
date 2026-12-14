// Language of oko3d.com: English (/), German (/de/) and Slovenian (/sl/).
//
// Each language has its own pages, so search engines can find all three
// (see the hreflang links in each page's head). This script only remembers
// the language the visitor picks with the EN / DE / SLO switch and, on the
// next visit, opens the same page in that language. On a first visit to an
// English page, a German or Slovenian browser is sent to its own language.
// The online viewer (/viewer/) reads the same setting.
(function () {
  var KEY = 'oko3d-lang';
  var LANGS = ['en', 'de', 'sl'];
  var page = document.documentElement.lang;

  function pathFor(lang) {
    var path = location.pathname.replace(/^\/(de|sl)(\/|$)/, '/');
    return (lang === 'en' ? '' : '/' + lang) + path + location.search + location.hash;
  }

  var saved = null;
  try { saved = localStorage.getItem(KEY); } catch (e) { /* storage blocked */ }

  var target = LANGS.indexOf(saved) >= 0 ? saved : null;
  if (!target && page === 'en') {
    var wanted = navigator.languages || [navigator.language || ''];
    for (var i = 0; i < wanted.length; i++) {
      var code = String(wanted[i]).slice(0, 2).toLowerCase();
      if (code === 'en') break;
      if (LANGS.indexOf(code) >= 0) { target = code; break; }
    }
  }
  if (target && target !== page) {
    location.replace(pathFor(target));
    return;
  }

  document.addEventListener('click', function (e) {
    var link = e.target.closest && e.target.closest('a[data-lang]');
    if (!link) return;
    try { localStorage.setItem(KEY, link.getAttribute('data-lang')); } catch (err) { /* storage blocked */ }
  });
})();
