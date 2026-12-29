# tizentube-rapide

Replaces the 3.7 MB service in [TizenTube](https://github.com/reisxd/TizenTube) Cobalt with an 8 KB pure-Node proxy ([scripts/tizentube-proxy.js](scripts/tizentube-proxy.js)), caches RSA host certs on disk, and serves a 40% smaller `userScript.js` straight from RAM. [Version française](README.md)

## What `tools/fabriquer.py` changes

- **8 KB pure-Node proxy (450× smaller script loaded at boot):** once the two host certs (`www.youtube.com`, `youtube.com`) are cached in `/home/owner/share/`, the service skips loading `express`, `node-forge`, `adbhost`, `chrome-remote-interface`, and port `8100` (`legacy.js` stays as a boot #1 fallback, stripped of `1.00 MB` of comments).
- **Less OpenSSL and TCP overhead:** pre-compiled `tls.createSecureContext`, one reused `tls.Server` and `http.Server`, persistent `keepAlive` `https.Agent` (16 sockets), and `TCP_NODELAY` on all tunnels.
- **0 ms proxy ad-host drop:** drops `doubleclick.net`, `googleadservices.com`, `googlesyndication.com`, `adservice.google.*`, and `fundingchoicesmessages.google.com` without blocking `s.youtube.com` (watch history stays intact).
- **RAM-served `userScript.js` (`662 KB → 408 KB`):** strips 30 unused locales (`en` + `fr` kept), disables list/scroll animations inside Cobalt's `window.tectonicConfig`, removes hot `console.log` in `JSON.parse`, extends home promo/masthead filtering (`header`, `tvMastheadRenderer`, `carouselHeaderRenderer`, `bannerPromoRenderer`, scroll continuations), and disables hover previews, DeArrow, and update checks by default.
- **Upstream backports (`#808`, `#816`, `#818`):** restricts proxy connections to the TV itself, keeps the screen off on Volume/Mute presses, patches `MediaSource.isTypeSupported` for 4K 60fps, and removes per-keypress `console.info`.
- **Package cleanup:** strips unused dev files (`service/package-lock.json`, `service/utils/*`) and optionally patches the Tizen 9 LAN proxy IP (`--tv-ip`).

## Usage

**Download:** [latest release](https://github.com/glime32/tizentube-rapide/releases/latest), ready to use.

```sh
python3 tools/fabriquer.py TizenTubeCobalt.wgt -o construit/TizenTubeCobalt-opti.wgt --tv-ip 192.168.1.X
python3 tools/essais.py construit/TizenTubeCobalt-opti.wgt
aerotizen --tv 192.168.1.X install construit/TizenTubeCobalt-opti.wgt --partner
```

The full set of TV optimization scripts lives in [tele-samsung-opti](https://github.com/glime32/tele-samsung-opti). MIT for these scripts; TizenTube is not redistributed here.
