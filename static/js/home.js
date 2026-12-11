/* Animaciones de la página pública de inicio. */
(function () {
  'use strict';

  var reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var anime = window.anime;

  if (!anime || reduce) {
    return;
  }

  var copy = document.querySelector('.hero-copy');
  if (copy) {
    anime({
      targets: copy.children,
      opacity: [0, 1],
      translateY: [18, 0],
      duration: 700,
      delay: anime.stagger(90),
      easing: 'easeOutCubic',
    });
  }

  anime({
    targets: '.hero-locker',
    translateY: [0, -10],
    duration: 3200,
    direction: 'alternate',
    loop: true,
    easing: 'easeInOutSine',
  });

  anime({
    targets: '.hero-led',
    opacity: [0.55, 1],
    duration: 1600,
    direction: 'alternate',
    loop: true,
    easing: 'easeInOutSine',
  });
})();
