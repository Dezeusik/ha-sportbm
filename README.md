# SportBM → Home Assistant (nieoficjalna integracja)

Integracja dla rodziców korzystających z **SportBM** (app.sportbm.com): treningi, obecności, płatności,
wiadomości i powiadomienia klubu. Korzysta z tego samego API co aplikacja webowa, na sesji, którą otwierasz sam w przeglądarce.
Każdy zawodnik z konta ma własne urządzenie w HA.

> Projekt prywatny, niezwiązany z sportbm sp. z o.o. Używaj tylko z własnym kontem.
> Integracja nie pobiera i nie zapisuje numerów PESEL, chociaż API je zwraca.

## Instalacja
HACS → ⋮ → *Custom repositories* → `https://github.com/Dezeusik/ha-sportbm` (Integration) → pobierz „SportBM” →
Ustawienia → Urządzenia i usługi → Dodaj integrację → **SportBM**. Domyślnie dane odświeżają się co 15 min, minimum to 10.

## Logowanie (od wersji 0.2.0)
Od grudnia 2026 logowanie na app.sportbm.com wymaga weryfikacji Cloudflare Turnstile, więc integracja
**nie loguje się sama i nie przechowuje hasła**. Logujesz się w przeglądarce, a integracji podajesz ciasteczko sesji:

1. Zaloguj się na [app.sportbm.com](https://app.sportbm.com) w przeglądarce na komputerze.
2. Otwórz narzędzia deweloperskie (Chrome: Cmd+Opt+I / F12 → **Application** → **Cookies** → `https://app.sportbm.com`).
3. Skopiuj wartość ciasteczka **`sessionid`** i wklej ją w formularzu integracji.

Nie wylogowuj się potem w tej przeglądarce – wylogowanie unieważnia sesję. Gdy sesja wygaśnie, HA pokaże powiadomienie
„SportBM – zaloguj się ponownie” i wystarczy wkleić nowe `sessionid`. Odświeżone przez serwer ciasteczko integracja
zapisuje sama. Przy aktualizacji z 0.1.x HA od razu poprosi o ciasteczko, a zapisane wcześniej hasło jest usuwane.

### Token z logowania (od wersji 0.3.0)
Zamiast `sessionid` możesz wkleić token, który dostajesz przy logowaniu (`auth_token`). Integracja przyjmuje
samą wartość, cały fragment `{"auth_token": "..."}`, a także `Token ...` / `Bearer ...`. Rozpoznaje format sama
i wysyła token w nagłówku `Authorization`, tak jak aplikacja. Token zwykle obowiązuje do wylogowania,
więc nie trzeba go wymieniać co kilka tygodni jak `sessionid`. Nadal logujesz się sam – integracja nie przechowuje hasła.

## Encje
**Każdy zawodnik:** Następny trening (czas; nazwa, miejsce, godziny), Treningi w 7 dni, Frekwencja %,
Ostatni trening (obecny/nieobecny), Do zapłaty (zł; lista nieopłaconych), czujnik binarny Trening dziś.

**Klub:** Nieprzeczytane wiadomości, Ostatnia wiadomość, Ostatnie powiadomienie oraz kalendarz **Treningi**
(wszyscy zawodnicy, 3 tygodnie do przodu).

## Zdarzenia
- `sportbm_powiadomienie` – każde nowe powiadomienie klubu: `akcja` (np. `event_occurrence_revoked`), `akcja_opis`
  („trening odwołany”, „nowa płatność”, „płatność zaksięgowana”, „nowa wiadomość”), `tytul`, `tresc`, `data`
- `sportbm_wiadomosc` – nowa, nieprzeczytana wiadomość: `tresc`, `data`, `klub`, `zalacznikow`

Przy pierwszym uruchomieniu zdarzenia nie są wysyłane.
