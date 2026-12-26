#!/usr/bin/env python3
from __future__ import annotations
import json, subprocess, sys, tempfile, time, xml.etree.ElementTree as ET, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
subprocess.run(["node", "--check", str(ROOT / "scripts/tizentube-proxy.js")], check=True)
abandons = ["node", str(ROOT / "tools/essai-abandons.js")]
subprocess.run(abandons, check=True)

us_buf = b"/* test */ window.__tt = 1;"
if len(sys.argv) > 1:
    p = Path(sys.argv[1])
    with zipfile.ZipFile(p, "r") as z:
        assert z.testzip() is None
        ET.fromstring(z.read("config.xml").decode("utf-8"))
        us_buf = z.read("service/dist/userScript.js")
        assert b"enableAnimations=!1" in us_buf and b"__ttIsPromo" in us_buf
        assert b"__ttMsePatched" in us_buf and b"447,448,449" in us_buf
        assert b"tlh:{translation:" not in us_buf
        assert "service/package-lock.json" not in z.namelist()
        with tempfile.TemporaryDirectory() as td:
            for name in z.namelist():
                if name.endswith(".js"):
                    f = Path(td) / Path(name).name
                    f.write_bytes(z.read(name))
                    subprocess.run(["node", "--check", str(f)], check=True)
            for f in ("index.js", "legacy.js"):
                subprocess.run([*abandons, str(Path(td) / f)], check=True)
    print(f"OK .wgt TizenTube ({p.stat().st_size:,} o)")

with tempfile.TemporaryDirectory() as td:
    td_path = Path(td)
    share = td_path / "share"
    (share / "tizentube-content").mkdir(parents=True)
    proxy_dst = td_path / "index.js"
    proxy_dst.write_text((ROOT / "scripts/tizentube-proxy.js").read_text(encoding="utf-8"), encoding="utf-8")
    (td_path / "userScript.js").write_bytes(us_buf)
    ca_key, ca_crt = share / "tizentube-ca.key", share / "tizentube-ca.crt"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                    "-keyout", str(ca_key), "-out", str(ca_crt), "-days", "30", "-subj", "/CN=TestCA"],
                   check=True, capture_output=True)
    for host in ("www.youtube.com", "youtube.com"):
        (share / f"tizentube-host-{host}.json").write_text(json.dumps({
            "caSerial": "01", "expiresAt": int((time.time() + 86400 * 100) * 1000),
            "key": ca_key.read_text(), "cert": ca_crt.read_text(),
        }))
    runner = td_path / "run.js"
    runner.write_text(f"""
process.env.TT_TEST_MODE = '1';
process.env.TT_SHARE_DIR = {json.dumps(str(share))};
process.env.TT_PROXY_PORT = '18112';
process.env.TT_PROXY_HOST = '127.0.0.1';
const assert = require('assert'), net = require('net'), tls = require('tls');
const mod = require({json.dumps(str(proxy_dst))});
assert.strictEqual(typeof mod.onStart, 'function');
assert.strictEqual(typeof mod.onRequest, 'function');
assert.strictEqual(typeof mod.onStop, 'function');
assert.strictEqual(mod.canUseFastPath(), true);
assert.strictEqual(mod.isBlockedAdHost('googleads.g.doubleclick.net'), true);
assert.strictEqual(mod.isBlockedAdHost('s.youtube.com'), false);
const srv = mod.startFastProxy();
srv.on('listening', () => {{
  const s1 = net.connect(18112, '127.0.0.1', () => s1.write('CONNECT doubleclick.net:443 HTTP/1.1\\r\\nHost: doubleclick.net:443\\r\\n\\r\\n'));
  let d1 = ''; s1.on('data', c => d1 += c);
  s1.on('close', () => {{
    assert.strictEqual(d1, '');
    const s2 = net.connect(18112, '127.0.0.1', () => s2.write('CONNECT www.youtube.com:443 HTTP/1.1\\r\\nHost: www.youtube.com:443\\r\\n\\r\\n'));
    s2.once('data', chunk => {{
      assert(chunk.toString().includes('200 Connection Established'));
      const sock = tls.connect({{ socket: s2, servername: 'www.youtube.com', rejectUnauthorized: false }}, () => {{
        sock.write('GET /__tt_userscript.js HTTP/1.1\\r\\nHost: www.youtube.com\\r\\nConnection: close\\r\\n\\r\\n');
      }});
      const bufs = []; sock.on('data', c => bufs.push(c));
      sock.on('end', () => {{ assert(Buffer.concat(bufs).toString().startsWith('HTTP/1.1 200 OK')); srv.close(); process.exit(0); }});
    }});
  }});
}});
setTimeout(() => process.exit(1), 5000);
""")
    subprocess.run(["node", str(runner)], check=True)
print("OK proxy TizenTube TLS/MITM + RAM + coupure pub 0 ms")
