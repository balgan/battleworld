/* Site behavior: navigation, cookie notice, small form helpers. */
(function () {
  'use strict';

  var doc = document;
  var body = doc.body;
  var header = doc.querySelector('.site-header');
  var toggle = doc.querySelector('.nav-toggle');
  var mobile = window.matchMedia('(max-width: 1024px)');

  // Mobile menu
  if (toggle) {
    toggle.addEventListener('click', function () {
      var open = body.classList.toggle('nav-open');
      toggle.setAttribute('aria-expanded', open ? 'true' : 'false');
      toggle.setAttribute('aria-label', open ? 'Close menu' : 'Open menu');
    });
  }

  // Dropdown menus: hover on desktop is handled in CSS, this adds touch,
  // keyboard and the accordion behavior used in the mobile menu.
  var parents = doc.querySelectorAll('.has-menu');
  function closeAll(except) {
    Array.prototype.forEach.call(parents, function (li) {
      if (li !== except) {
        li.classList.remove('is-open');
        li.querySelector('a').setAttribute('aria-expanded', 'false');
      }
    });
  }
  Array.prototype.forEach.call(parents, function (li) {
    var link = li.querySelector('a');
    link.addEventListener('click', function (ev) {
      var touch = mobile.matches || (window.matchMedia && window.matchMedia('(hover: none)').matches);
      if (!touch) { return; }
      if (!li.classList.contains('is-open')) {
        ev.preventDefault();
        closeAll(li);
        li.classList.add('is-open');
        link.setAttribute('aria-expanded', 'true');
      }
    });
    li.addEventListener('mouseenter', function () { link.setAttribute('aria-expanded', 'true'); });
    li.addEventListener('mouseleave', function () {
      if (!li.classList.contains('is-open')) { link.setAttribute('aria-expanded', 'false'); }
    });
  });
  doc.addEventListener('click', function (ev) {
    if (!ev.target.closest || !ev.target.closest('.has-menu')) { closeAll(null); }
  });
  doc.addEventListener('keydown', function (ev) {
    if (ev.key === 'Escape') {
      closeAll(null);
      if (body.classList.contains('nav-open') && toggle) { toggle.click(); }
    }
  });

  // Header shadow once the page scrolls
  if (header) {
    var onScroll = function () { header.classList.toggle('is-stuck', window.scrollY > 8); };
    window.addEventListener('scroll', onScroll, { passive: true });
    onScroll();
  }

  // Cookie notice
  var notice = doc.getElementById('cookie-notice');
  if (notice) {
    var choice = null;
    try { choice = window.localStorage.getItem('cookie_choice'); } catch (e) { /* storage disabled */ }
    if (!choice && doc.cookie.indexOf('cookie_choice=') === -1) {
      notice.hidden = false;
    }
    Array.prototype.forEach.call(notice.querySelectorAll('[data-cookie]'), function (btn) {
      btn.addEventListener('click', function () {
        var value = btn.getAttribute('data-cookie');
        try { window.localStorage.setItem('cookie_choice', value); } catch (e) { /* storage disabled */ }
        doc.cookie = 'cookie_choice=' + value + '; path=/; max-age=15552000';
        notice.hidden = true;
      });
    });
  }

  // Staff directory filter
  var filter = doc.querySelector('[data-filter-table]');
  if (filter) {
    var table = doc.getElementById(filter.getAttribute('data-filter-table'));
    var counter = doc.querySelector('[data-filter-count]');
    filter.addEventListener('input', function () {
      var q = filter.value.toLowerCase();
      var shown = 0;
      Array.prototype.forEach.call(table.tBodies[0].rows, function (row) {
        var match = row.textContent.toLowerCase().indexOf(q) !== -1;
        row.hidden = !match;
        if (match) { shown++; }
      });
      if (counter) { counter.textContent = shown; }
    });
  }

  // Show the chosen file name next to resume uploads
  Array.prototype.forEach.call(doc.querySelectorAll('input[type=file][data-max]'), function (input) {
    input.addEventListener('change', function () {
      var hint = doc.getElementById(input.getAttribute('aria-describedby'));
      var file = input.files && input.files[0];
      if (!file || !hint) { return; }
      var max = parseInt(input.getAttribute('data-max'), 10);
      if (file.size > max) {
        hint.textContent = 'That file is larger than ' + Math.round(max / 1048576) + ' MB. Please choose a smaller one.';
        hint.style.color = '#b42318';
      } else {
        hint.textContent = file.name + ' (' + Math.max(1, Math.round(file.size / 1024)) + ' KB) selected.';
        hint.style.color = '';
      }
    });
  });
})();
