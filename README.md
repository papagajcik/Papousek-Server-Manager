# Papousek Server Manager 1.0.0

Desktopový SSH klient pro Linux, KDE a NixOS. Python + PySide6, OpenSSH, bez serverového agenta.

## Spuštění na NixOS

```sh
nix --extra-experimental-features 'nix-command flakes' run path:.
```

Instalace: `nix --extra-experimental-features 'nix-command flakes' profile install path:.`

## Ostatní distribuce

Nainstalujte Python 3, OpenSSH klienta a Konsole. Poté:

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

## Připojení

Přidejte server, otevřete SSH terminál, nezávisle ověřte otisk hostitelského klíče a potvrďte jej. Pro automatický monitoring a SFTP nastavte SSH klíč (např. `ssh-copy-id user@host`) a případně ssh-agent. Hesla aplikace neukládá. Při změně klíče serveru ověřte důvod ručně. Docker a systemd vyžadují odpovídající oprávnění; aplikace je nezvyšuje. Na Synology nemusí být systemd ani všechny diagnostické příkazy dostupné.

## Funkce a architektura

- `app.py`: Qt GUI, pracovní vlákna, monitoring Linux /proc každých 15 sekund, historie CPU v paměti, SSH příkazy, externí interaktivní terminál, grafický seznam souborů a přenosy, Docker, systemd, diagnostika.
- `backend.py`: validace příkazů a OpenSSH SFTP v dávkovém režimu.
- `flake.nix`: balíček pro x86_64-linux a aarch64-linux; desktop launcher.
- Konfigurace v `$XDG_CONFIG_HOME/papousek-server-manager/servers.json` (výchozí ~/.config), bez hesel; kompatibilní s 0.1.
- SFTP přenosy jednotlivých souborů, výpis adresáře přes SSH. Nestandardní názvy obsahující nové řádky nejsou podporovány. Bez rekurzivních přenosů.
- Bez automatických aktualizací systému, synchronizace, trvalé historie, vzdáleného NixOS rebuild nebo mobilního klienta. Interaktivní terminál je externí.

## Testování

`python -m unittest discover -s tests -v`

Verze 1.0 je kandidát na vydání: syntaxe a jednotkové testy backendu ověřeny, GUI, Nix build a skutečný SSH server dosud neověřeny. Flake bez lockfile se uzamkne při prvním spuštění; lockfile poté commitněte.
