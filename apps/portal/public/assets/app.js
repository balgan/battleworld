/* Portal front-end helpers. */
(function () {
  'use strict';

  // Reveal / hide masked values.
  Array.prototype.forEach.call(document.querySelectorAll('.secret'), function (el) {
    var button = el.querySelector('button');
    var text = el.querySelector('span');
    if (!button || !text) { return; }
    var masked = text.textContent;
    button.addEventListener('click', function () {
      var hidden = button.textContent === 'Show';
      text.textContent = hidden ? el.getAttribute('data-secret') : masked;
      button.textContent = hidden ? 'Hide' : 'Show';
    });
  });

  // Close the mobile navigation when the backdrop is tapped.
  document.addEventListener('click', function (event) {
    if (document.body.classList.contains('nav-open') && !event.target.closest('#sidebar') && !event.target.closest('.menu-toggle')) {
      document.body.classList.remove('nav-open');
    }
  });

  // Card number spacing while typing.
  var card = document.getElementById('card_number');
  if (card) {
    card.addEventListener('input', function () {
      var digits = card.value.replace(/\D/g, '').slice(0, 19);
      card.value = digits.replace(/(.{4})/g, '$1 ').trim();
    });
  }
})();
