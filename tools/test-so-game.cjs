const fs = require('node:fs'), assert = require('node:assert/strict')
const src = fs.readFileSync('panel/ov_online_badge.js','utf8')
const fn = new Function(src.slice(src.indexOf('function soGameConfig'),src.indexOf('    const game = !mode'))+';return soGameConfig')()
const cfg = '[Interface]\nPrivateKey = dummy\nDNS = 192.0.2.1\n\n[Peer]\nPublicKey = dummy\nEndpoint = example.org:1234\nAllowedIPs = 0.0.0.0/0\n'
for (const text of [cfg,cfg.replaceAll('\n','\r\n')]) {
 const out = fn(text,'192.0.2.3,192.0.2.3 192.0.2.7')
 assert(out.includes('AllowedIPs = 192.0.2.3/32, 192.0.2.7/32'))
 assert(!out.includes('DNS') && !out.includes('0.0.0.0/0'))
}
for (const bad of ['','999.0.0.1','0.0.0.0/0','a']) assert.throws(()=>fn(cfg,bad))
for (const bad of [cfg+cfg,cfg+'PostUp = x','']) assert.throws(()=>fn(bad,'192.0.2.1'))
console.log('SO Game OK')
