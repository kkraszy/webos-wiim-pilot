# WiiM Pilot dla webOS

[English version](README.en.md)

Przyciski pilota LG sterują głośnością i źródłem WiiM Amp przez jego API, bez HDMI ARC i CEC.
Telewizor można więc połączyć z WiiM kablem optycznym. Dodatkowo po włączeniu telewizora
WiiM sam przełącza się na wybrane źródło (zastępuje to projekt `wiim-hdmi-webos`).

Można też przypisać przycisk „włącz radio i wyłącz telewizor”: uruchamia preset WiiM (1–12),
czeka, aż radio zagra, i dopiero wtedy gasi TV. Jeśli radio nie ruszy, telewizor zostaje włączony.

Cel: zrootowany LG OLED B1 (webOS 6.5.3) z Homebrew Channel.
Działa na tym telewizorze; nie sprawdzono na nim jeszcze funkcji „włącz radio i wyłącz telewizor”.

## Pierwsze uruchomienie

1. Diagnostyka, która niczego nie zmienia ani nie blokuje:

   ```sh
   scp -O daemon/wiim_pilot.py root@192.168.18.123:/tmp/
   ssh root@192.168.18.123 'python /tmp/wiim_pilot.py --probe 192.168.18.12'
   ```

   Powinna pokazać wersję Pythona (3 albo 2.7), pilota `LGE M-RCU - Builtin [0]`, wyjście `Builtin [2]`,
   wyjście dźwięku, stan TV i głośność WiiM.
2. Instalacja: `TV_PASS=... ./deploy-app.sh 192.168.18.123`
3. Podłącz kabel optyczny i wybierz w telewizorze wyjście optyczne. Jeśli WiiM milczy,
   ustaw format cyfrowego wyjścia dźwięku na PCM.
4. Otwórz **WiiM Pilot**, przy adresie WiiM naciśnij **Wykryj** (albo wpisz go ręcznie), wybierz źródło po włączeniu telewizora i naciśnij
   **Włącz sterowanie**. Masz 25 s, żeby potwierdzić pilotem, że wszystko działa. Bez tego
   sterowanie samo się wyłączy.
5. Jeśli działa wcześniejszy skrypt `wiim-hdmi`, panel zaproponuje jego wyłączenie. Inaczej po każdym
   włączeniu telewizora przełączałby WiiM z powrotem na HDMI.

Gdyby aplikacja się nie zainstalowała, `deploy-app.sh` wypisze odpowiedź telewizora.
Sterowanie działa też bez niej. Na telewizorze, w katalogu ze skopiowanymi plikami z `daemon/`:

```sh
sh wiim-pilot save '{"lang":"pl","wiim_ip":"192.168.18.12","auto_source":"optical","keys":{"115":"vol_up","114":"vol_down","113":"mute","398":"source:optical"}}'
sh wiim-pilot trial 60       # próba na 60 s, potem samo się wyłączy
sh wiim-pilot enable         # na stałe, z autostartem
sh wiim-pilot old-disable    # wyłącz wcześniejszy skrypt wiim-hdmi
```

## Jak to działa

Daemon (`daemon/wiim_pilot.py`, sam Python 3 lub 2.7, bez bibliotek) blokuje urządzenie wejściowe pilota
przez `EVIOCGRAB`. Przypisane przyciski zamienia na polecenia HTTPS, a wszystko inne, także
kursor, oddaje systemowi przez drugie urządzenie pilota. Pomysł pochodzi
z [magic_mapper](https://github.com/andrewfraley/magic_mapper) (MIT).

[lginputhook](https://github.com/Simon34545/lginputhook) robi to inaczej: wstrzykuje bibliotekę
do procesów systemowych i na każde naciśnięcie uruchamia powłokę. Tu, gdy daemon zginie, jądro
samo zdejmuje blokadę i pilot działa normalnie. Nie używaj obu naraz do tych samych przycisków.

Głośność pokazuje cienki pasek u góry ekranu. To osobna mała aplikacja (`osd/`), którą
`deploy-app.sh` instaluje razem z panelem. Bez niej pojawia się zwykłe powiadomienie.

Zabezpieczenia:

- zasilanie, Home, Wstecz, OK i strzałek nie da się przypisać;
- zawieszony daemon jest zabijany po 10 s, a po 5 szybkich awariach nie jest wznawiany;
- głośność nie przekroczy ustawionego limitu (domyślnie 60), a przytrzymanie działa do 10 s;
- polecenia starsze niż 3 s przepadają, więc po powrocie sieci nic nie skoczy.

Źródło przełącza się po starcie telewizora i po wybudzeniu z czuwania (do 10 prób co 6 s),
ale nie po wygaszaczu ekranu ani po restarcie samego daemona.

Telewizor wyłącza polecenie `tvpower/power/powerOff`, a gdy system je odrzuci, sygnał przycisku
zasilania. Żadnego z nich nie sprawdzono jeszcze na webOS 6.5.3.

## Język

Panel i komunikaty na ekranie są po polsku i angielsku. Na telewizorze ustawionym po polsku
panel startuje po polsku, przy każdym innym języku po angielsku, a przycisk **English / Polski** u góry zmienia go na stałe. Teksty są w `app/i18n.js`
i w słowniku `EN` w `daemon/wiim_pilot.py`.

## Ustawienia

Panel zapisuje je w `/var/lib/wiim-pilot/config.json`, a daemon wczytuje zmiany od razu.
Tylko w pliku można zmienić:

| Pole | Domyślnie | Znaczenie |
| --- | --- | --- |
| `ir` | `false` | obsługuj też zwykły pilot na podczerwień (`ir_device`) |
| `input_device` | `LGE M-RCU - Builtin [0]` | urządzenie pilota |
| `output_device` | `LGE M-RCU - Builtin [2]` | urządzenie, przez które wracają przyciski |

## Gdy coś nie gra

```sh
C=/var/lib/wiim-pilot/wiim-pilot
sh $C status      # stan
sh $C log         # ostatnie 60 linii
sh $C probe       # diagnostyka
sh $C disable     # wyłącz razem z autostartem
sh $C uninstall   # usuń z telewizora
```

Usunięcie samej aplikacji z menu nie usuwa daemona, najpierw uruchom `uninstall`.

## Praca na komputerze

```sh
python3 -m unittest discover tests   # testy
python3 tests/preview.py             # panel w przeglądarce, udawany pilot i WiiM
./build-ipk.sh                       # same pakiety
```

## Licencja

[MIT](LICENSE)
