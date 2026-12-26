#!/usr/bin/env python3
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tempfile
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT / "scripts"
USERSCRIPT_URL = "https://cdn.jsdelivr.net/npm/@foxreis/tizentube/dist/userScript.js"
def check_js(code: str, label: str) -> None:
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as f:
        f.write(code)
        tmp = f.name
    try:
        subprocess.run(["node", "--check", tmp], check=True)
    finally:
        os.unlink(tmp)
    print(f"  node --check OK : {label}")


def strip_js_comments(code: str) -> str:
    """Retire commentaires JS et lignes vides sans casser chaînes ni regex."""
    out: list[str] = []
    i = 0
    n = len(code)
    prev_sig = ""
    prev_word = ""
    regex_prev = set("=(:,[!&|?{};+~^-*%<>")
    regex_words = {
        "return", "case", "typeof", "void", "delete", "throw",
        "in", "instanceof", "of", "new", "yield", "await", "else", "do",
    }
    while i < n:
        ch = code[i]
        # Chaînes / template literals
        if ch in ('"', "'", "`"):
            quote = ch
            out.append(ch)
            i += 1
            while i < n:
                c = code[i]
                out.append(c)
                if c == "\\" and i + 1 < n:
                    out.append(code[i + 1])
                    i += 2
                    continue
                i += 1
                if c == quote:
                    break
            prev_sig = quote
            prev_word = ""
            continue
        # Commentaire ligne //
        if ch == "/" and i + 1 < n and code[i + 1] == "/":
            i += 2
            while i < n and code[i] != "\n":
                i += 1
            continue
        # Commentaire bloc /* ... */
        if ch == "/" and i + 1 < n and code[i + 1] == "*":
            i += 2
            while i + 1 < n and not (code[i] == "*" and code[i + 1] == "/"):
                i += 1
            i += 2
            out.append(" ")
            continue
        # Littéral regex /.../
        if ch == "/" and (not prev_sig or prev_sig in regex_prev or prev_word in regex_words):
            out.append(ch)
            i += 1
            in_class = False
            while i < n:
                c = code[i]
                out.append(c)
                if c == "\\" and i + 1 < n:
                    out.append(code[i + 1])
                    i += 2
                    continue
                if c == "[":
                    in_class = True
                elif c == "]":
                    in_class = False
                elif c == "/" and not in_class:
                    i += 1
                    break
                elif c == "\n":
                    i += 1
                    break
                i += 1
            prev_sig = "/"
            prev_word = ""
            continue
        # Identifiant / mot-clé
        if ch.isalpha() or ch in ("_", "$"):
            j = i + 1
            while j < n and (code[j].isalnum() or code[j] in ("_", "$")):
                j += 1
            word = code[i:j]
            out.append(word)
            prev_word = word
            prev_sig = word[-1]
            i = j
            continue
        out.append(ch)
        if not ch.isspace():
            prev_sig = ch
            prev_word = ""
        i += 1
    lines = [ln.strip() for ln in "".join(out).split("\n")]
    return "\n".join(ln for ln in lines if ln) + "\n"


def strip_css_comments(css: str) -> str:
    css = re.sub(r"/\*[\s\S]*?\*/", "", css)
    lines = [ln.strip() for ln in css.split("\n")]
    return "\n".join(ln for ln in lines if ln) + "\n"


def require_replace(text: str, old: str, new: str, label: str) -> str:
    if old not in text:
        raise RuntimeError(f"Ancre introuvable ({label}) : {old[:80]!r}")
    return text.replace(old, new, 1)


def extract_balanced_object(s: str, open_brace_idx: int) -> tuple[str, int]:
    if s[open_brace_idx] != "{":
        raise RuntimeError("Index d'ouverture invalide pour objet JS")
    depth = 0
    in_str: str | None = None
    esc = False
    for idx in range(open_brace_idx, len(s)):
        ch = s[idx]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == in_str:
                in_str = None
        else:
            if ch in ('"', "'", "`"):
                in_str = ch
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return s[open_brace_idx : idx + 1], idx + 1
    raise RuntimeError("Accolades déséquilibrées dans le script JS")


