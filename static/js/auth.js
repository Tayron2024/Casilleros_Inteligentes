/* Acceso y registro: envío JSON con respaldo de formulario y animaciones. */
(function () {
  'use strict';

  var form =
    document.getElementById('login-form') ||
    document.getElementById('register-form');
  if (!form) {
    return;
  }

  var submit = document.getElementById('auth-submit');
  var errorBox = document.getElementById('client-error');
  var password = form.querySelector('input[name="password"]');
  var password1 = form.querySelector('input[name="password1"]');
  var password2 = form.querySelector('input[name="password2"]');
  var dots = document.querySelectorAll('#locker-pin i');
  var reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var anime = window.anime;
  var busy = false;
  var lockedUntil = 0;
  var lockTimer = null;
  var defaultLabel = submit ? submit.textContent.trim() : 'Entrar';

  function csrfToken() {
    var meta = document.querySelector('meta[name="csrf-token"]');
    if (meta && meta.content && meta.content !== 'NOTPROVIDED') {
      return meta.content;
    }
    var match = document.cookie.match(/(^|;\s*)csrftoken=([^;]+)/);
    return match ? decodeURIComponent(match[2]) : '';
  }

  function setError(message) {
    if (!errorBox) {
      return;
    }
    errorBox.textContent = message || '';
    errorBox.classList.toggle('hidden', !message);
  }

  function setBusy(value, label) {
    busy = value;
    if (!submit) {
      return;
    }
    submit.disabled = value || Date.now() < lockedUntil;
    submit.textContent = label || defaultLabel;
    submit.setAttribute('aria-busy', value ? 'true' : 'false');
  }

  function lock(seconds) {
    lockedUntil = Date.now() + seconds * 1000;
    if (!submit) {
      return;
    }
    submit.disabled = true;
    window.clearInterval(lockTimer);
    lockTimer = window.setInterval(function () {
      var remaining = Math.ceil((lockedUntil - Date.now()) / 1000);
      if (remaining <= 0) {
        window.clearInterval(lockTimer);
        lockTimer = null;
        lockedUntil = 0;
        submit.disabled = false;
        submit.textContent = defaultLabel;
        return;
      }
      submit.textContent = 'Espera ' + remaining + ' s';
    }, 250);
  }

  function setLed(color) {
    var led = document.getElementById('locker-led');
    if (led) {
      led.style.color = color;
    }
  }

  function syncDots(value) {
    if (!dots.length) {
      return;
    }
    for (var i = 0; i < dots.length; i += 1) {
      dots[i].classList.toggle('on', i < value.length);
    }
  }

  function playError() {
    var pin = document.getElementById('locker-pin');
    if (pin) {
      pin.classList.add('bad');
      window.setTimeout(function () {
        pin.classList.remove('bad');
      }, 1500);
    }
    if (!anime || reduce) {
      setLed('#F87171');
      window.setTimeout(function () {
        setLed('#5B7390');
      }, 900);
      return;
    }
    anime({
      targets: '#locker-led',
      color: ['#F87171', '#5B7390', '#F87171', '#5B7390'],
      duration: 900,
      easing: 'easeInOutQuad',
    });
    anime({
      targets: '#locker-shake',
      translateX: [0, -8, 7, -5, 3, 0],
      rotateZ: [0, -0.5, 0.5, -0.2, 0],
      duration: 520,
      easing: 'easeOutQuad',
    });
    anime({
      targets: '#locker-door',
      rotateY: [0, 2, -2, 0],
      duration: 420,
      easing: 'easeOutQuad',
    });
  }

  function playSuccess(redirect) {
    setBusy(true, 'Entrando…');
    if (!anime || reduce) {
      window.location.assign(redirect);
      return;
    }
    anime({
      targets: '#locker-led',
      color: '#2DD4BF',
      duration: 300,
      easing: 'easeOutQuad',
    });
    anime({
      targets: '#locker-bolt',
      translateX: 26,
      duration: 300,
      easing: 'easeOutCubic',
    });
    anime({
      targets: '#locker-handle',
      rotate: 35,
      duration: 400,
      easing: 'easeOutCubic',
    });
    anime({
      targets: '#locker-door',
      rotateY: -100,
      duration: 900,
      easing: 'easeOutCubic',
    });
    anime({
      targets: '#locker-light',
      opacity: [0, 0.85],
      scale: [0.5, 1.8],
      duration: 900,
      easing: 'easeOutCubic',
    });
    window.setTimeout(function () {
      window.location.assign(redirect);
    }, 950);
  }

  form.addEventListener('submit', function (event) {
    event.preventDefault();

    if (busy || Date.now() < lockedUntil) {
      return;
    }

    if (password1 && password2 && password1.value !== password2.value) {
      setError('Las contraseñas no coinciden.');
      playError();
      password2.focus();
      return;
    }

    setError('');
    setBusy(true, 'Comprobando…');

    fetch(form.action, {
      method: 'POST',
      body: new FormData(form),
      credentials: 'same-origin',
      headers: {
        'X-CSRFToken': csrfToken(),
        'X-Requested-With': 'XMLHttpRequest',
        Accept: 'application/json',
      },
    })
      .then(function (response) {
        return response
          .json()
          .then(function (data) {
            return { response: response, data: data };
          })
          .catch(function () {
            return { response: response, data: null };
          });
      })
      .then(function (result) {
        if (!result.data) {
          // Sin JSON (por ejemplo, un error de infraestructura): envío clásico.
          HTMLFormElement.prototype.submit.call(form);
          return;
        }

        if (result.data.ok) {
          playSuccess(result.data.redirect || '/');
          return;
        }

        setBusy(false);
        var message =
          result.data.error || 'No se pudo completar la operación.';
        setError(message);
        if (result.response.status === 429) {
          lock(10);
        }
        playError();
      })
      .catch(function () {
        setBusy(false);
        setError('No hay conexión con el servidor. Inténtalo de nuevo.');
        playError();
      });
  });

  Array.prototype.forEach.call(
    document.querySelectorAll('.password-toggle'),
    function (button) {
      button.addEventListener('click', function () {
        var input = document.getElementById(button.dataset.target);
        if (!input) {
          return;
        }
        var show = input.type === 'password';
        input.type = show ? 'text' : 'password';
        button.setAttribute('aria-pressed', show ? 'true' : 'false');
        button.setAttribute(
          'aria-label',
          show ? 'Ocultar contraseña' : 'Mostrar contraseña'
        );
        input.focus();
      });
    }
  );

  var observed = password || password1;
  if (observed) {
    observed.addEventListener('input', function () {
      syncDots(observed.value);
    });
  }

  // Animación de entrada discreta.
  if (anime && !reduce) {
    anime({
      targets: '.auth-card',
      opacity: [0, 1],
      translateY: [16, 0],
      duration: 700,
      easing: 'easeOutCubic',
    });
    anime({
      targets: '#locker-scene',
      opacity: [0, 1],
      translateY: [18, 0],
      duration: 900,
      easing: 'easeOutCubic',
    });
    anime({
      targets: '#locker-float',
      translateY: [0, -8],
      duration: 3400,
      direction: 'alternate',
      loop: true,
      easing: 'easeInOutSine',
    });
  }
})();
