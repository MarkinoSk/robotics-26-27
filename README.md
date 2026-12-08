# Rozpoznavanie kruhov

Nazivo vysielany obraz z Raspberry Pi Camera Module 3 Wide s vyznacenymi farebnymi tercmi. Pouziva klasicke OpenCV, nie AI model. Funguje bez grafickeho prostredia.

## Spustenie na Raspberry Pi

V terminali pripojenom cez VS Code SSH:

Subory `kruhy.py` a `nahlad.py` musia byt v tom istom priecinku.

```bash
sudo apt update
sudo apt install rpicam-apps python3-opencv python3-numpy
cam -l
python3 kruhy.py
```

`cam -l` by mal zobrazit kameru. Ak ju nevidi, skontrolujte pripojenie a podporu kamery v Ubuntu. Kameru pripajajte pri vypnutom Raspberry Pi. Ak `cam` nie je dostupny, doinstalujte balicek `libcamera-apps`. Ak niektory balicek pre vasu verziu Ubuntu nie je dostupny, najprv skontrolujte verziu a repozitare.

Program pocuva iba na `127.0.0.1:8000` Raspberry Pi, takze kameru priamo nespristupnuje do siete. Vo VS Code Remote SSH otvorte panel **Ports**, presmerujte port `8000` a otvorte ponuknutu adresu v prehliadaci na svojom pocitaci. Alternativne z vlastneho pocitaca spustite:

```bash
ssh -L 8000:127.0.0.1:8000 pouzivatel@adresa-raspberry-pi
```

Potom na vlastnom pocitaci otvorte `http://127.0.0.1:8000`. Tailscale adresu Raspberry Pi mozete pouzit ako adresu pre SSH. Program ukoncite cez `Ctrl+C`.

## Nastavenie rozpoznavania

Program hlada kruhovy obrys a vzorkuje farby piatich vrstiev od stredu; poradie farieb zobrazi pri terci. Farby vyhodnocuje podla pravidiel: cierna -2, cervena -1, zlta 0, zelena 1, modra 2. Sucet 0 znamena nezraneny, 1 stabilny, 2 zraneny; ostatne sucty su oznacene ako neplatny terc. Rovnake farby v susednych vrstvach sa pocitaju samostatne. Ak farbu nemoze dostatocne spolahlivo precitat, zobrazi `Necitatelny terc`.

## Ako je program rozdeleny

V `kruhy.py`:

1. `detect_targets` pouzije `create_masks` na hladanie obrysov a farieb v obraze.
2. `ring_color` a `pixel_color` urcia farby vrstiev od stredu.
3. `draw_circles` obkresli terc a napise stav; `draw_text` vykresli citatelny text.
4. `main` odovzda spracovanie snimky funkcii `start_camera`.

V `nahlad.py`:

- `start_camera` spusti kameru, spracuje snimky a poskytne ich prehliadacu.
- `camera_frames` rozdeluje vystup kamery na jednotlive snimky.
- `VideoServer` a `VideoHandler` posielaju vysledne snimky do prehliadaca.

Na zaciatku `kruhy.py` sa daju upravit `MIN_RADIUS` a `MAX_RADIUS` v pixeloch. Terc musi byt viditelny cely, dostatocne velky a pokial mozno snimany spredu. Farebne masky pomahaju najst vonkajsi farebny okraj aj ked ma podobny jas ako pozadie; ak sa okraj neda rozpoznat, stale moze byt zvolena vnutorna vrstva. Jednofarebny terc program nerozlisi od obycajneho farebneho kruhu, preto ho ignoruje. Vysledok zavisi od svetla, tlace a kamery; prahy farieb a detekcie moze byt potrebne doladit. Velmi sikmy pohlad, prekrytie, tiene a skreslenie sirokouhlej kamery mozu viest k chybnym vysledkom alebo k neodhaleniu terca. Program neovlada robota ani signalizacne svetlo.

Navod na podporu kamier v Ubuntu: https://ubuntu.com/hardware/docs/boards/how-to/special_hardware/rpi-camera/
