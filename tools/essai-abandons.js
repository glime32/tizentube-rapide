'use strict';
// Une réponse abandonnée par la télé doit rendre sa connexion vers YouTube, sinon tout bloque après 16.
// Le vrai relais tourne ici, avec un faux YouTube sur 127.0.0.1.
//   node tools/essai-abandons.js [scripts/tizentube-proxy.js | legacy.js du paquet]
const assert = require('assert');
const { execFileSync } = require('child_process');
const fs = require('fs');
const http = require('http');
const https = require('https');
const net = require('net');
const os = require('os');
const path = require('path');
const tls = require('tls');

const fichier = path.resolve(process.argv[2] || path.join(__dirname, '../scripts/tizentube-proxy.js'));
const GROS = 4 * 1024 * 1024;
const dossier = fs.mkdtempSync(path.join(os.tmpdir(), 'tizentube-essai-'));
process.on('exit', () => fs.rmSync(dossier, { recursive: true, force: true }));

execFileSync('openssl', ['req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '30', '-subj', '/CN=essai',
  '-keyout', dossier + '/cle', '-out', dossier + '/cert'], { stdio: 'ignore' });
const cle = fs.readFileSync(dossier + '/cle', 'utf8');
const cert = fs.readFileSync(dossier + '/cert', 'utf8');

let connexions = 0;
const site = https.createServer({ key: cle, cert, keepAliveTimeout: 60000 }, (demande, reponse) => {
  if (demande.url === '/gros') return reponse.end(Buffer.alloc(GROS));
  if (demande.url === '/lent') return setTimeout(() => reponse.end('ok'), 500);
  reponse.end(demande.url === '/tv' ? '<body></body>' : 'ok');
});
site.on('secureConnection', () => connexions++);

const ecouter = (serveur) => new Promise((ok) => serveur.listen(0, '127.0.0.1', () => ok(serveur.address().port)));
const versSite = (portSite) => (options, suite) => vraiRequest(
  Object.assign({}, options, { hostname: '127.0.0.1', port: portSite, rejectUnauthorized: false }), suite);
const vraiRequest = https.request;

async function relaisRapide(portSite) {
  fs.mkdirSync(dossier + '/tizentube-content');
  for (const hote of ['www.youtube.com', 'youtube.com']) {
    fs.writeFileSync(`${dossier}/tizentube-host-${hote}.json`,
      JSON.stringify({ expiresAt: Date.now() + 100 * 86400000, key: cle, cert }));
  }
  Object.assign(process.env, { TT_TEST_MODE: '1', TT_SHARE_DIR: dossier, TT_PROXY_PORT: '0', TT_PROXY_HOST: '127.0.0.1' });
  https.request = versSite(portSite);
  const serveur = require(fichier).startFastProxy();
  await new Promise((ok) => serveur.on('listening', ok));
  const port = serveur.address().port;
  return () => new Promise((ok, rate) => {
    const s = net.connect(port, '127.0.0.1', () => s.write('CONNECT www.youtube.com:443 HTTP/1.1\r\n\r\n'));
    s.on('error', rate);
    s.once('data', () => {
      const t = tls.connect({ socket: s, servername: 'www.youtube.com', rejectUnauthorized: false }, () => ok(t));
    });
  });
}

// legacy.js démarre tout le service : on n'en prend que la fonction qui relaie, telle qu'elle est écrite.
async function relaisDeSecours(portSite, code) {
  const debut = code.indexOf('function (request, response) {', code.indexOf('var tlsServer = new tls.Server('));
  const fin = code.indexOf('httpServer.emit(', debut);
  assert(debut > 0 && fin > debut, 'relais introuvable dans legacy.js');
  const relayer = code.slice(debut, code.lastIndexOf(')', fin));
  const agent = /var ytKeepAliveAgent = (.*?);\n/.exec(code)[1];
  const faux = { Agent: https.Agent, request: versSite(portSite) };
  const fonction = new Function('ytHttpsMod', 'hostname', 'port', 'localUserScriptBuf',
    `var ytKeepAliveAgent = ${agent}; return ${relayer};`)(faux, 'www.youtube.com', 443, Buffer.from('1'));
  const port = await ecouter(http.createServer(fonction));
  return () => new Promise((ok) => { const s = net.connect(port, '127.0.0.1', () => ok(s)); });
}

async function demander(ouvrir, chemin, quand) {
  const prise = await ouvrir();
  prise.on('error', () => {});
  return new Promise((ok) => {
    const finir = (r) => { clearTimeout(limite); prise.destroy(); ok(r); };
    const limite = setTimeout(finir, 8000, 'BLOQUÉ');
    const d = http.get({ path: chemin, headers: { host: 'www.youtube.com', connection: 'keep-alive' }, createConnection: () => prise }, (r) => {
      if (quand === 'pendant') return r.once('data', () => finir('abandon'));
      const recu = [];
      r.on('data', (c) => recu.push(c)).on('end', () => finir(Buffer.concat(recu)));
    });
    d.on('error', () => finir('erreur'));
    if (quand === 'avant') setTimeout(finir, 50, 'abandon');
  });
}

(async () => {
  const portSite = await ecouter(site);
  const code = fs.readFileSync(fichier, 'utf8');
  const ouvrir = await (code.includes('startFastProxy') ? relaisRapide(portSite) : relaisDeSecours(portSite, code));
  const petit = async () => String(await demander(ouvrir, '/petit'));

  for (let i = 0; i < 20; i++) assert.strictEqual(await petit(), 'ok');
  console.log(`20 demandes normales : ${connexions} connexion(s) vers le site`);
  const reutilise = connexions === 1;

  assert.strictEqual((await demander(ouvrir, '/gros')).length, GROS);
  assert(String(await demander(ouvrir, '/tv')).includes('<script src='));

  let bloque = false;
  for (const [quand, chemin] of [['pendant', '/gros'], ['avant', '/lent']]) {
    await Promise.all(Array.from({ length: 20 }, () => demander(ouvrir, chemin, quand)));
    const r = await petit();
    console.log(`20 abandons ${quand} la réponse : la demande suivante ${r === 'ok' ? 'répond' : r}`);
    bloque = bloque || r !== 'ok';
  }
  process.exit(reutilise && !bloque ? 0 : 1);
})().catch((e) => { console.error(e); process.exit(1); });
