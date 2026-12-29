# A16 Keylight

Az ASUS Zenbook A16 (UX3607OA) billentyűzetének legkisebb gyári fényereje
nekem este túl erős volt. Ezzel az eszközzel az 1-es fokozat fényerejét
1 és 85 között lehet beállítani. A gyári érték 85, nálam 5 vált be.
Ezek a vezérlő nyers értékei, nem százalékok.

Új érték megadásakor a program az 1-es fokozatra kapcsol. Utána a szokásos
billentyűvel válthatsz. A 0 továbbra is kikapcsolja a fényt, a 2-es és
3-as fokozat a gyári értéken marad. A szolgáltatás újraindítás és ébresztés
után is figyeli, mikor választod az 1-es fokozatot.

## Kompatibilitás

**Kísérleti program, kizárólag UX3607OA modellhez.** Rendszergazdai
jogosultsággal, közvetlenül I²C-n keresztül ír a beágyazott vezérlőnek.
Hiba esetén a gép akár le is fagyhat. Mentsd a munkádat, és ne kerüld meg
az ellenőrzéseket. Másik vezérlővel párhuzamosan ne használd.

Az eredeti helyi változat Omarchy alatt futott a Zenbookon. A nyilvános
változat kompatibilitás-ellenőrzését ezen a gépen próbáltam ki. Az új
telepítőt és a hardveres írást szimulált eszközökön teszteltem.

Linux, Python 3.9+, systemd, i2c-dev, asus-glymur-ec és a megfelelő
eszközfa szükséges. A részleteket az [angol leírásban](README.md) találod.

## Használat

Az ellenőrzés nem igényel rendszergazdai jogot, és nem ír a hardverre.

```sh
git clone https://github.com/banhiday/zenbook-a16-keyboard-dimmer.git
cd zenbook-a16-keyboard-dimmer
python3 -I keylight.py check
```

Ha már működik a korábbi `billentyufeny` szolgáltatás, nyugodtan tartsd meg.
Az új telepítő ilyenkor leáll, hogy ne fusson két vezérlő egyszerre.

A forrás ellenőrzése után így telepítheted 20-as értékkel, majd állíthatod 5-re.

```sh
sudo /usr/bin/python3 -I keylight.py install 20
sudo /usr/local/bin/a16-keylight 5
```

Az eltávolításhoz futtasd a következő parancsot.

```sh
sudo /usr/local/bin/a16-keylight uninstall
```
