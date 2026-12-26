"use strict";
// Proxy rapide en Node pur pour TizenTube Cobalt sur Tizen 9 (environ 8 Ko).
// Une fois les certificats hôtes mis en cache sur disque, ne charge ni Express,
// ni node-forge, ni adbhost, ni chrome-remote-interface, ni le port 8100.

const fs = require('fs');
const http = require('http');
const https = require('https');
const net = require('net');
const tls = require('tls');
const url = require('url');

const SHARE_DIR = process.env.TT_SHARE_DIR || '/home/owner/share';
const PROXY_PORT = Number(process.env.TT_PROXY_PORT || 8101);
const PROXY_HOST = process.env.TT_PROXY_HOST || '0.0.0.0';
const NODE_MAJOR = parseInt(process.version.slice(1).split('.')[0], 10) || 0;

function loadCachedCert(hostname) {
  try {
    const p = SHARE_DIR + '/tizentube-host-' + hostname + '.json';
    if (!fs.existsSync(p)) return null;
    const c = JSON.parse(fs.readFileSync(p, 'utf8'));
    if (c && c.key && c.cert && c.expiresAt > Date.now() + 7 * 86400000) {
      return { key: c.key, cert: c.cert };
    }
  } catch (e) {}
  return null;
}

function canUseFastPath() {
  if (NODE_MAJOR < 13) return false;
  if (!fs.existsSync(SHARE_DIR + '/tizentube-content')) return false;
  if (!fs.existsSync(SHARE_DIR + '/tizentube-ca.crt')) return false;
  return !!(loadCachedCert('www.youtube.com') && loadCachedCert('youtube.com'));
}

// Hôtes strictement publicitaires (s.youtube.com est laissé libre pour l'historique).
const AD_BLOCK_SUFFIXES = [
  'doubleclick.net',
  'googleadservices.com',
  'googlesyndication.com',
  'adservice.google.com',
  'adservice.google.fr',
  'fundingchoicesmessages.google.com'
];

function isBlockedAdHost(host) {
  const h = String(host || '').toLowerCase();
  for (let i = 0; i < AD_BLOCK_SUFFIXES.length; i++) {
    const s = AD_BLOCK_SUFFIXES[i];
    if (h === s || h.endsWith('.' + s)) return true;
  }
  return false;
}