def load_userscript(path: Path | None) -> str:
    if path and path.is_file():
        return path.read_text(encoding="utf-8")
    print(f"  Téléchargement de userScript.js depuis {USERSCRIPT_URL} ...")
    with urllib.request.urlopen(USERSCRIPT_URL, timeout=20) as resp:
        return resp.read().decode("utf-8")


def optimize_tizentube_userscript(us: str) -> str:
    orig_len = len(us)
    start_i18n = us.index("var ba,va,fa={")
    end_i18n = us.index(";va=(null===(ba=window)")
    i18n_block = us[start_i18n:end_i18n]

    en_obj, _ = extract_balanced_object(i18n_block, i18n_block.index(",ya={") + 4)
    fr_obj, _ = extract_balanced_object(i18n_block, i18n_block.index("fr:{translation:{") + len("fr:{translation:"))
    lean_i18n = f"var ba,va,ya={en_obj},Ea={{en:{{translation:ya}},fr:{{translation:{fr_obj}}}}}"
    us = us[:start_i18n] + lean_i18n + us[end_i18n:]
    print(f"  TizenTube langues : 32 -> 2 (en, fr) (-{orig_len - len(us):,} o)")

    for old, new in (
        ("enableDeArrow:!0,", "enableDeArrow:!1,"),
        ("enablePreviews:!0,", "enablePreviews:!1,"),
        ("showWelcomeToast:!0,", "showWelcomeToast:!1,"),
        ("enableYouThereRenderer:!0,", "enableYouThereRenderer:!1,"),
        ("enablePaidPromotionOverlay:!0,", "enablePaidPromotionOverlay:!1,"),
        ("enableUpdater:!0,", "enableUpdater:!1,"),
    ):
        us = require_replace(us, old, new, f"TizenTube default {old}")

    us = require_replace(
        us,
        "window.tectonicConfig.featureSwitches.enableCaptionsPersistence=!0}catch(e){}",
        "window.tectonicConfig.featureSwitches.enableCaptionsPersistence=!0}catch(e){}"
        "else try{if(window.tectonicConfig&&window.tectonicConfig.featureSwitches){"
        "window.tectonicConfig.featureSwitches.enableAnimations=!1,"
        "window.tectonicConfig.featureSwitches.enableOnScrollLinearAnimation=!1,"
        "window.tectonicConfig.featureSwitches.enableListAnimations=!1}}catch(e){}",
        "TizenTube tectonicConfig",
    )

    # Retirer le console.log dans la boucle chaude JSON.parse et console.info à chaque touche télécommande
    us = require_replace(
        us,
        "if(null!=e&&null!==(t=e.playbackContext)&&void 0!==t&&t.contentPlaybackContext&&console.log(e.playbackContext.contentPlaybackContext),",
        "if(",
        "TizenTube JSON.parse console.log",
    )
    us = require_replace(
        us,
        'if(console.info("Key event:",e.type,e.keyCode,e.keyCode,e.defaultPrevented),e.keyCode in Vo)',
        'if(e.keyCode in Vo)',
        "TizenTube keydown console.info",
    )
    # Backport PR #816 : les touches Volume/Muet ne réveillent pas l'écran en mode écran éteint
    us = require_replace(
        us,
        "if(window.screenTurnedOffAt&&Date.now()-window.screenTurnedOffAt>1e3)",
        "if(![173,174,175,447,448,449].includes(e.keyCode)&&window.screenTurnedOffAt&&Date.now()-window.screenTurnedOffAt>1e3)",
        "TizenTube PR #816 volume keys",
    )
    # Backport PR #818 : correctif MediaSource.isTypeSupported pour formats 4K 60fps dans Cobalt
    mse_patch = (
        "(function(){try{if(!window.MediaSource||!MediaSource.isTypeSupported||window.__ttMsePatched)return;"
        "window.__ttMsePatched=!0;var orig=MediaSource.isTypeSupported.bind(MediaSource),"
        "lim={width:7680,height:4320,framerate:60,bitrate:2e8};"
        "MediaSource.isTypeSupported=function(t){try{var s=String(t).split(';'),b=s[0];"
        "for(var i=1;i<s.length;i++){var p=s[i].trim();if(p.toLowerCase().indexOf('codecs=')===0)b+='; '+p;"
        "var kv=p.split('='),k=kv[0].toLowerCase(),v=parseFloat(kv[1]);"
        "if(Object.prototype.hasOwnProperty.call(lim,k)&&!isNaN(v)&&v>lim[k])return!1}"
        "return orig(b)}catch(e){return orig(t)}}}catch(e){}})();"
    )
    us = mse_patch + us

    old_filter = (
        "e.contents.tvBrowseRenderer.content.tvSurfaceContentRenderer.content.sectionListRenderer.contents="
        "e.contents.tvBrowseRenderer.content.tvSurfaceContentRenderer.content.sectionListRenderer.contents.filter(e=>!e.adSlotRenderer);"
    )
    new_filter = (
        "var __ttIsPromo=function(x){return !x||!!(x.adSlotRenderer||x.tvMastheadRenderer||x.carouselHeaderRenderer||x.statementBannerRenderer||x.bannerPromoRenderer||x.primetimePromoRenderer||x.mealbarPromoRenderer||x.brandVideoSingletonRenderer||x.adPlacementRenderer||x.promotedSparklesWebRenderer);};"
        "var __ttSurf=e.contents.tvBrowseRenderer.content.tvSurfaceContentRenderer;"
        "if(__ttSurf.header&&__ttIsPromo(__ttSurf.header)){__ttSurf.header=null;}"
        "__ttSurf.content.sectionListRenderer.contents=__ttSurf.content.sectionListRenderer.contents.filter(function(x){return !__ttIsPromo(x);});"
    )
    us = require_replace(us, old_filter, new_filter, "TizenTube home filter")

    us = require_replace(
        us,
        "C.shelfRenderer.content.horizontalListRenderer.items=C.shelfRenderer.content.horizontalListRenderer.items.filter(e=>!e.adSlotRenderer)",
        "C.shelfRenderer.content.horizontalListRenderer.items=C.shelfRenderer.content.horizontalListRenderer.items.filter(function(x){return !__ttIsPromo(x);})",
        "TizenTube shelf filter",
    )

    old_end = "if(null!=e&&null!==(a=e.contents)&&void 0!==a&&null!==(a=a.tvBrowseRenderer)"
    cont_patch = (
        "if(f&&e&&e.continuationContents&&e.continuationContents.sectionListContinuation&&Array.isArray(e.continuationContents.sectionListContinuation.contents)){"
        "var __ttIsP2=function(x){return !x||!!(x.adSlotRenderer||x.tvMastheadRenderer||x.carouselHeaderRenderer||x.statementBannerRenderer||x.bannerPromoRenderer||x.primetimePromoRenderer||x.mealbarPromoRenderer||x.brandVideoSingletonRenderer||x.adPlacementRenderer||x.promotedSparklesWebRenderer);};"
        "e.continuationContents.sectionListContinuation.contents=e.continuationContents.sectionListContinuation.contents.filter(function(x){return !__ttIsP2(x);});"
        "e.continuationContents.sectionListContinuation.contents.forEach(function(c){if(c&&c.shelfRenderer&&c.shelfRenderer.content&&c.shelfRenderer.content.horizontalListRenderer&&Array.isArray(c.shelfRenderer.content.horizontalListRenderer.items)){c.shelfRenderer.content.horizontalListRenderer.items=c.shelfRenderer.content.horizontalListRenderer.items.filter(function(x){return !__ttIsP2(x);});}});"
        "}"
    )
    us = require_replace(us, old_end, cont_patch + old_end, "TizenTube continuation filter")
    check_js(us, "TizenTube/service/dist/userScript.js")
    return us


