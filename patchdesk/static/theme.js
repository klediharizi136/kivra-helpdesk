/* Theme vor dem ersten Zeichnen setzen (verhindert Aufblitzen). */
(function () {
  try {
    var saved = localStorage.getItem('pd-theme');
    var dark = saved ? saved === 'dark' : window.matchMedia('(prefers-color-scheme: dark)').matches;
    document.documentElement.setAttribute('data-theme', dark ? 'dark' : 'light');
  } catch (e) { /* localStorage gesperrt: Standard bleibt hell */ }
})();

/* Menü-Zustand (ein-/ausgeblendet) vor dem ersten Zeichnen setzen. */
(function () {
  try {
    if (localStorage.getItem('pd-rail') === 'hidden') document.documentElement.classList.add('rail-hidden');
  } catch (e) { /* Standard: Menü sichtbar */ }
})();