function startFastProxy() {
  const certWWW = loadCachedCert('www.youtube.com');
  const certRoot = loadCachedCert('youtube.com');
  const ctxWWW = tls.createSecureContext(certWWW);
  const ctxRoot = tls.createSecureContext(certRoot);

  const ytAgent = new https.Agent({
    keepAlive: true,
    maxSockets: 16,
    keepAliveMsecs: 30000
  });

  let userScriptBuf = null;
  try {
    userScriptBuf = fs.readFileSync(__dirname + '/userScript.js');
  } catch (e) {}

  const CSP_HEADER = [
    "default-src * data: blob: 'unsafe-inline' 'unsafe-eval'",
    'img-src * https://dearrow-thumb.ajay.app data: blob:',
    'media-src * data: blob:',
    "script-src * https://cdn.jsdelivr.net https://sponsor.ajay.app data: blob: 'unsafe-inline' 'unsafe-eval'",
    "style-src * data: blob: 'unsafe-inline'",
    'connect-src * https://cdn.jsdelivr.net https://sponsor.ajay.app https://dearrow-thumb.ajay.app',
    'font-src * data:'
  ].join('; ');

  const mitmHttpServer = http.createServer((request, response) => {
    if (userScriptBuf && (request.url === '/__tt_userscript.js' || request.url.startsWith('/__tt_userscript.js?'))) {
      response.writeHead(200, {
        'content-type': 'application/javascript; charset=utf-8',
        'content-length': userScriptBuf.length,
        'cache-control': 'public, max-age=86400',
        'connection': 'close'
      });
      return response.end(userScriptBuf);
    }

    const hostname = request.socket.__ttHost || 'www.youtube.com';
    const port = request.socket.__ttPort || 443;
    const isTvPath = request.url === '/tv' || request.url.startsWith('/tv?');
    const reqHeaders = Object.assign({}, request.headers);
    if (isTvPath) reqHeaders['accept-encoding'] = 'identity';

    const targetRequest = https.request({
      hostname,
      port,
      method: request.method,
      path: request.url,
      headers: reqHeaders,
      servername: hostname,
      rejectUnauthorized: true,
      agent: ytAgent,
      maxHeaderSize: 1024 * 1024
    }, (targetResponse) => {
      const headers = Object.assign({}, targetResponse.headers);
      if (!isTvPath) {
        response.writeHead(targetResponse.statusCode, headers);
        return targetResponse.pipe(response);
      }

      delete headers['content-security-policy'];
      delete headers['content-security-policy-report-only'];
      headers['content-security-policy'] = CSP_HEADER;

      const chunks = [];
      targetResponse.on('data', (c) => chunks.push(c));
      targetResponse.on('end', () => {
        let body = Buffer.concat(chunks).toString('utf8');
        delete headers['content-length'];
        delete headers['transfer-encoding'];
        delete headers['content-encoding'];
        delete headers['connection'];

        body = body.replace(/<meta\b[^>]*http-equiv\s*=\s*["']Content-Security-Policy(?:-Report-Only)?["'][^>]*>/gi, '');
        const tag = userScriptBuf
          ? '<script src="/__tt_userscript.js"></script></body>'
          : `<script src="https://cdn.jsdelivr.net/npm/@foxreis/tizentube/dist/userScript.js?ver=${Date.now()}"></script></body>`;
        body = body.replace('</body>', tag);

        headers['content-length'] = Buffer.byteLength(body, 'utf8');
        headers['connection'] = 'close';
        headers['content-encoding'] = 'identity';
        response.writeHead(targetResponse.statusCode, headers);
        response.end(body);
      });
    });

    targetRequest.on('error', () => {
      try { response.destroy(); } catch (e) {}
    });
    // La télé est partie avant la fin : sans ça, la connexion reste prise et tout bloque après 16.
    response.on('close', () => {
      if (!response.writableEnded) targetRequest.destroy();
    });
    request.pipe(targetRequest);
  });

  const mitmTlsServer = new tls.Server({
    key: certWWW.key,
    cert: certWWW.cert,
    SNICallback: (servername, cb) => {
      cb(null, servername === 'www.youtube.com' ? ctxWWW : ctxRoot);
    }
  });

  mitmTlsServer.on('secureConnection', (tlsSocket) => {
    try { tlsSocket.setNoDelay(true); } catch (e) {}
    tlsSocket.__ttHost = tlsSocket.servername || 'www.youtube.com';
    tlsSocket.__ttPort = 443;
    mitmHttpServer.emit('connection', tlsSocket);
  });
  mitmTlsServer.on('tlsClientError', (_err, sock) => {
    try { sock.destroy(); } catch (e) {}
  });

  function tunnel(hostname, port, clientSocket, initialData) {
    try { clientSocket.setNoDelay(true); } catch (e) {}
    const targetSocket = net.connect(port, hostname, () => {
      try { targetSocket.setNoDelay(true); } catch (e) {}
      clientSocket.write('HTTP/1.1 200 Connection Established\r\n\r\n');
      if (initialData && initialData.length) targetSocket.write(initialData);
      clientSocket.pipe(targetSocket);
      targetSocket.pipe(clientSocket);
    });
    targetSocket.on('error', () => clientSocket.destroy());
    clientSocket.on('error', () => targetSocket.destroy());
  }

  const proxyServer = http.createServer((request, response) => {
    const targetUrl = url.parse(request.url);
    if (isBlockedAdHost(targetUrl.hostname)) {
      response.writeHead(204);
      return response.end();
    }
    const targetRequest = http.request({
      hostname: targetUrl.hostname,
      port: targetUrl.port || 80,
      method: request.method,
      path: (targetUrl.pathname || '/') + (targetUrl.search || ''),
      headers: request.headers
    }, (targetResponse) => {
      response.writeHead(targetResponse.statusCode, targetResponse.headers);
      targetResponse.pipe(response);
    });
    targetRequest.on('error', () => response.destroy());
    request.pipe(targetRequest);
  });

  proxyServer.on('connect', (request, clientSocket, initialData) => {
    const parts = request.url.split(':');
    const hostname = parts[0];
    const port = Number(parts[1] || 443);

    if (isBlockedAdHost(hostname)) {
      return clientSocket.destroy();
    }
    if (hostname !== 'www.youtube.com' && hostname !== 'youtube.com') {
      return tunnel(hostname, port, clientSocket, initialData);
    }
    try { clientSocket.setNoDelay(true); } catch (e) {}
    clientSocket.write('HTTP/1.1 200 Connection Established\r\n\r\n');
    if (initialData && initialData.length) clientSocket.unshift(initialData);
    mitmTlsServer.emit('connection', clientSocket);
  });

  // PR amont #808 : n'accepter que les connexions locales (télé elle-même ou loopback)
  proxyServer.on('connection', (socket) => {
    const r = (socket.remoteAddress || '').replace(/^::ffff:/, '');
    const l = (socket.localAddress || '').replace(/^::ffff:/, '');
    if (r !== l && !/^127\./.test(r) && r !== '::1') {
      socket.destroy();
    }
  });

  proxyServer.listen(PROXY_PORT, PROXY_HOST);
  return proxyServer;
}

let started = false;
function bootService() {
  if (started) return;
  started = true;
  if (canUseFastPath()) {
    try {
      startFastProxy();
      return;
    } catch (e) {}
  }
  require('./legacy.js');
}

// Sur Tizen 9, le moteur de services charge ce fichier via require() (require.main !== module).
if (!process.env.TT_TEST_MODE) {
  bootService();
}

module.exports = {
  onStart: () => { bootService(); },
  onRequest: () => {},
  onStop: () => {},
  startFastProxy,
  canUseFastPath,
  isBlockedAdHost
};
