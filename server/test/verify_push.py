# Comprueba con otra implementación (Python cryptography) que el aviso cifrado y la firma VAPID son correctos.
import base64, json, struct, sys
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives import hashes, hmac
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
d = json.load(open('/tmp/pf-push.json'))
ub = lambda s: base64.urlsafe_b64decode(s + '=' * (-len(s) % 4))
def H(k, m):
    h = hmac.HMAC(k, hashes.SHA256()); h.update(m); return h.finalize()
body = base64.b64decode(d['body'])
salt, rs, idlen = body[:16], struct.unpack('>I', body[16:20])[0], body[20]
as_pub = body[21:21 + idlen]; ct = body[21 + idlen:]
j = d['uaPriv']; priv = ec.derive_private_key(int.from_bytes(ub(j['d']), 'big'), ec.SECP256R1())
ua_pub = priv.public_key().public_bytes(__import__('cryptography.hazmat.primitives.serialization', fromlist=['x']).Encoding.X962, __import__('cryptography.hazmat.primitives.serialization', fromlist=['x']).PublicFormat.UncompressedPoint)
shared = priv.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), as_pub))
auth = ub(d['authSecret'])
ikm = H(H(auth, shared), b'WebPush: info\x00' + ua_pub + as_pub + b'\x01')
prk = H(salt, ikm)
cek = H(prk, b'Content-Encoding: aes128gcm\x00\x01')[:16]; nonce = H(prk, b'Content-Encoding: nonce\x00\x01')[:12]
pt = AESGCM(cek).decrypt(nonce, ct, None)
assert pt.endswith(b'\x02') and rs == 4096
msg = json.loads(pt[:-1]); print('  OK   Aviso descifrado:', msg)
tok = d['auth'].split('t=')[1].split(',')[0]; k = d['auth'].split('k=')[1]
h, p, s = tok.split('.'); claims = json.loads(ub(p))
assert claims['aud'] == 'https://web.push.apple.com' and claims['sub'].startswith('https://')
pub = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ub(k)); sig = ub(s)
pub.verify(encode_dss_signature(int.from_bytes(sig[:32], 'big'), int.from_bytes(sig[32:], 'big')), (h + '.' + p).encode(), ec.ECDSA(hashes.SHA256()))
assert k == d['vapidPub']
print('  OK   Firma VAPID válida para', claims['aud'])
