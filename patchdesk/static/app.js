(function () {
  'use strict';
  var doc = document, root = doc.documentElement;
  var lang = root.getAttribute('lang') || 'de';
  var $$ = function (sel, ctx) { return Array.prototype.slice.call((ctx || doc).querySelectorAll(sel)); };

  // Hell/Dunkel
  $$('[data-theme-toggle]').forEach(function (btn) {
    btn.addEventListener('click', function () {
      var next = root.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
      root.setAttribute('data-theme', next);
      try { localStorage.setItem('pd-theme', next); } catch (e) { /* ignorieren */ }
    });
  });

  // Zeiten in Browser-Zeitzone und Sprache anzeigen (Server speichert UTC)
  try {
    var fmt = new Intl.DateTimeFormat(lang, { dateStyle: 'medium', timeStyle: 'short' });
    $$('time.dt').forEach(function (el) {
      var d = new Date(el.getAttribute('datetime'));
      if (!isNaN(d)) { el.title = el.textContent; el.textContent = fmt.format(d); }
    });
  } catch (e) { /* Fallback: UTC-Text bleibt */ }

  // Filter automatisch absenden
  $$('[data-autosubmit]').forEach(function (el) {
    el.addEventListener('change', function () { el.form.submit(); });
  });

  // Bestätigung vor heiklen Aktionen
  $$('form[data-confirm]').forEach(function (form) {
    form.addEventListener('submit', function (e) {
      var msg = form.getAttribute('data-confirm');
      var act = form.querySelector('[data-bulk-action]');
      if (act && act.value === 'delete') msg = form.getAttribute('data-confirm-delete') || msg;
      if (!window.confirm(msg)) e.preventDefault();
    });
  });

  $$('button[data-confirm]').forEach(function (btn) {
    btn.addEventListener('click', function (e) {
      if (!window.confirm(btn.getAttribute('data-confirm'))) e.preventDefault();
    });
  });

  // Navigation: Computer = ein-/ausblenden, Telefon = ausfahrbares Menü
  var rail = doc.getElementById('rail');
  $$('[data-rail-toggle]').forEach(function (btn) {
    var root = doc.documentElement;
    btn.setAttribute('aria-expanded', root.classList.contains('rail-hidden') ? 'false' : 'true');
    btn.addEventListener('click', function () {
      if (window.matchMedia('(min-width: 901px)').matches) {
        // Computer: Menü ein-/ausblenden und merken
        var hidden = root.classList.toggle('rail-hidden');
        btn.setAttribute('aria-expanded', hidden ? 'false' : 'true');
        try { localStorage.setItem('pd-rail', hidden ? 'hidden' : 'shown'); } catch (e) { /* ohne Speicher */ }
        return;
      }
      var open = rail.classList.toggle('open');
      btn.setAttribute('aria-expanded', open ? 'true' : 'false');
    });
  });
  doc.addEventListener('keydown', function (e) {
    if (e.key === 'Escape' && rail && rail.classList.contains('open')) rail.classList.remove('open');
  });

  // Dateiliste unter dem Upload-Feld
  $$('input[data-file-list]').forEach(function (input) {
    var out = doc.getElementById(input.getAttribute('data-file-list'));
    input.addEventListener('change', function () {
      out.textContent = '';
      Array.prototype.forEach.call(input.files, function (f) {
        var li = doc.createElement('li');
        li.textContent = f.name + ' (' + Math.max(1, Math.round(f.size / 1024)) + ' KB)';
        out.appendChild(li);
      });
    });
  });

  // Drucken
  $$('[data-print]').forEach(function (btn) {
    btn.addEventListener('click', function () { window.print(); });
  });

  // Textbaustein / Artikel in die Antwort einfügen
  $$('select[data-insert]').forEach(function (sel) {
    sel.addEventListener('change', function () {
      var opt = sel.options[sel.selectedIndex];
      var target = doc.getElementById(sel.getAttribute('data-insert'));
      var text = opt && opt.getAttribute('data-text');
      if (text && target) {
        var v = target.value;
        target.value = v && !/\n$/.test(v) ? v + '\n' + text : v + text;
        target.focus();
      }
      sel.selectedIndex = 0;
    });
  });

  // Sammelaktionen in der Ticketliste
  $$('[data-select-all]').forEach(function (all) {
    var boxes = function () { return $$('input[name="ids"][form="bulk-form"]'); };
    var bar = doc.querySelector('[data-bulk]');
    var count = function () {
      var n = boxes().filter(function (b) { return b.checked; }).length;
      var el = bar && bar.querySelector('[data-bulk-count]');
      if (el) el.textContent = n;
      if (bar) bar.classList.toggle('active', n > 0);
    };
    all.addEventListener('change', function () {
      boxes().forEach(function (b) { b.checked = all.checked; });
      count();
    });
    boxes().forEach(function (b) { b.addEventListener('change', count); });
    count();
  });
  $$('[data-bulk]').forEach(function (bar) {
    var sel = bar.querySelector('[data-bulk-action]');
    var show = function () {
      $$('[data-bulk-value]', bar).forEach(function (el) {
        var on = el.getAttribute('data-bulk-value') === sel.value;
        el.hidden = !on; el.disabled = !on;
      });
    };
    sel.addEventListener('change', show);
    show();
    bar.addEventListener('submit', function (e) {
      var n = parseInt(bar.querySelector('[data-bulk-count]').textContent, 10) || 0;
      if (!sel.value || n === 0) e.preventDefault();
    });
  });

  // Artikel-Vorschläge beim Erstellen eines Tickets
  var sug = doc.getElementById('kb-suggest');
  var titleInput = doc.getElementById('title');
  if (sug && titleInput && window.fetch) {
    var timer = null, list = sug.querySelector('ul');
    titleInput.addEventListener('input', function () {
      clearTimeout(timer);
      timer = setTimeout(function () {
        var q = titleInput.value.trim();
        if (q.length < 3) { sug.hidden = true; return; }
        fetch(sug.getAttribute('data-url') + '?q=' + encodeURIComponent(q), { credentials: 'same-origin' })
          .then(function (r) { return r.ok ? r.json() : []; })
          .then(function (items) {
            list.textContent = '';
            items.forEach(function (it) {
              var li = doc.createElement('li'), a = doc.createElement('a'), s = doc.createElement('span');
              a.href = it.url; a.target = '_blank'; a.rel = 'noopener'; a.textContent = it.title;
              s.className = 'muted small'; s.textContent = ' – ' + it.excerpt;
              li.appendChild(a); li.appendChild(s); list.appendChild(li);
            });
            sug.hidden = items.length === 0;
          }).catch(function () { sug.hidden = true; });
      }, 300);
    });
  }

  // Board: Karten per Drag & Drop in eine andere Spalte ziehen
  var board = doc.querySelector('.board');
  if (board) {
    var tokenMeta = doc.querySelector('meta[name="csrf-token"]');
    var token = tokenMeta ? tokenMeta.getAttribute('content') : '';
    var urlTemplate = board.getAttribute('data-status-url'); // endet auf /0/status
    var dragged = null;
    var recount = function () {
      $$('.lane', board).forEach(function (lane) {
        lane.querySelector('.lane-count').textContent = lane.querySelectorAll('.kcard').length;
      });
    };
    $$('.kcard', board).forEach(function (card) {
      card.addEventListener('dragstart', function (e) {
        dragged = card; card.classList.add('dragging');
        e.dataTransfer.effectAllowed = 'move';
        e.dataTransfer.setData('text/plain', card.getAttribute('data-id'));
      });
      card.addEventListener('dragend', function () { card.classList.remove('dragging'); });
    });
    $$('[data-dropzone]', board).forEach(function (zone) {
      zone.addEventListener('dragover', function (e) { e.preventDefault(); zone.classList.add('over'); });
      zone.addEventListener('dragleave', function () { zone.classList.remove('over'); });
      zone.addEventListener('drop', function (e) {
        e.preventDefault(); zone.classList.remove('over');
        if (!dragged) return;
        var card = dragged, status = zone.parentNode.getAttribute('data-status');
        var from = card.parentNode;
        if (from === zone) return;
        zone.appendChild(card); recount();
        var url = urlTemplate.replace(/\/0\/status$/, '/' + card.getAttribute('data-id') + '/status');
        fetch(url, {
          method: 'POST', credentials: 'same-origin',
          headers: { 'X-CSRF-Token': token, 'X-Requested-With': 'fetch', 'Content-Type': 'application/x-www-form-urlencoded' },
          body: 'status=' + encodeURIComponent(status)
        }).then(function (r) { if (!r.ok) throw new Error(r.status); })
          .catch(function () { from.appendChild(card); recount(); window.location.reload(); });
      });
    });
  }
})();
