/*
 * WiiM Pilot - panel na telewizorze.
 * Aplikacja webOS dziala w piaskownicy, wiec polecenia ida przez Homebrew Channel
 * (exec jako root) do skryptu scripts/wiim-pilot. Skladnia pod Chromium 79 (webOS 6).
 */
(function () {
    'use strict';

    var HB = 'luna://org.webosbrew.hbchannel.service/exec';
    var CTL = decodeURIComponent(location.pathname).replace(/\/[^/]*$/, '') + '/scripts/wiim-pilot';
    var TRIAL_SECONDS = 25;     // daemon konczy probe po 30 s

    var SOURCES = [['optical', 'Optyczne'], ['HDMI', 'HDMI'], ['line-in', 'Line-in'],
                   ['bluetooth', 'Bluetooth'], ['wifi', 'Wi-Fi'], ['udisk', 'USB']];
    var VOLUME = [['vol_up', 'Głośniej'], ['vol_down', 'Ciszej'], ['mute', 'Wycisz']];

    // [kod, napis, szerokosc w 12 kolumnach, pelna nazwa]; kod 0 = nie do zmiany.
    var KEYS = [
        [0, 'Zasilanie', 12],
        [2, '1', 4], [3, '2', 4], [4, '3', 4], [5, '4', 4], [6, '5', 4], [7, '6', 4],
        [8, '7', 4], [9, '8', 4], [10, '9', 4], [787, 'Lista', 4, 'Lista kanałów'], [11, '0', 4], [994, '…', 4, 'Trzy kropki'],
        [115, 'Gł. +', 4, 'Głośność +'], [113, 'Wycisz', 4, 'Wyciszenie'], [402, 'Kan. +', 4, 'Kanał +'],
        [114, 'Gł. −', 4, 'Głośność −'], [428, 'Głos', 4, 'Asystent głosowy'], [403, 'Kan. −', 4, 'Kanał −'],
        [0, 'Home', 3], [241, 'Wejścia', 5], [139, 'Ustaw.', 4, 'Ustawienia'],
        [0, 'OK i strzałki', 12, '', 'wheel'], [0, '', 12, '', 'skip'],
        [398, '#e5484d', 3, 'Czerwony'], [399, '#46a758', 3, 'Zielony'], [400, '#f5d90a', 3, 'Żółty'], [401, '#3e8ef7', 3, 'Niebieski'],
        [1037, 'Netflix', 4], [1038, 'Prime', 4, 'Prime Video'], [1042, 'Disney+', 4],
        [1044, 'Rakuten', 4, 'Rakuten TV'], [1117, 'Google', 4, 'Asystent Google'], [1086, 'Alexa', 4]
    ];
    var PLAIN = [1, 2, 3, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55, 60, 65, 70, 75, 80, 85, 90, 95, 100];
    var FIELDS = { step: [1, 2, 3, 4, 5, 10], max_volume: PLAIN.slice(4) };

    var config = { wiim_ip: '', when: 'always', step: 2, max_volume: 60, toast: true, auto_source: '',
                   lang: /^pl/i.test(navigator.language || '') ? 'pl' : 'en',
                   keys: { 115: 'vol_up', 114: 'vol_down', 113: 'mute' } };
    var info = null;            // ostatnia odpowiedz "ui"
    var selected = 115;
    var dialog = null;          // {cancel, tick}
    var loaded = false;
    var busy = false;

    function t(key) {
        var args = arguments;
        return (config.lang === 'en' && EN[key] || key).replace(/\{(\d)\}/g, function (_, i) { return args[Number(i) + 1]; });
    }

    // Pusty atrybut = kluczem jest tekst z HTML, zapamietany przy pierwszym przejsciu.
    function translatePage() {
        document.documentElement.lang = config.lang;
        each('[data-t]', function (el) {
            if (!el.getAttribute('data-t')) { el.setAttribute('data-t', el.textContent); }
            var value = t(el.getAttribute('data-t'));
            if (el.textContent !== value) { el.textContent = value; }
        });
        each('[data-t-label]', function (el) {
            if (!el.getAttribute('data-t-label')) { el.setAttribute('data-t-label', el.getAttribute('aria-label')); }
            el.setAttribute('aria-label', t(el.getAttribute('data-t-label')));
        });
        $('lang').textContent = config.lang === 'en' ? 'Polski' : 'English';
    }

    function $(id) { return document.getElementById(id); }
    function each(selector, fn) { [].forEach.call(document.querySelectorAll(selector), fn); }
    function q(value) { return "'" + String(value).replace(/'/g, "'\\''") + "'"; }

    /* ---------- telewizor ---------- */

    function ctl(args, timeoutMs) {
        return new Promise(function (resolve, reject) {
            var bridge;
            try {
                bridge = new PalmServiceBridge();
            } catch (e) {
                reject(new Error(t('Ta strona działa tylko jako aplikacja na telewizorze LG.')));
                return;
            }
            var timer = setTimeout(function () {
                reject(new Error(t('Homebrew Channel nie odpowiada.')));
            }, timeoutMs || 20000);
            bridge.onservicecallback = function (raw) {
                clearTimeout(timer);
                var res;
                try { res = JSON.parse(raw); } catch (e) { reject(new Error(t('Nieczytelna odpowiedź: {0}', raw))); return; }
                if (res.returnValue === false) {
                    reject(new Error((res.stderrString || res.errorText || t('Błąd polecenia')).trim()));
                } else {
                    resolve(res.stdoutString || '');
                }
            };
            bridge.call(HB, JSON.stringify({ command: 'sh ' + q(CTL) + ' ' + args }));
        });
    }

    function json(text) {
        try { return JSON.parse(text); } catch (e) { return null; }
    }

    function parseUi(text) {
        var parts = text.split(/^@@(\w+)\n/m), out = {};
        parts[0].split('\n').forEach(function (line) {
            var at = line.indexOf('=');
            if (at > 0) { out[line.slice(0, at)] = line.slice(at + 1).trim(); }
        });
        for (var i = 1; i < parts.length; i += 2) { out[parts[i]] = json(parts[i + 1]); }
        return out;
    }

    function refresh() {
        return ctl('ui').then(function (text) {
            info = parseUi(text);
            info.reachable = true;
            if (!loaded) {
                loaded = true;
                if (info.config) { Object.assign(config, info.config); }
                if (!config.keys) { config.keys = {}; }
                if (!config.wiim_ip) { config.wiim_ip = info.old_ip || ''; }
            }
        }, function (err) {
            info = { reachable: false, error: err.message };
        }).then(render);
    }

    function poll() {
        refresh().then(function () { setTimeout(poll, dialog ? 500 : 1500); });
    }

    var saving = Promise.resolve();
    function save(done) {
        render();
        if (!loaded) { return saving; }
        var text = JSON.stringify(config);
        saving = saving.then(function () { return ctl('save ' + q(text)); }).then(function () {
            notice(done || (info && info.running ? t('Zapisano.') : t('Zapisano. Zadziała po włączeniu sterowania.')));
        }, function (err) { notice(t('Nie zapisano: {0}', err.message), true); });
        return saving;
    }

    /* ---------- widok ---------- */

    function notice(text, bad) {
        $('notice').textContent = text;
        $('notice').className = bad ? 'bad' : '';
    }

    function text(id, value) {
        if ($(id).textContent !== value) { $(id).textContent = value; }
    }

    function keyName(code) {
        var key = KEYS.filter(function (k) { return k[0] === code; })[0];
        return key ? t(key[3] || key[1]) : t('Przycisk {0}', code);
    }

    function sourceName(id) {
        var found = SOURCES.filter(function (s) { return s[0] === id; })[0];
        return found ? t(found[1]) : id;
    }

    function presetName(number) {
        var names = info && info.state && info.state.presets || {};
        return names[number] ? t('{0} (preset {1})', names[number], number) : t('preset {0}', number);
    }

    function headline() {
        var s = info.state || {}, wiim = s.wiim || {};
        if (!info.reachable) { return [t('Brak dostępu do telewizora'), t('{0} Sprawdź, czy Homebrew Channel ma status root.', info.error), true]; }
        if (!info.python) { return [t('Brak Pythona'), t('Na telewizorze nie ma Pythona 3 ani 2.7, bez niego sterowanie nie zadziała.'), true]; }
        if (!info.running) { return [t('Sterowanie wyłączone'), t('Pilot działa jak zwykle.')]; }
        if (s.error) { return [t('Pilot nie steruje WiiM'), s.error, true]; }
        if (s.config_error) { return [t('Sprawdź ustawienia'), s.config_error, true]; }
        if (wiim.ok === false) { return [t('WiiM nie odpowiada'), wiim.error, true]; }
        var now = !wiim.ok ? t('Łączę się z WiiM…') : wiim.mute ? t('Wyciszony, źródło {0}', wiim.source) :
            t('Głośność {0}, źródło {1}', wiim.vol, wiim.source);
        if (s.grabbed) { return [t('Pilot steruje WiiM'), now]; }
        if (!Object.keys(config.keys).length) { return [t('Brak przypisanych przycisków'), now]; }
        if (config.when === 'optical') {
            return [t('Czekam na wyjście optyczne'), t('Telewizor gra teraz przez: {0}.', s.sound_output || t('nie wiadomo'))];
        }
        return [t('Uruchamiam…'), now];
    }

    function render() {
        translatePage();
        if (!info) { text('headline', t('Sprawdzam telewizor…')); }
        if (info) {
            var h = headline();
            text('headline', h[0]);
            text('detail', h[1]);
            $('detail').className = h[2] ? 'bad' : '';
            $('power').hidden = !(info.reachable && info.python);
            text('power', !info.running ? t('Włącz sterowanie') : info.outdated ? t('Zaktualizuj') : t('Wyłącz sterowanie'));
            $('old').hidden = !info.old_source;
            text('old-text', t('Wcześniejszy skrypt wiim-hdmi nadal przełącza WiiM na {0}. Wyłącz go, jeśli wybierasz źródło tutaj.',
                               sourceName(info.old_source)));
        }

        // Kod rozpoznany z pilota, ktorego nie ma na rysunku.
        var drawn = KEYS.map(function (k) { return k[0]; });
        var extra = Object.keys(config.keys).map(Number).concat(selected).filter(function (code, i, all) {
            return drawn.indexOf(code) === -1 && all.indexOf(code) === i;
        });
        var signature = config.lang + extra.join();
        if ($('remote').dataset.extra !== signature) { drawRemote(extra); $('remote').dataset.extra = signature; }
        each('#remote button', function (b) {
            var code = Number(b.dataset.code);
            b.classList.toggle('on', !!config.keys[code]);
            b.classList.toggle('picked', code === selected);
        });

        var action = config.keys[selected];
        text('key-name', keyName(selected));
        var radio = /^radio_off:(\d+)$/.exec(action || '');
        text('key-help', radio ? t('Włącza {0}, potem wyłącza telewizor.', presetName(radio[1])) :
             action ? t('Steruje WiiM zamiast telewizorem.') : t('Działa jak zwykle. Wybierz, co ma robić z WiiM.'));
        each('#volume-actions button, #source-actions button, #radio-actions button', function (b) {
            b.classList.toggle('on', b.dataset.action === action);
        });
        text('clear', action ? t('Przywróć działanie w telewizorze') : t('Bez przypisania'));
        each('#auto-source button', function (b) { b.classList.toggle('on', b.dataset.source === config.auto_source); });
        if ($('ip').readOnly) { $('ip').value = config.wiim_ip || t('Wpisz adres'); }
        each('.stepper', function (s) { s.querySelector('b').textContent = config[s.dataset.field]; });
        text('toast', config.toast ? t('Włączone') : t('Wyłączone'));
        text('when', config.when === 'always' ? t('Zawsze') : t('Tylko przy optycznym'));
    }

    // Przycisk ze stala etykieta: render() tlumaczy ja przy zmianie jezyka.
    function labelled(label, onClick) {
        var b = button(label, onClick);
        b.setAttribute('data-t', label);
        return b;
    }

    function button(label, onClick) {
        var b = document.createElement('button');
        b.textContent = label;
        b.setAttribute('data-nav', '');
        b.addEventListener('click', onClick);
        return b;
    }

    function drawRemote(extra) {
        var box = $('remote'), focused = document.activeElement && document.activeElement.dataset.code;
        box.textContent = '';
        KEYS.concat(extra.slice(0, 3).map(function (code) { return [code, String(code), 4]; })).forEach(function (key) {
            var el;
            if (!key[0]) {
                if (key[4] === 'skip') { return; }
                el = document.createElement('div');
                el.className = 'fixed ' + (key[4] || '');
                el.textContent = t(key[1]);
                if (key[4] === 'wheel') { el.style.gridRow = 'span 2'; }
            } else {
                el = button(t(key[1]), function () { selected = key[0]; notice(''); render(); });
                el.dataset.code = key[0];
                el.setAttribute('aria-label', keyName(key[0]));
                if (key[1][0] === '#') {
                    var dot = document.createElement('i');
                    dot.style.background = key[1];
                    el.textContent = '';
                    el.appendChild(dot);
                }
            }
            el.style.gridColumn = 'span ' + key[2];
            box.appendChild(el);
            if (focused && el.dataset.code === focused) { el.focus(); }
        });
    }

    /* ---------- okna ---------- */

    function openDialog(title, message, buttons, cancel) {
        var back = document.activeElement;
        text('dialog-title', title);
        text('dialog-text', message);
        $('dialog-buttons').textContent = '';
        buttons.forEach(function (b) { $('dialog-buttons').appendChild(button(b[0], b[1])); });
        $('overlay').hidden = false;
        dialog = { cancel: cancel, back: back };
        $('dialog-buttons').firstChild.focus();
    }

    function closeDialog() {
        if (!dialog) { return; }
        clearInterval(dialog.timer);
        $('overlay').hidden = true;
        var back = dialog.back;
        dialog = null;
        if (back && back.focus) { back.focus(); }
    }

    function act(promise) {
        busy = true;
        return promise.catch(function (err) { notice(err.message, true); throw err; })
            .then(function (v) { busy = false; return v; }, function (e) { busy = false; throw e; });
    }

    // Jak przy zmianie rozdzielczosci: bez potwierdzenia pilotem wszystko wraca.
    function turnOn() {
        if (!config.wiim_ip) { notice(t('Najpierw wpisz adres WiiM.'), true); $('ip').focus(); return; }
        act(save().then(function () { return ctl('trial'); })).then(function () {
            var left = TRIAL_SECONDS;
            function message() {
                return t('Sprawdź głośność i strzałki.\nBez potwierdzenia sterowanie wyłączy się za {0} s.', left);
            }
            function cancel() {
                closeDialog();
                act(ctl('stop')).then(refresh).catch(function () {});
            }
            openDialog(t('Czy pilot działa?'), message(), [
                [t('Tak, zostaw włączone'), function () {
                    closeDialog();
                    act(ctl('enable')).then(function () { notice(t('Sterowanie włączone, ruszy też po restarcie telewizora.')); return refresh(); })
                        .catch(function () {});
                }],
                [t('Nie, wyłącz'), cancel]
            ], cancel);
            dialog.timer = setInterval(function () {
                left -= 1;
                if (left <= 0) { cancel(); } else { text('dialog-text', message()); }
            }, 1000);
        }).catch(function () {});
    }

    function learn() {
        if (!info || !info.running) { notice(t('Najpierw włącz sterowanie, wtedy rozpoznam przycisk.'), true); return; }
        function cancel() { closeDialog(); ctl('unlearn').catch(function () {}); }
        act(ctl('learn')).then(function () {
            var until = Date.now() + 14000;
            openDialog(t('Naciśnij przycisk na pilocie'), t('Zasilanie, Home, Wstecz, OK i strzałki zawsze zostają w telewizorze.'),
                       [[t('Anuluj'), cancel]], cancel);
            dialog.timer = setInterval(function () {
                if (info.learned && info.learned.code) {
                    selected = info.learned.code;
                    info.learned = null;
                    cancel();
                    notice(t('Rozpoznano: {0}.', keyName(selected)));
                    render();
                } else if (Date.now() > until) {
                    cancel();
                    notice(t('Nie wykryto przycisku. Ten może być zarezerwowany przez telewizor.'), true);
                }
            }, 200);
        }).catch(function () {});
    }

    function find() {
        if (busy) { return; }
        function use(device) {
            config.wiim_ip = device.ip;
            save(t('Znaleziono: {0} ({1}).', device.name, device.ip));
        }
        notice(t('Szukam WiiM w sieci…'));
        act(ctl('find')).then(function (out) {
            var devices = json(out) || [];
            if (!devices.length) {
                notice(t('Nie znaleziono WiiM. Sprawdź, czy jest włączony i w tej samej sieci co telewizor.'), true);
            } else if (devices.length === 1) {
                use(devices[0]);
            } else {
                notice('');
                openDialog(t('Który WiiM?'), t('Znaleziono kilka urządzeń.'), devices.map(function (device) {
                    return [device.name, function () { closeDialog(); use(device); }];
                }).concat([[t('Anuluj'), closeDialog]]), closeDialog);
            }
        }).catch(function () {});
    }

    /* ---------- obsluga ---------- */

    function setAction(action) {
        if (action) { config.keys[selected] = action; } else { delete config.keys[selected]; }
        save();
    }

    VOLUME.forEach(function (a) {
        var b = labelled(a[1], function () { setAction(a[0]); });
        b.dataset.action = a[0];
        $('volume-actions').appendChild(b);
    });
    SOURCES.forEach(function (s) {
        var b = labelled(s[1], function () { setAction('source:' + s[0]); });
        b.dataset.action = 'source:' + s[0];
        $('source-actions').appendChild(b);
    });
    for (var n = 1; n <= 12; n++) {
        (function (action, label) {
            var b = button(label, function () { setAction(action); });
            b.dataset.action = action;
            b.setAttribute('aria-label', 'Preset ' + label);
            $('radio-actions').appendChild(b);
        }('radio_off:' + n, String(n)));
    }
    [['', 'Nie zmieniaj']].concat(SOURCES.slice(0, 5)).forEach(function (s) {
        var b = labelled(s[1], function () { config.auto_source = s[0]; save(); });
        b.dataset.source = s[0];
        $('auto-source').appendChild(b);
    });
    each('.stepper', function (box) {
        var field = box.dataset.field, values = FIELDS[field];
        function move(by) {
            var at = 0;
            values.forEach(function (v, i) { if (v <= config[field]) { at = i; } });
            config[field] = values[Math.min(values.length - 1, Math.max(0, at + by))];
            save();
        }
        var minus = button('−', function () { move(-1); }), plus = button('+', function () { move(1); });
        minus.setAttribute('data-t-label', 'Mniej');
        plus.setAttribute('data-t-label', 'Więcej');
        box.appendChild(minus);
        box.appendChild(document.createElement('b'));
        box.appendChild(plus);
    });
    $('clear').addEventListener('click', function () { if (config.keys[selected]) { setAction(null); } });
    $('lang').addEventListener('click', function () { config.lang = config.lang === 'en' ? 'pl' : 'en'; notice(''); save(); });
    $('learn').addEventListener('click', learn);
    $('find').addEventListener('click', find);
    $('toast').addEventListener('click', function () { config.toast = !config.toast; save(); });
    $('when').addEventListener('click', function () { config.when = config.when === 'always' ? 'optical' : 'always'; save(); });
    $('old-disable').addEventListener('click', function () {
        act(ctl('old-disable')).then(function () { notice(t('Skrypt wiim-hdmi wyłączony.')); $('ip').focus(); return refresh(); }).catch(function () {});
    });
    $('power').addEventListener('click', function () {
        if (busy) { return; }
        if (info.running && !info.outdated) {
            act(ctl('disable')).then(function () { notice(t('Sterowanie wyłączone.')); return refresh(); }).catch(function () {});
        } else { turnOn(); }
    });

    // Pole jest readonly, dopoki nie nacisniesz OK - inaczej klawiatura ekranowa
    // wyskakiwalaby przy samym przejsciu strzalkami.
    var ip = $('ip');
    function editIp() { ip.readOnly = false; ip.value = config.wiim_ip; ip.blur(); ip.focus(); ip.select(); }
    function commitIp() {
        if (ip.readOnly) { return; }
        ip.readOnly = true;
        var value = ip.value.trim();
        var ok = /^\d{1,3}(\.\d{1,3}){3}$/.test(value) && value.split('.').every(function (n) { return Number(n) < 256; });
        if (!ok) { notice(t('To nie jest adres IP. Przykład: 192.168.1.20'), true); render(); return; }
        if (value !== config.wiim_ip) { config.wiim_ip = value; save(); } else { render(); }
    }
    ip.addEventListener('click', function () { if (ip.readOnly) { editIp(); } });

    function navigate(dx, dy) {
        var scope = dialog ? $('overlay') : document;
        var items = [].filter.call(scope.querySelectorAll('[data-nav]'), function (el) { return el.offsetParent !== null; });
        var current = document.activeElement;
        if (items.indexOf(current) === -1) { if (items[0]) { items[0].focus(); } return; }
        var a = current.getBoundingClientRect(), best = null, bestScore = Infinity;
        items.forEach(function (el) {
            if (el === current) { return; }
            var r = el.getBoundingClientRect();
            // Odleglosc miedzy krawedziami; elementy zachodzace na siebie w poprzek maja 0.
            var along = dx ? (dx > 0 ? r.left - a.right : a.left - r.right) : (dy > 0 ? r.top - a.bottom : a.top - r.bottom);
            if (along < -2) { return; }
            var gap = dx ? Math.max(0, r.top - a.bottom, a.top - r.bottom) : Math.max(0, r.left - a.right, a.left - r.right);
            var off = dx ? Math.abs(r.top + r.height / 2 - a.top - a.height / 2) : Math.abs(r.left + r.width / 2 - a.left - a.width / 2);
            var score = along + gap * 4 + off * 0.3;
            if (score < bestScore) { bestScore = score; best = el; }
        });
        if (best) { best.focus(); }
    }

    document.addEventListener('keydown', function (e) {
        var editing = document.activeElement === ip && !ip.readOnly;
        switch (e.keyCode) {
        case 37: if (editing) { return; } navigate(-1, 0); break;
        case 39: if (editing) { return; } navigate(1, 0); break;
        case 38: commitIp(); navigate(0, -1); break;
        case 40: commitIp(); navigate(0, 1); break;
        case 13:
            if (editing) { commitIp(); } else if (document.activeElement === ip) { editIp(); } else { return; }
            break;
        case 461:   // Wstecz na pilocie LG
        case 27:
            if (dialog) { dialog.cancel(); } else if (editing) { ip.readOnly = true; render(); } else { window.close(); }
            break;
        default: return;
        }
        e.preventDefault();
    });
    ip.addEventListener('blur', function () { setTimeout(function () { if (document.activeElement !== ip) { commitIp(); } }, 0); });

    render();
    document.querySelector('[data-code="115"]').focus();
    poll();
}());