def patch_tizentube(src: Path, dst: Path, userscript_path: Path | None, tv_ip: str | None) -> None:
    print(f"[TizenTube] {src.name} -> {dst.name}")
    fast_index = strip_js_comments((SCRIPTS_DIR / "tizentube-proxy.js").read_text(encoding="utf-8"))
    check_js(fast_index, "TizenTube/service/dist/index.js")
    us = optimize_tizentube_userscript(load_userscript(userscript_path))

    with zipfile.ZipFile(src, "r") as zin:
        legacy = zin.read("service/dist/index.js").decode("utf-8")

    legacy = require_replace(
        legacy,
        "  function createHostCertificate(hostname) {\n    var keys = forge.pki.rsa.generateKeyPair(2048);",
        """  function createHostCertificate(hostname) {
    var cacheFile = '/home/owner/share/tizentube-host-' + hostname + '.json';
    try {
      if (fs.existsSync(cacheFile)) {
        var cached = JSON.parse(fs.readFileSync(cacheFile, 'utf8'));
        if (cached && cached.key && cached.cert && cached.caSerial === caCertificate.serialNumber && cached.expiresAt > Date.now() + 7 * 86400000) {
          return { key: cached.key, cert: cached.cert };
        }
      }
    } catch (e) {}
    var keys = forge.pki.rsa.generateKeyPair(2048);""",
        "TizenTube legacy cert read",
    )
    legacy = require_replace(
        legacy,
        """    certificate.sign(caPrivateKey, forge.md.sha256.create());
    return {
      key: forge.pki.privateKeyToPem(keys.privateKey),
      cert: forge.pki.certificateToPem(certificate) + forge.pki.certificateToPem(caCertificate)
    };
  }""",
        """    certificate.sign(caPrivateKey, forge.md.sha256.create());
    var result = {
      key: forge.pki.privateKeyToPem(keys.privateKey),
      cert: forge.pki.certificateToPem(certificate) + forge.pki.certificateToPem(caCertificate)
    };
    try {
      fs.writeFileSync(cacheFile, JSON.stringify({
        caSerial: caCertificate.serialNumber,
        expiresAt: certificate.validity.notAfter.getTime(),
        key: result.key,
        cert: result.cert
      }));
    } catch (e) {}
    return result;
  }""",
        "TizenTube legacy cert write",
    )
    legacy = require_replace(
        legacy,
        "  var ytCertWWW = createHostCertificate('www.youtube.com');\n  var ytCert = createHostCertificate('youtube.com');",
        """  var ytCertWWW = createHostCertificate('www.youtube.com');
  var ytCert = createHostCertificate('youtube.com');
  var ytHttpsMod = parseInt(process.version.split('.')[0].replace('v', '')) >= 13 ? ogHttps : https;
  var ytKeepAliveAgent = ytHttpsMod.Agent ? new ytHttpsMod.Agent({ keepAlive: true, maxSockets: 16, keepAliveMsecs: 30000 }) : undefined;
  var localUserScriptBuf = null;
  try { localUserScriptBuf = fs.readFileSync(__dirname + '/userScript.js'); } catch (e) {}""",
        "TizenTube legacy agent & script",
    )
    legacy = require_replace(
        legacy,
        """      var httpServer = http.createServer(function (request, response) {
        var isTvPath = request.url === '/tv' || request.url.startsWith('/tv?');
        var reqHeaders = Object.assign({}, request.headers);
        if (isTvPath) reqHeaders['accept-encoding'] = 'identity';
        var httpsModule = parseInt(process.version.split('.')[0].replace('v', '')) >= 13 ? ogHttps : https;
        var targetRequest = httpsModule.request({
          hostname,
          port,
          method: request.method,
          path: request.url,
          headers: reqHeaders,
          servername: hostname,
          rejectUnauthorized: true,
          maxHeaderSize: 1024 * 1024
        },""",
        """      var httpServer = http.createServer(function (request, response) {
        if (localUserScriptBuf && (request.url === '/__tt_userscript.js' || request.url.startsWith('/__tt_userscript.js?'))) {
          response.writeHead(200, { 'content-type': 'application/javascript; charset=utf-8', 'content-length': localUserScriptBuf.length, 'cache-control': 'public, max-age=86400', 'connection': 'close' });
          return response.end(localUserScriptBuf);
        }
        var isTvPath = request.url === '/tv' || request.url.startsWith('/tv?');
        var reqHeaders = Object.assign({}, request.headers);
        if (isTvPath) reqHeaders['accept-encoding'] = 'identity';
        var httpsModule = ytHttpsMod;
        var targetRequest = httpsModule.request({
          hostname,
          port,
          method: request.method,
          path: request.url,
          headers: reqHeaders,
          servername: hostname,
          rejectUnauthorized: true,
          agent: ytKeepAliveAgent,
          maxHeaderSize: 1024 * 1024
        },""",
        "TizenTube legacy mitm",
    )
    legacy = require_replace(
        legacy,
        """body = body.replace('</body>', `<script src="https://cdn.jsdelivr.net/npm/@foxreis/tizentube/dist/userScript.js?ver=${Date.now()}"></script></body>`);""",
        """body = body.replace('</body>', localUserScriptBuf ? '<script src="/__tt_userscript.js"></script></body>' : `<script src="https://cdn.jsdelivr.net/npm/@foxreis/tizentube/dist/userScript.js?ver=${Date.now()}"></script></body>`);""",
        "TizenTube legacy inject",
    )
    legacy = require_replace(
        legacy,
        "        request.pipe(targetRequest);\n      });\n      httpServer.emit(",
        "        response.on('close', function () { if (!response.finished) targetRequest.destroy(); });\n        request.pipe(targetRequest);\n      });\n      httpServer.emit(",
        "TizenTube legacy abandon",
    )
    # Backport PR #808 dans legacy.js : restreindre le proxy à la télé elle-même
    legacy = require_replace(
        legacy,
        "  proxyServer.listen(proxyPort, '0.0.0.0');",
        "  proxyServer.on('connection', function (s) { var r = s.remoteAddress || '', l = s.localAddress || ''; if (r !== l && !/^127\\./.test(r) && r !== '::1' && r !== '::ffff:127.0.0.1') s.destroy(); });\n  proxyServer.listen(proxyPort, '0.0.0.0');",
        "TizenTube legacy PR #808",
    )
    legacy_raw_before = len(legacy)
    legacy_stripped = strip_js_comments(legacy)
    # Ne garde la version sans commentaires que si node --check valide (sécurité absolue)
    check_js(legacy_stripped, f"TizenTube/service/dist/legacy.js ({legacy_raw_before:,} -> {len(legacy_stripped):,} o)")
    legacy = legacy_stripped

    # Fichiers de dev jamais exécutés par Tizen (seul service/dist/* tourne)
    unused_dev = {
        "service/babel.config.json",
        "service/build-service.js",
        "service/index.js",
        "service/package-lock.json",
        "service/package.json",
    }

    with zipfile.ZipFile(src, "r") as zin, zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            name = item.filename
            if name in ("signature1.xml", "author-signature.xml") or name in unused_dev or name.startswith("service/utils/"):
                continue
            data = zin.read(name)
            if name == "service/dist/index.js":
                zout.writestr("service/dist/index.js", fast_index.encode("utf-8"))
                zout.writestr("service/dist/legacy.js", legacy.encode("utf-8"))
                continue
            if name == "config.xml":
                cfg = data.decode("utf-8")
                if tv_ip:
                    cfg = re.sub(r"--proxy=http://[^:\s\"]+:8101", f"--proxy=http://{tv_ip}:8101", cfg)
                ET.fromstring(cfg)
                data = cfg.encode("utf-8")
            zout.writestr(item, data)
        zout.writestr("service/dist/userScript.js", us.encode("utf-8"))

    print(f"  OK : {src.stat().st_size:,} -> {dst.stat().st_size:,} o")


def main() -> int:
    ap = argparse.ArgumentParser(description="Patcher TizenTube Cobalt (.wgt) avec proxy pur Node 8 Ko et userScript allégé.")
    ap.add_argument("entree", type=Path, help="Paquet TizenTubeCobalt .wgt d'origine")
    ap.add_argument("-o", "--sortie", type=Path, default=ROOT / "construit/TizenTubeCobalt-opti.wgt", help="Paquet .wgt de sortie")
    ap.add_argument("--userscript", type=Path, default=None, help="Fichier userScript.js local (sinon téléchargé depuis jsDelivr)")
    ap.add_argument("--tv-ip", type=str, default=None, help="IP LAN de la télé pour le proxy Tizen 9 (ex. 192.168.1.X)")
    args = ap.parse_args()
    args.sortie.parent.mkdir(parents=True, exist_ok=True)
    patch_tizentube(args.entree, args.sortie, args.userscript, args.tv_ip)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
