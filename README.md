# tizentube-rapide

Remplace le service de 3,7 Mo de [TizenTube](https://github.com/reisxd/TizenTube) Cobalt par un proxy pur Node de 8 Ko ([scripts/tizentube-proxy.js](scripts/tizentube-proxy.js)), met en cache les certificats RSA et sert un `userScript.js` allégé de 40 % directement depuis la RAM. [English version](README.en.md)

## Ce que change `tools/fabriquer.py`

- **Proxy pur Node de 8 Ko (÷450 en taille de script chargé) :** dès que les deux certificats hôtes (`www.youtube.com`, `youtube.com`) sont en cache dans `/home/owner/share/`, le service ne charge plus `express`, `node-forge`, `adbhost`, `chrome-remote-interface` ni le port `8100` (`legacy.js` reste en secours au premier démarrage, débarrassé de `1,00 Mo` de commentaires).
- **Moins de travail OpenSSL et réseau :** `tls.createSecureContext` précompilé une seule fois, un seul `tls.Server` et un seul `http.Server` réutilisés, `https.Agent` en `keepAlive` (16 sockets) et `TCP_NODELAY` sur tous les tunnels.
- **Coupure pub au proxy en 0 ms :** bloque `doubleclick.net`, `googleadservices.com`, `googlesyndication.com`, `adservice.google.*` et `fundingchoicesmessages.google.com` sans toucher à `s.youtube.com` (historique conservé).
- **`userScript.js` servi depuis la RAM (`662 Ko → 408 Ko`) :** retire 30 langues inutilisées (`en` + `fr` gardées), désactive les animations de listes/scroll directement dans `window.tectonicConfig`, supprime le `console.log` dans la boucle chaude `JSON.parse`, étend le filtrage des bannières promo d'accueil (`header`, `tvMastheadRenderer`, `carouselHeaderRenderer`, `bannerPromoRenderer`, suites au scroll), et coupe aperçus auto, DeArrow et vérif de mise à jour par défaut.
- **Correctifs amont intégrés (`#808`, `#816`, `#818`) :** proxy réservé aux connexions locales de la télé, touches Volume/Muet qui ne réveillent plus l'écran en mode audio seul, patch `MediaSource.isTypeSupported` 4K 60fps, et retrait de `console.info` à chaque touche.
- **Nettoyage du paquet :** retire les fichiers de dev non exécutés (`service/package-lock.json`, `service/utils/*`), et permet de fixer l'IP LAN du proxy sur Tizen 9 (`--tv-ip`).

## Utilisation

**Télécharger :** [dernière version](https://github.com/glime32/tizentube-rapide/releases/latest), prêt à servir.

```sh
python3 tools/fabriquer.py TizenTubeCobalt.wgt -o construit/TizenTubeCobalt-opti.wgt --tv-ip 192.168.1.X
python3 tools/essais.py construit/TizenTubeCobalt-opti.wgt
aerotizen --tv 192.168.1.X install construit/TizenTubeCobalt-opti.wgt --partner
```

L'ensemble des scripts pour toute la télé est regroupé dans [tele-samsung-opti](https://github.com/glime32/tele-samsung-opti). MIT pour ces scripts ; TizenTube n'est pas redistribué ici.
