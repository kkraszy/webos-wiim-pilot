# WiiM Pilot

[English version](README.en.md)

**Steruj wzmacniaczem WiiM zwykłym pilotem od telewizora LG.** Przyciski głośności w pilocie
zmieniają głośność WiiM, a drugi pilot i telefon nie są potrzebne. Działa też przy połączeniu
kablem optycznym.

![Panel aplikacji WiiM Pilot na telewizorze](docs/panel.png)

## Co potrafi

- **Głośność i wyciszenie** WiiM z pilota LG, z cienkim paskiem głośności u góry ekranu.
- **Automatyczne źródło:** po włączeniu telewizora WiiM sam przełącza się na jego dźwięk.
- **Własne przyciski:** np. czerwony włącza Bluetooth, a Netflix wejście HDMI.
- **Radio na dobranoc:** jeden przycisk włącza stację zapisaną w WiiM i wyłącza telewizor
  (nowość, jeszcze niesprawdzona na telewizorze).
- **Limit głośności,** żeby nikt przypadkiem nie podkręcił za mocno.

## Czego potrzebujesz

- Telewizora LG z **rootem** i aplikacją **Homebrew Channel**. Czy Twój model da się zrootować,
  sprawdzisz na [cani.rootmy.tv](https://cani.rootmy.tv).
- Urządzenia WiiM w tej samej sieci domowej co telewizor.
- Komputera z Linuksem albo Windowsem z WSL, tylko do instalacji.

Aplikacja była sprawdzana na LG OLED B1 (webOS 6) i WiiM Amp. Na innych modelach może działać,
ale nikt tego jeszcze nie potwierdził.

## Instalacja

1. **Włącz dostęp do telewizora.** W Homebrew Channel otwórz ustawienia, włącz **SSH Server**
   i uruchom telewizor ponownie.
2. **Sprawdź adres IP telewizora** w jego ustawieniach sieci, np. `192.168.1.10`.
3. **Pobierz WiiM Pilot** na komputer: na górze tej strony kliknij **Code → Download ZIP**
   i rozpakuj plik.
4. **Zainstaluj.** Otwórz terminal w rozpakowanym folderze i wpisz, ze swoim adresem telewizora:

   ```sh
   ./deploy-app.sh 192.168.1.10
   ```

   Komputer kilka razy zapyta o hasło do telewizora. Po zrootowaniu jest to zwykle `alpine`.

Gdy zobaczysz „Gotowe”, na telewizorze pojawi się ikona **WiiM Pilot**.

## Pierwsze uruchomienie

1. Otwórz **WiiM Pilot** na telewizorze.
2. Przy adresie WiiM naciśnij **Wykryj**.
3. W części „Po włączeniu telewizora” wybierz, jak WiiM jest połączony z telewizorem,
   np. **Optyczne**.
4. Naciśnij **Włącz sterowanie** i sprawdź głośność oraz strzałki na pilocie.
5. Jeśli wszystko działa, w ciągu 25 sekund wybierz **Tak, zostaw włączone**.

Bez potwierdzenia sterowanie samo się wyłączy, więc nie stracisz kontroli nad telewizorem.
Potem aplikacja działa w tle i startuje razem z telewizorem. Nie trzeba jej otwierać.

## Jak zmienić działanie przycisku

Kliknij przycisk na rysunku pilota, a potem wybierz, co ma robić. Przyciski sterujące WiiM są
podświetlone na żółto. **Przywróć działanie w telewizorze** cofa zmianę.

Zasilania, Home, Wstecz, OK i strzałek nie da się zmienić, żeby telewizor zawsze dał się obsłużyć.

## Gdy coś nie działa

| Problem | Co zrobić |
| --- | --- |
| Głośność się nie zmienia | Otwórz WiiM Pilot. U góry zobaczysz, co jest nie tak. |
| „WiiM nie odpowiada” | Sprawdź, czy WiiM jest włączony, i naciśnij **Wykryj**. Router mógł zmienić jego adres. |
| Nie słychać telewizora | Sprawdź, czy telewizor i WiiM mają ustawione to samo połączenie. Przy kablu optycznym ustaw w telewizorze cyfrowe wyjście dźwięku na **PCM**. |
| „Brak dostępu do telewizora” | Otwórz Homebrew Channel i sprawdź w ustawieniach, czy root działa. |
| Pasek głośności przeszkadza | Wyłącz **Komunikaty na ekranie**. |
| Pilot ma działać jak dawniej | Naciśnij **Wyłącz sterowanie**. |

## Aktualizacja i usuwanie

**Aktualizacja:** pobierz nową wersję, zainstaluj ją tak samo jak za pierwszym razem, a potem
w panelu naciśnij **Zaktualizuj**.

**Usuwanie:** najpierw naciśnij w panelu **Wyłącz sterowanie**, a potem usuń aplikację z menu
telewizora. Zostanie po niej kilka nieaktywnych plików;
[tu jest sposób na pełne usunięcie](docs/TECHNICZNE.md#polecenia-na-telewizorze).

## Więcej

Jak to działa, polecenia i praca nad kodem: [szczegóły techniczne](docs/TECHNICZNE.md).

To niezależny projekt, niezwiązany z firmami LG ani WiiM. Licencja: [MIT](LICENSE).
