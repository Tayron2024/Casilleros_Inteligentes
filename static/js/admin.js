/* Panel de administración: casilleros, usuarios y actividad. */
(function () {
  'use strict';

  var lockersBody = document.getElementById('lockers-body');
  if (!lockersBody) {
    return;
  }

  var anime = window.anime;
  var reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var API = '/api';

  var els = {
    lockersBody: lockersBody,
    usersBody: document.getElementById('users-body'),
    activity: document.getElementById('admin-activity'),
    total: document.getElementById('metric-total'),
    free: document.getElementById('metric-free'),
    busy: document.getElementById('metric-busy'),
    users: document.getElementById('metric-users'),
    connection: document.getElementById('connection-badge'),
    refresh: document.getElementById('refresh-btn'),
    addLocker: document.getElementById('add-locker-form'),
    newLocker: document.getElementById('new-locker-number'),
    addUser: document.getElementById('add-user-form'),
    newUsername: document.getElementById('new-username'),
    newEmail: document.getElementById('new-email'),
    newPassword: document.getElementById('new-password'),
    newStaff: document.getElementById('new-is-staff'),
    reveal: document.getElementById('code-reveal'),
    revealNumber: document.getElementById('code-reveal-number'),
    revealValue: document.getElementById('code-reveal-value'),
    copy: document.getElementById('code-copy'),
    toast: document.getElementById('toast'),
  };

  var state = {
    lockers: [],
    users: [],
    activity: [],
    tab: 'lockers',
    busy: false,
    toastTimer: null,
    revealTimer: null,
  };

  var ACTION_LABELS = {
    reserve: 'Reservó un casillero',
    release: 'Liberó un casillero',
    sync: 'Sincronizó un casillero',
    command_open: 'Solicitó abrir',
    command_close: 'Solicitó cerrar',
    device_ack: 'El dispositivo confirmó',
    device_opened: 'El casillero se abrió',
    device_closed: 'El casillero se cerró',
    command_timeout: 'Comando sin respuesta',
    pin_locked: 'PIN bloqueado',
    assign: 'Asignó un casillero',
    create_locker: 'Creó un casillero',
    delete_locker: 'Eliminó un casillero',
    create_user: 'Creó un usuario',
    delete_user: 'Eliminó un usuario',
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

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) {
      node.className = className;
    }
    if (text !== undefined) {
      node.textContent = text;
    }
    return node;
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
    }, 4200);
  }

  function setConnection(online) {
    if (!els.connection) {
      return;
    }
    els.connection.textContent = online ? 'En línea' : 'Sin conexión';
    els.connection.style.setProperty('--c', online ? '#2DD4BF' : '#F87171');
  }

  function formatTime(iso) {
    var date = new Date(iso);
    if (Number.isNaN(date.getTime())) {
      return '';
    }
    return date.toLocaleString('es', {
      dateStyle: 'short',
      timeStyle: 'short',
    });
  }

  function showCode(number, code) {
    if (!els.reveal) {
      return;
    }
    els.revealNumber.textContent = pad(number);
    els.revealValue.textContent = code;
    els.reveal.classList.remove('hidden');
    els.reveal.scrollIntoView({ behavior: reduce ? 'auto' : 'smooth', block: 'nearest' });
    window.clearTimeout(state.revealTimer);
    state.revealTimer = window.setTimeout(function () {
      els.reveal.classList.add('hidden');
    }, 60000);
  }

  function renderMeters() {
    var free = 0;
    var busy = 0;
    state.lockers.forEach(function (locker) {
      if (locker.owner) {
        busy += 1;
      } else {
        free += 1;
      }
    });
    if (els.total) {
      els.total.textContent = String(state.lockers.length);
    }
    if (els.free) {
      els.free.textContent = String(free);
    }
    if (els.busy) {
      els.busy.textContent = String(busy);
    }
    if (els.users) {
      els.users.textContent = String(state.users.length);
    }
  }

  function ownerSelect(locker) {
    var select = document.createElement('select');
    select.className = 'input';
    select.style.minWidth = '130px';
    select.style.minHeight = '36px';
    select.style.padding = '0 10px';
    select.dataset.action = 'owner';
    select.dataset.number = String(locker.number);
    select.setAttribute('aria-label', 'Usuario asignado al casillero ' + pad(locker.number));

    var empty = document.createElement('option');
    empty.value = '';
    empty.textContent = '— Sin asignar —';
    select.appendChild(empty);

    state.users.forEach(function (user) {
      var option = document.createElement('option');
      option.value = user.username;
      option.textContent = user.username;
      option.selected = user.username === locker.owner;
      select.appendChild(option);
    });
    return select;
  }

  function actionButton(label, action, number, kind) {
    var button = el('button', 'btn btn-sm ' + (kind || 'btn-ghost'), label);
    button.type = 'button';
    button.dataset.action = action;
    button.dataset.number = String(number);
    return button;
  }

  function renderLockers() {
    els.lockersBody.textContent = '';

    if (!state.lockers.length) {
      var emptyRow = document.createElement('tr');
      var emptyCell = el('td', 'muted', 'No hay casilleros registrados.');
      emptyCell.colSpan = 7;
      emptyRow.appendChild(emptyCell);
      els.lockersBody.appendChild(emptyRow);
      return;
    }

    state.lockers.forEach(function (locker) {
      var row = document.createElement('tr');

      row.appendChild(el('td', 'mono', pad(locker.number)));

      var stateCell = document.createElement('td');
      var badge = el(
        'span',
        'badge',
        locker.owner ? 'Ocupado' : 'Libre'
      );
      badge.style.setProperty('--c', locker.owner ? '#5B7390' : '#2DD4BF');
      stateCell.appendChild(badge);
      if (locker.owner && !locker.claimed) {
        stateCell.appendChild(el('span', 'pend', 'Pendiente de sincronizar'));
      }
      row.appendChild(stateCell);

      var ownerCell = document.createElement('td');
      ownerCell.appendChild(ownerSelect(locker));
      row.appendChild(ownerCell);

      row.appendChild(
        el(
          'td',
          locker.owner ? '' : 'muted',
          locker.owner ? (locker.claimed ? 'Sí' : 'No') : '—'
        )
      );

      var doorCell = document.createElement('td');
      doorCell.appendChild(
        el(
          'span',
          'badge',
          locker.door_state === 'open'
            ? 'Abierta'
            : locker.door_state === 'closed'
            ? 'Cerrada'
            : 'Desconocida'
        )
      );
      doorCell.firstChild.style.setProperty(
        '--c',
        locker.door_state === 'open'
          ? '#FBBF24'
          : locker.door_state === 'closed'
          ? '#2DD4BF'
          : '#5B7390'
      );
      row.appendChild(doorCell);

      var onlineCell = document.createElement('td');
      var onlineBadge = el(
        'span',
        'badge',
        locker.online ? 'En línea' : 'Sin conexión'
      );
      onlineBadge.style.setProperty('--c', locker.online ? '#2DD4BF' : '#F87171');
      onlineCell.appendChild(onlineBadge);
      row.appendChild(onlineCell);

      var actions = document.createElement('td');
      var group = el('div', 'row-actions');
      group.appendChild(actionButton('Nuevo código', 'regen', locker.number));
      if (locker.owner) {
        group.appendChild(
          actionButton('Liberar', 'release', locker.number, 'btn-danger')
        );
      }
      group.appendChild(
        actionButton('Eliminar', 'delete', locker.number, 'btn-danger')
      );
      actions.appendChild(group);
      row.appendChild(actions);

      els.lockersBody.appendChild(row);
    });
  }

  function renderUsers() {
    if (!els.usersBody) {
      return;
    }
    els.usersBody.textContent = '';
    var me = document.querySelector('.user-chip .name');
    var current = me ? me.textContent.trim() : '';

    if (!state.users.length) {
      var emptyRow = document.createElement('tr');
      var emptyCell = el('td', 'muted', 'No hay usuarios registrados.');
      emptyCell.colSpan = 5;
      emptyRow.appendChild(emptyCell);
      els.usersBody.appendChild(emptyRow);
      return;
    }

    state.users.forEach(function (user) {
      var row = document.createElement('tr');
      row.appendChild(el('td', '', user.username));
      row.appendChild(el('td', 'muted', user.email || '—'));

      var roleCell = document.createElement('td');
      var role = el(
        'span',
        'badge',
        user.is_staff ? 'Administrador' : 'Usuario'
      );
      role.style.setProperty('--c', user.is_staff ? '#7C8CFF' : '#2DD4BF');
      roleCell.appendChild(role);
      row.appendChild(roleCell);

      row.appendChild(
        el('td', user.locker ? 'mono' : 'muted', user.locker ? pad(user.locker) : '—')
      );

      var actions = document.createElement('td');
      if (user.username === current) {
        actions.appendChild(el('span', 'muted', 'Tu cuenta'));
      } else {
        var button = actionButton('Eliminar', 'delete-user', user.id, 'btn-danger');
        button.dataset.username = user.username;
        actions.appendChild(button);
      }
      row.appendChild(actions);

      els.usersBody.appendChild(row);
    });
  }

  function renderActivity() {
    if (!els.activity) {
      return;
    }
    els.activity.textContent = '';

    if (!state.activity.length) {
      els.activity.appendChild(el('li', 'empty', 'Sin actividad todavía.'));
      return;
    }

    state.activity.forEach(function (entry) {
      var li = document.createElement('li');
      var dot = el('span', 'dot');
      dot.style.setProperty(
        '--c',
        entry.role === 'device'
          ? '#FBBF24'
          : entry.role === 'admin'
          ? '#7C8CFF'
          : '#2DD4BF'
      );

      var text = el('span', 'txt');
      var label = ACTION_LABELS[entry.action] || entry.action;
      text.textContent = label + (entry.locker ? ' · Nº ' + pad(entry.locker) : '');
      var meta = [];
      if (entry.user) {
        meta.push(entry.user);
      }
      meta.push(entry.role);
      text.appendChild(el('em', '', meta.join(' · ')));

      var time = el('time', '', formatTime(entry.created_at));
      time.dateTime = entry.created_at;

      li.appendChild(dot);
      li.appendChild(text);
      li.appendChild(time);
      els.activity.appendChild(li);
    });
  }

  function render() {
    renderMeters();
    renderLockers();
    renderUsers();
    renderActivity();
  }

  function loadAll(options) {
    options = options || {};
    return Promise.all([
      api('/admin/lockers/'),
      api('/admin/users/'),
      api('/admin/activity/?limit=100'),
    ])
      .then(function (results) {
        var lockers = results[0];
        var users = results[1];
        var activity = results[2];

        if (lockers.status === 401 || lockers.status === 403) {
          window.location.assign(
            lockers.status === 401 ? '/login/?next=/gestion/' : '/sala/'
          );
          return;
        }
        if (!lockers.data.ok) {
          throw new Error(lockers.data.error || 'No se pudo cargar el panel.');
        }

        state.lockers = lockers.data.lockers || [];
        state.users = users.data.ok ? users.data.users || [] : [];
        state.activity = activity.data.ok ? activity.data.activity || [] : [];
        setConnection(true);
        render();
      })
      .catch(function (error) {
        setConnection(false);
        if (!options.silent) {
          showToast(error.message || 'No se pudo cargar el panel.', 'error');
        }
      });
  }

  function updateOwner(number, username) {
    if (state.busy) {
      return;
    }
    state.busy = true;
    api('/admin/lockers/' + number + '/', {
      method: 'PATCH',
      body: { owner: username || null },
    })
      .then(function (result) {
        if (!result.data.ok) {
          showToast(result.data.error || 'No se pudo asignar.', 'error');
          return loadAll({ silent: true });
        }
        if (result.data.code) {
          showCode(number, result.data.code);
          showToast(
            'Casillero ' + pad(number) + ' asignado. Código: ' + result.data.code,
            'ok'
          );
        } else {
          showToast('Asignación actualizada.', 'ok');
        }
        return loadAll({ silent: true });
      })
      .catch(function () {
        showToast('No se pudo actualizar la asignación.', 'error');
      })
      .then(function () {
        state.busy = false;
      });
  }

  function regenerate(number) {
    if (state.busy) {
      return;
    }
    state.busy = true;
    api('/admin/lockers/' + number + '/', {
      method: 'PATCH',
      body: { regenerate: true },
    })
      .then(function (result) {
        if (!result.data.ok) {
          showToast(result.data.error || 'No se pudo generar el código.', 'error');
          return;
        }
        if (result.data.code) {
          showCode(number, result.data.code);
          showToast('Nuevo código generado.', 'ok');
        } else {
          showToast('El casillero no tiene usuario asignado.', 'error');
        }
        return loadAll({ silent: true });
      })
      .catch(function () {
        showToast('No se pudo generar el código.', 'error');
      })
      .then(function () {
        state.busy = false;
      });
  }

  function releaseLocker(number) {
    if (
      !window.confirm(
        '¿Liberar el casillero ' +
          pad(number) +
          '? El usuario perderá el acceso.'
      )
    ) {
      return;
    }
    state.busy = true;
    api('/admin/lockers/' + number + '/', {
      method: 'PATCH',
      body: { owner: null },
    })
      .then(function (result) {
        if (!result.data.ok) {
          showToast(result.data.error || 'No se pudo liberar.', 'error');
          return;
        }
        showToast('Casillero liberado.', 'ok');
        return loadAll({ silent: true });
      })
      .catch(function () {
        showToast('No se pudo liberar el casillero.', 'error');
      })
      .then(function () {
        state.busy = false;
      });
  }

  function deleteLocker(number) {
    if (
      !window.confirm(
        '¿Eliminar el casillero ' +
          pad(number) +
          '? Esta acción no se puede deshacer.'
      )
    ) {
      return;
    }
    state.busy = true;
    api('/admin/lockers/' + number + '/', { method: 'DELETE' })
      .then(function (result) {
        if (!result.data.ok) {
          showToast(result.data.error || 'No se pudo eliminar.', 'error');
          return;
        }
        showToast('Casillero eliminado.', 'ok');
        return loadAll({ silent: true });
      })
      .catch(function () {
        showToast('No se pudo eliminar el casillero.', 'error');
      })
      .then(function () {
        state.busy = false;
      });
  }

  function deleteUser(id, username) {
    if (!window.confirm('¿Eliminar al usuario «' + username + '»?')) {
      return;
    }
    state.busy = true;
    api('/admin/users/' + id + '/', { method: 'DELETE' })
      .then(function (result) {
        if (!result.data.ok) {
          showToast(result.data.error || 'No se pudo eliminar.', 'error');
          return;
        }
        showToast('Usuario eliminado.', 'ok');
        return loadAll({ silent: true });
      })
      .catch(function () {
        showToast('No se pudo eliminar el usuario.', 'error');
      })
      .then(function () {
        state.busy = false;
      });
  }

  function setTab(name, focus) {
    state.tab = name;
    Array.prototype.forEach.call(document.querySelectorAll('.tab'), function (tab) {
      var active = tab.dataset.tab === name;
      tab.setAttribute('aria-selected', active ? 'true' : 'false');
      tab.tabIndex = active ? 0 : -1;
      if (active && focus) {
        tab.focus();
      }
    });
    Array.prototype.forEach.call(
      document.querySelectorAll('.tab-panel'),
      function (panel) {
        panel.hidden = panel.id !== 'panel-' + name;
      }
    );
    var panel = document.getElementById('panel-' + name);
    if (panel && anime && !reduce) {
      anime({
        targets: panel,
        opacity: [0, 1],
        translateY: [8, 0],
        duration: 320,
        easing: 'easeOutCubic',
      });
    }
  }

  /* ---------------- Eventos ---------------- */
  Array.prototype.forEach.call(document.querySelectorAll('.tab'), function (tab) {
    tab.addEventListener('click', function () {
      setTab(tab.dataset.tab);
    });
    tab.addEventListener('keydown', function (event) {
      var tabs = Array.prototype.slice.call(document.querySelectorAll('.tab'));
      var index = tabs.indexOf(tab);
      if (event.key === 'ArrowRight' || event.key === 'ArrowLeft') {
        event.preventDefault();
        var next =
          event.key === 'ArrowRight'
            ? (index + 1) % tabs.length
            : (index - 1 + tabs.length) % tabs.length;
        setTab(tabs[next].dataset.tab, true);
      }
    });
  });

  els.lockersBody.addEventListener('change', function (event) {
    var select = event.target.closest('[data-action="owner"]');
    if (!select) {
      return;
    }
    updateOwner(parseInt(select.dataset.number, 10), select.value);
  });

  els.lockersBody.addEventListener('click', function (event) {
    var button = event.target.closest('button[data-action]');
    if (!button) {
      return;
    }
    var number = parseInt(button.dataset.number, 10);
    if (button.dataset.action === 'regen') {
      regenerate(number);
    } else if (button.dataset.action === 'release') {
      releaseLocker(number);
    } else if (button.dataset.action === 'delete') {
      deleteLocker(number);
    }
  });

  if (els.usersBody) {
    els.usersBody.addEventListener('click', function (event) {
      var button = event.target.closest('button[data-action="delete-user"]');
      if (!button) {
        return;
      }
      deleteUser(parseInt(button.dataset.number, 10), button.dataset.username);
    });
  }

  if (els.addLocker) {
    els.addLocker.addEventListener('submit', function (event) {
      event.preventDefault();
      var number = parseInt(els.newLocker.value, 10);
      if (!number || number < 1) {
        showToast('Escribe un número de casillero válido.', 'error');
        els.newLocker.focus();
        return;
      }
      state.busy = true;
      api('/admin/lockers/', { method: 'POST', body: { number: number } })
        .then(function (result) {
          if (!result.data.ok) {
            showToast(result.data.error || 'No se pudo crear.', 'error');
            return;
          }
          els.newLocker.value = '';
          showToast('Casillero ' + pad(number) + ' creado.', 'ok');
          return loadAll({ silent: true });
        })
        .catch(function () {
          showToast('No se pudo crear el casillero.', 'error');
        })
        .then(function () {
          state.busy = false;
        });
    });
  }

  if (els.addUser) {
    els.addUser.addEventListener('submit', function (event) {
      event.preventDefault();
      var username = els.newUsername.value.trim();
      var password = els.newPassword.value;
      if (!username || !password) {
        showToast('Usuario y contraseña son obligatorios.', 'error');
        return;
      }
      state.busy = true;
      api('/admin/users/', {
        method: 'POST',
        body: {
          username: username,
          email: els.newEmail.value.trim(),
          password: password,
          is_staff: els.newStaff.checked,
        },
      })
        .then(function (result) {
          if (!result.data.ok) {
            showToast(result.data.error || 'No se pudo crear el usuario.', 'error');
            return;
          }
          els.addUser.reset();
          showToast('Usuario «' + username + '» creado.', 'ok');
          return loadAll({ silent: true });
        })
        .catch(function () {
          showToast('No se pudo crear el usuario.', 'error');
        })
        .then(function () {
          state.busy = false;
        });
    });
  }

  if (els.refresh) {
    els.refresh.addEventListener('click', function () {
      loadAll().then(function () {
        showToast('Panel actualizado.', 'ok');
      });
    });
  }

  if (els.copy) {
    els.copy.addEventListener('click', function () {
      var code = els.revealValue.textContent;
      if (!code) {
        return;
      }
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(code).then(function () {
          showToast('Código copiado.', 'ok');
        });
      } else {
        showToast('Código: ' + code);
      }
    });
  }

  function init() {
    loadAll();
    setTab('lockers');
    if (anime && !reduce) {
      anime({
        targets: '.page-head, .meters, .card',
        opacity: [0, 1],
        translateY: [16, 0],
        duration: 600,
        delay: anime.stagger(70),
        easing: 'easeOutCubic',
      });
    }
  }

  init();
})();
