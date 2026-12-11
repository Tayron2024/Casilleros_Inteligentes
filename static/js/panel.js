/* Sala del usuario: estado de casilleros, comandos y sincronización. */
(function () {
  'use strict';

  var grid = document.getElementById('locker-grid');
  if (!grid) {
    return;
  }

  var anime = window.anime;
  var reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var API = '/api';

  var els = {
    grid: grid,
    connection: document.getElementById('connection-badge'),
    refresh: document.getElementById('refresh-btn'),
    free: document.getElementById('metric-free'),
    busy: document.getElementById('metric-busy'),
    mine: document.getElementById('metric-mine'),
    clock: document.getElementById('clock'),
    title: document.getElementById('detail-title'),
    badge: document.getElementById('detail-badge'),
    text: document.getElementById('detail-text'),
    warn: document.getElementById('detail-warn'),
    codeBox: document.getElementById('code-box'),
    codeValue: document.getElementById('code-value'),
    primary: document.getElementById('primary-action'),
    release: document.getElementById('release-action'),
    syncNumber: document.getElementById('sync-number'),
    syncCode: document.getElementById('sync-code'),
    syncBtn: document.getElementById('sync-btn'),
    syncMsg: document.getElementById('sync-msg'),
    activity: document.getElementById('activity-list'),
    toast: document.getElementById('toast'),
  };

  var state = {
    lockers: [],
    me: null,
    activity: [],
    selected: null,
    codes: {},
    busy: false,
    toastTimer: null,
    pollTimer: null,
  };

  var ACTION_LABELS = {
    reserve: 'Reservaste el casillero',
    release: 'Liberaste el casillero',
    sync: 'Sincronizaste el casillero',
    command_open: 'Solicitaste abrir el casillero',
    command_close: 'Solicitaste cerrar el casillero',
    device_ack: 'El dispositivo confirmó el comando',
    device_opened: 'El casillero se abrió',
    device_closed: 'El casillero se cerró',
    command_timeout: 'El comando expiró sin respuesta',
    pin_locked: 'PIN bloqueado temporalmente',
    assign: 'El administrador asignó el casillero',
    create_locker: 'Se creó un casillero',
    delete_locker: 'Se eliminó un casillero',
    create_user: 'Se creó un usuario',
    delete_user: 'Se eliminó un usuario',
  };

  // La API usa estados en español: libre, ocupado y tuyo.
  var STATE_LABEL = { libre: 'Libre', ocupado: 'Ocupado', tuyo: 'Tuyo' };
  var STATE_COLOR = {
    libre: '#2DD4BF',
    ocupado: '#5B7390',
    tuyo: '#7C8CFF',
  };

  function csrfToken() {
    var meta = document.querySelector('meta[name="csrf-token"]');
    if (meta && meta.content && meta.content !== 'NOTPROVIDED') {
      return meta.content;
    }
    var match = document.cookie.match(/(^|;\s*)csrftoken=([^;]+)/);
    return match ? decodeURIComponent(match[2]) : '';
  }

  function api(path, options) {
    options = options || {};
    var headers = {
      Accept: 'application/json',
      'X-Requested-With': 'XMLHttpRequest',
    };
    var init = {
      method: options.method || 'GET',
      headers: headers,
      credentials: 'same-origin',
    };
    if (options.body !== undefined) {
      headers['Content-Type'] = 'application/json';
      headers['X-CSRFToken'] = csrfToken();
      init.body = JSON.stringify(options.body);
    }
    return fetch(API + path, init).then(function (response) {
      return response
        .json()
        .catch(function () {
          return { ok: false, error: 'Respuesta inválida del servidor.' };
        })
        .then(function (data) {
          return { status: response.status, data: data };
        });
    });
  }

  function pad(number) {
    return String(number).padStart(2, '0');
  }

  function selectedLocker() {
    for (var i = 0; i < state.lockers.length; i += 1) {
      if (state.lockers[i].number === state.selected) {
        return state.lockers[i];
      }
    }
    return null;
  }

  function hasLocker() {
    return Boolean(state.me && state.me.locker);
  }

  function showToast(message, kind) {
    if (!els.toast) {
      return;
    }
    els.toast.textContent = message;
    els.toast.className = 'toast show' + (kind ? ' ' + kind : '');
    window.clearTimeout(state.toastTimer);
    state.toastTimer = window.setTimeout(function () {
      els.toast.className = 'toast';
    }, 3800);
  }

  function setConnection(online) {
    if (!els.connection) {
      return;
    }
    els.connection.textContent = online ? 'En línea' : 'Sin conexión';
    els.connection.style.setProperty('--c', online ? '#2DD4BF' : '#F87171');
    els.connection.title = online
      ? 'Datos actualizados desde el servidor'
      : 'No se pudo consultar el servidor';
  }

  function setBusy(value) {
    state.busy = value;
    if (els.primary) {
      els.primary.disabled = value;
    }
    if (els.release) {
      els.release.disabled = value;
    }
    renderDetail();
  }

  /* ---------------- Escena ---------------- */
  function pose(open) {
    var door = document.getElementById('mini-door');
    var handle = document.getElementById('mini-handle');
    var bolt = document.getElementById('mini-bolt');
    var light = document.getElementById('mini-light');
    var led = document.getElementById('mini-led');
    var shake = document.getElementById('mini-shake');
    if (!door) {
      return;
    }
    if (!anime || reduce) {
      door.style.transform = 'rotateY(' + (open ? -100 : 0) + 'deg)';
      handle.style.transform = 'rotate(' + (open ? 35 : 0) + 'deg)';
      bolt.style.transform = 'translateX(' + (open ? -24 : 0) + 'px)';
      light.style.opacity = open ? '0.85' : '0';
      led.style.color = open ? '#2DD4BF' : '#5B7390';
      if (shake) {
        shake.style.transform = '';
      }
      return;
    }
    anime.remove(['#mini-door', '#mini-handle', '#mini-bolt', '#mini-light', '#mini-shake']);
    anime.set('#mini-door', { rotateY: open ? -100 : 0 });
    anime.set('#mini-handle', { rotate: open ? 35 : 0 });
    anime.set('#mini-bolt', { translateX: open ? -24 : 0 });
    anime.set('#mini-light', { opacity: open ? 0.85 : 0, scale: open ? 1.4 : 1 });
    anime.set('#mini-shake', { translateX: 0, rotateZ: 0 });
    led.style.color = open ? '#2DD4BF' : '#5B7390';
  }

  function animateOpen() {
    if (!anime || reduce) {
      pose(true);
      return;
    }
    anime
      .timeline({ easing: 'easeOutCubic' })
      .add({ targets: '#mini-led', color: '#2DD4BF', duration: 260 })
      .add({ targets: '#mini-bolt', translateX: -24, duration: 280 }, '+=60')
      .add(
        {
          targets: '#mini-handle',
          rotate: 35,
          duration: 420,
          easing: 'easeInOutCubic',
        },
        '+=40'
      )
      .add(
        {
          targets: '#mini-door',
          rotateY: -100,
          duration: 900,
          easing: 'easeInOutCubic',
        },
        '+=60'
      )
      .add(
        {
          targets: '#mini-light',
          opacity: [0, 0.85],
          scale: [0.7, 1.4],
          duration: 800,
          easing: 'easeOutQuad',
        },
        '-=600'
      );
  }

  function animateClose() {
    if (!anime || reduce) {
      pose(false);
      return;
    }
    anime
      .timeline({ easing: 'easeInOutCubic' })
      .add({ targets: '#mini-light', opacity: 0, duration: 400 })
      .add({ targets: '#mini-door', rotateY: 0, duration: 800 }, '-=250')
      .add(
        {
          targets: '#mini-handle',
          rotate: 0,
          duration: 500,
          easing: 'easeOutElastic(1, .7)',
        },
        '-=220'
      )
      .add({ targets: '#mini-bolt', translateX: 0, duration: 260 }, '-=380')
      .add({ targets: '#mini-led', color: '#5B7390', duration: 420 }, '-=300');
  }

  function deny() {
    if (!anime || reduce) {
      var led = document.getElementById('mini-led');
      if (led) {
        led.style.color = '#F87171';
        window.setTimeout(function () {
          led.style.color = '#5B7390';
        }, 900);
      }
      return;
    }
    anime({
      targets: '#mini-led',
      color: ['#F87171', '#5B7390'],
      duration: 900,
      easing: 'easeOutQuad',
    });
    anime({
      targets: '#mini-shake',
      translateX: [0, -6, 5, -3, 1, 0],
      rotateZ: [0, -0.5, 0.5, -0.2, 0],
      duration: 460,
      easing: 'easeOutQuad',
    });
    anime({
      targets: '#mini-handle',
      rotate: [0, 14, 0],
      duration: 520,
      easing: 'easeOutElastic(1, .6)',
    });
  }

  function pulse() {
    if (!anime || reduce) {
      return;
    }
    anime({
      targets: '#mini-led',
      color: ['#5B7390', '#2DD4BF', '#5B7390'],
      duration: 900,
      easing: 'easeInOutSine',
    });
    anime({
      targets: '#mini-handle',
      rotate: [0, 9, 0],
      duration: 800,
      easing: 'easeInOutSine',
    });
  }

  /* ---------------- Render ---------------- */
  function createTile(number) {
    var tile = document.createElement('button');
    tile.type = 'button';
    tile.className = 'tile';
    tile.dataset.number = String(number);
    tile.setAttribute('aria-pressed', 'false');

    var led = document.createElement('span');
    led.className = 'tile-led';
    led.setAttribute('aria-hidden', 'true');

    var num = document.createElement('span');
    num.className = 'tile-number';
    num.textContent = pad(number);

    var label = document.createElement('span');
    label.className = 'tile-state';
    label.textContent = '—';

    tile.appendChild(led);
    tile.appendChild(num);
    tile.appendChild(label);
    tile.addEventListener('click', function () {
      selectLocker(number);
    });
    return tile;
  }

  function renderGrid() {
    grid.setAttribute('aria-busy', 'false');
    var empty = grid.querySelector('.empty');
    if (empty) {
      empty.remove();
    }
    if (!state.lockers.length) {
      var message = document.createElement('p');
      message.className = 'empty';
      message.textContent = 'No hay casilleros registrados.';
      grid.appendChild(message);
      return;
    }

    var existing = {};
    Array.prototype.forEach.call(grid.querySelectorAll('.tile'), function (tile) {
      existing[tile.dataset.number] = tile;
    });

    state.lockers.forEach(function (locker) {
      var tile = existing[String(locker.number)];
      if (!tile) {
        tile = createTile(locker.number);
        grid.appendChild(tile);
      }
      var open = locker.mine && locker.door_state === 'open';
      tile.className =
        'tile is-' +
        (locker.state === 'libre'
          ? 'free'
          : locker.state === 'tuyo'
          ? 'mine'
          : 'busy') +
        (open ? ' is-open' : '') +
        (state.selected === locker.number ? ' is-selected' : '');
      tile.setAttribute(
        'aria-pressed',
        state.selected === locker.number ? 'true' : 'false'
      );
      var suffix = open ? ', puerta abierta' : '';
      if (locker.mine && locker.claimed === false) {
        suffix += ', pendiente de sincronizar';
      }
      tile.setAttribute(
        'aria-label',
        'Casillero ' +
          pad(locker.number) +
          ', ' +
          STATE_LABEL[locker.state] +
          suffix
      );
      tile.querySelector('.tile-state').textContent =
        locker.state === 'tuyo'
          ? open
            ? 'Abierto'
            : locker.claimed === false
            ? 'Sincroniza'
            : 'Tuyo'
          : STATE_LABEL[locker.state];
      delete existing[String(locker.number)];
    });

    Object.keys(existing).forEach(function (number) {
      existing[number].remove();
    });
  }

  function renderMetrics() {
    var free = 0;
    var busy = 0;
    var mine = 0;
    state.lockers.forEach(function (locker) {
      if (locker.state === 'libre') {
        free += 1;
      } else if (locker.state === 'ocupado') {
        busy += 1;
      } else if (locker.state === 'tuyo') {
        mine += 1;
      }
    });
    if (els.free) {
      els.free.textContent = String(free);
    }
    if (els.busy) {
      els.busy.textContent = String(busy);
    }
    if (els.mine) {
      els.mine.textContent = String(mine);
    }
  }

  function renderDetail() {
    var locker = selectedLocker();
    if (!locker) {
      els.title.textContent = 'Selecciona un casillero';
      els.badge.className = 'badge hidden';
      els.text.textContent = 'Toca uno de la lista para ver sus opciones.';
      els.warn.className = 'warn hidden';
      els.codeBox.className = 'code-box hidden';
      els.primary.textContent = 'Selecciona un casillero';
      els.primary.disabled = true;
      els.release.className = 'btn btn-ghost hidden';
      pose(false);
      return;
    }

    var open = locker.mine && locker.door_state === 'open';
    var badgeColor = open ? '#FBBF24' : STATE_COLOR[locker.state];

    els.title.textContent = 'Casillero ' + pad(locker.number);
    els.badge.className = 'badge';
    els.badge.style.setProperty('--c', badgeColor);
    els.badge.textContent = open ? 'Abierto' : STATE_LABEL[locker.state];

    if (locker.state === 'libre') {
      els.text.textContent = 'Disponible. Resérvalo para obtener tu código.';
    } else if (locker.state === 'ocupado') {
      els.text.textContent = 'No está disponible para ti.';
    } else if (locker.claimed === false) {
      els.text.textContent =
        'Está asignado a tu cuenta, pero falta vincularlo con tu código.';
    } else if (open) {
      els.text.textContent = 'Tu casillero está abierto.';
    } else {
      els.text.textContent = 'Tu casillero está cerrado y seguro.';
    }

    var warn = '';
    if (locker.state === 'ocupado') {
      warn = 'Este casillero está ocupado por otra persona.';
    } else if (locker.state === 'libre' && hasLocker()) {
      warn =
        'Ya tienes el casillero ' +
        pad(state.me.locker.number) +
        '. Libéralo si quieres elegir otro.';
    }
    els.warn.textContent = warn;
    els.warn.className = 'warn' + (warn ? '' : ' hidden');

    var code = state.codes[locker.number];
    if (code && locker.mine) {
      els.codeValue.textContent = code;
      els.codeBox.className = 'code-box';
    } else {
      els.codeBox.className = 'code-box hidden';
    }

    var label = 'Casillero no disponible';
    var disabled = state.busy || locker.state === 'ocupado';
    if (state.busy) {
      label = 'Procesando…';
    } else if (locker.state === 'libre') {
      if (hasLocker()) {
        label = 'Ya tienes un casillero';
        disabled = true;
      } else {
        label = 'Reservar y obtener código';
      }
    } else if (locker.state === 'tuyo') {
      if (locker.claimed === false) {
        label = 'Sincronizar casillero';
      } else {
        label = open ? 'Cerrar casillero' : 'Abrir casillero';
      }
    }
    els.primary.textContent = label;
    els.primary.disabled = disabled;
    els.release.className = 'btn btn-ghost' + (locker.mine ? '' : ' hidden');
    els.release.disabled = state.busy;
    pose(open);
  }

  function renderActivity() {
    if (!els.activity) {
      return;
    }
    if (!state.activity.length) {
      els.activity.innerHTML =
        '<li class="empty">Todavía no hay actividad.</li>';
      return;
    }
    els.activity.textContent = '';
    state.activity.forEach(function (entry) {
      var li = document.createElement('li');
      var dot = document.createElement('span');
      dot.className = 'dot';
      var color =
        entry.role === 'device'
          ? '#FBBF24'
          : entry.role === 'admin'
          ? '#7C8CFF'
          : entry.action.indexOf('command') === 0
          ? '#2DD4BF'
          : '#5B7390';
      dot.style.setProperty('--c', color);

      var text = document.createElement('span');
      text.className = 'txt';
      var label = ACTION_LABELS[entry.action] || entry.action;
      text.textContent =
        label + (entry.locker ? ' · Nº ' + pad(entry.locker) : '');

      var detail = document.createElement('em');
      detail.textContent = entry.role === 'device' ? 'Dispositivo' : 'Tu cuenta';
      text.appendChild(detail);

      var time = document.createElement('time');
      time.dateTime = entry.created_at;
      time.textContent = formatTime(entry.created_at);

      li.appendChild(dot);
      li.appendChild(text);
      li.appendChild(time);
      els.activity.appendChild(li);
    });
  }

  function formatTime(iso) {
    var date = new Date(iso);
    if (Number.isNaN(date.getTime())) {
      return '';
    }
    return date.toLocaleTimeString('es', {
      hour: '2-digit',
      minute: '2-digit',
    });
  }

  function render() {
    renderMetrics();
    renderGrid();
    renderDetail();
    renderActivity();
  }

  /* ---------------- Carga de datos ---------------- */
  function loadAll(options) {
    options = options || {};
    return Promise.all([
      api('/lockers/'),
      api('/me/'),
      api('/activity/?limit=20'),
    ])
      .then(function (results) {
        var lockers = results[0];
        var me = results[1];
        var activity = results[2];

        if (lockers.status === 401 || me.status === 401) {
          window.location.assign(
            '/login/?next=' + encodeURIComponent(window.location.pathname)
          );
          return;
        }
        if (!lockers.data.ok) {
          throw new Error(lockers.data.error || 'No se pudieron cargar los casilleros.');
        }

        state.lockers = lockers.data.lockers || [];
        state.me = me.data.ok ? me.data : null;
        state.activity = activity.data.ok ? activity.data.activity || [] : [];

        if (
          state.selected !== null &&
          !state.lockers.some(function (locker) {
            return locker.number === state.selected;
          })
        ) {
          state.selected = null;
        }

        setConnection(true);
        render();
      })
      .catch(function (error) {
        setConnection(false);
        if (!options.silent) {
          showToast(error.message || 'No se pudo conectar con el servidor.', 'error');
        }
      });
  }

  function selectLocker(number) {
    state.selected = number;
    var locker = selectedLocker();
    render();
    if (locker) {
      pose(locker.mine && locker.door_state === 'open');
      if (locker.state === 'ocupado') {
        deny();
      } else if (!anime || reduce) {
        /* sin animación adicional */
      } else {
        anime({
          targets: '#mini-locker',
          scale: [0.97, 1],
          opacity: [0.75, 1],
          duration: 320,
          easing: 'easeOutCubic',
        });
      }
    }
  }

  /* ---------------- Acciones ---------------- */
  function reserve(locker) {
    setBusy(true);
    api('/lockers/' + locker.number + '/reserve/', { method: 'POST' })
      .then(function (result) {
        if (!result.data.ok) {
          showToast(result.data.error || 'No se pudo reservar.', 'error');
          deny();
          return;
        }
        state.codes[locker.number] = result.data.code;
        state.selected = locker.number;
        showToast(
          'Reservaste el casillero ' +
            pad(locker.number) +
            '. Tu código es ' +
            result.data.code +
            '.',
          'ok'
        );
        pulse();
        return loadAll({ silent: true });
      })
      .catch(function () {
        showToast('No se pudo reservar el casillero.', 'error');
      })
      .then(function () {
        setBusy(false);
      });
  }

  function pollCommand(requestId, action) {
    var attempts = 0;

    function finish(ok, message) {
      if (ok) {
        if (action === 'open') {
          animateOpen();
          showToast('Casillero abierto.', 'ok');
        } else {
          animateClose();
          showToast('Casillero cerrado.', 'ok');
        }
        // Deja correr la animación antes de refrescar: si se recarga el
        // estado de inmediato, la puerta salta a su posición final.
        window.setTimeout(
          function () {
            loadAll({ silent: true }).then(function () {
              setBusy(false);
            });
          },
          reduce ? 0 : 900
        );
        return;
      }

      setBusy(false);
      showToast(message || 'El comando no se completó.', 'error');
      if (action === 'open') {
        deny();
      }
      loadAll({ silent: true });
    }

    function tick() {
      api('/commands/' + requestId + '/')
        .then(function (result) {
          if (!result.data.ok) {
            finish(false, result.data.error);
            return;
          }
          var status = result.data.command.status;
          if (status === 'pending' && attempts < 24) {
            attempts += 1;
            window.setTimeout(tick, 500);
            return;
          }
          if (status === 'acked') {
            finish(true);
            return;
          }
          finish(
            false,
            status === 'timeout'
              ? 'El dispositivo no respondió a tiempo.'
              : 'El dispositivo rechazó el comando.'
          );
        })
        .catch(function () {
          finish(false, 'No se pudo consultar el estado del comando.');
        });
    }

    tick();
  }

  function sendCommand(locker, action) {
    setBusy(true);
    showToast(action === 'open' ? 'Enviando apertura…' : 'Enviando cierre…');
    api('/lockers/' + locker.number + '/' + action + '/', { method: 'POST' })
      .then(function (result) {
        if (!result.data.ok) {
          setBusy(false);
          showToast(result.data.error || 'No se pudo enviar el comando.', 'error');
          if (action === 'open') {
            deny();
          }
          return;
        }
        pollCommand(result.data.command.request_id, action);
      })
      .catch(function () {
        setBusy(false);
        showToast('No se pudo enviar el comando.', 'error');
      });
  }

  function release(locker) {
    var confirmed = window.confirm(
      '¿Liberar el casillero ' +
        pad(locker.number) +
        '? Dejarás de tener acceso hasta que lo reserves de nuevo.'
    );
    if (!confirmed) {
      return;
    }
    setBusy(true);
    api('/lockers/' + locker.number + '/release/', { method: 'POST' })
      .then(function (result) {
        if (!result.data.ok) {
          showToast(result.data.error || 'No se pudo liberar.', 'error');
          return;
        }
        delete state.codes[locker.number];
        showToast('Casillero liberado.', 'ok');
        return loadAll({ silent: true });
      })
      .catch(function () {
        showToast('No se pudo liberar el casillero.', 'error');
      })
      .then(function () {
        setBusy(false);
      });
  }

  function syncMessage(message, kind) {
    if (!els.syncMsg) {
      return;
    }
    els.syncMsg.textContent = message || '';
    els.syncMsg.className = 'sync-msg' + (kind ? ' ' + kind : '');
  }

  function focusSync(locker) {
    els.syncNumber.value = String(locker.number);
    els.syncCode.focus();
    syncMessage('Escribe el código de 4 dígitos que recibiste.', '');
    showToast('Completa el código para vincular el casillero.');
  }

  function syncLocker() {
    var number = parseInt(els.syncNumber.value, 10);
    var code = els.syncCode.value.trim();

    if (!number || number < 1) {
      syncMessage('Indica el número de casillero.', 'error');
      els.syncNumber.focus();
      return;
    }
    if (!/^\d{4}$/.test(code)) {
      syncMessage('El código debe tener 4 dígitos.', 'error');
      els.syncCode.focus();
      return;
    }

    els.syncBtn.disabled = true;
    syncMessage('Comprobando…', '');
    api('/sync/', { method: 'POST', body: { number: number, code: code } })
      .then(function (result) {
        if (!result.data.ok) {
          syncMessage(result.data.error || 'No se pudo vincular.', 'error');
          deny();
          return;
        }
        state.selected = number;
        els.syncNumber.value = '';
        els.syncCode.value = '';
        syncMessage('Casillero vinculado correctamente.', 'ok');
        showToast('Casillero vinculado.', 'ok');
        pulse();
        return loadAll({ silent: true });
      })
      .catch(function () {
        syncMessage('No se pudo vincular el casillero.', 'error');
      })
      .then(function () {
        els.syncBtn.disabled = false;
      });
  }

  /* ---------------- Eventos ---------------- */
  if (els.primary) {
    els.primary.addEventListener('click', function () {
      var locker = selectedLocker();
      if (!locker || state.busy) {
        return;
      }
      if (locker.state === 'libre') {
        reserve(locker);
      } else if (locker.state === 'tuyo') {
        if (locker.claimed === false) {
          focusSync(locker);
        } else {
          sendCommand(locker, locker.door_state === 'open' ? 'close' : 'open');
        }
      } else {
        deny();
      }
    });
  }

  if (els.release) {
    els.release.addEventListener('click', function () {
      var locker = selectedLocker();
      if (!locker || !locker.mine || state.busy) {
        return;
      }
      release(locker);
    });
  }

  if (els.syncBtn) {
    els.syncBtn.addEventListener('click', syncLocker);
  }

  if (els.syncCode) {
    els.syncCode.addEventListener('input', function () {
      els.syncCode.value = els.syncCode.value.replace(/\D/g, '').slice(0, 4);
    });
    els.syncCode.addEventListener('keydown', function (event) {
      if (event.key === 'Enter') {
        event.preventDefault();
        syncLocker();
      }
    });
  }

  if (els.refresh) {
    els.refresh.addEventListener('click', function () {
      loadAll().then(function () {
        showToast('Estado actualizado.', 'ok');
      });
    });
  }

  function tickClock() {
    if (!els.clock) {
      return;
    }
    els.clock.textContent = new Date().toLocaleTimeString('es', {
      hour: '2-digit',
      minute: '2-digit',
    });
  }

  function init() {
    tickClock();
    window.setInterval(tickClock, 1000);
    loadAll();

    state.pollTimer = window.setInterval(function () {
      if (!state.busy && document.visibilityState === 'visible') {
        loadAll({ silent: true });
      }
    }, 3000);

    document.addEventListener('visibilitychange', function () {
      if (document.visibilityState === 'visible') {
        loadAll({ silent: true });
      }
    });

    if (anime && !reduce) {
      anime({
        targets: '.page-head, .meters, .panel-layout > div > .card, .detail-card',
        opacity: [0, 1],
        translateY: [16, 0],
        duration: 600,
        delay: anime.stagger(70),
        easing: 'easeOutCubic',
      });
      anime({
        targets: '#mini-float',
        translateY: [0, -6],
        duration: 3200,
        direction: 'alternate',
        loop: true,
        easing: 'easeInOutSine',
      });
    }
  }

  init();
})();
