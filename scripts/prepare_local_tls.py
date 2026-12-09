"""Create a local development CA and localhost identity; never install system trust."""
from pathlib import Path
import os
import subprocess
ROOT=Path(__file__).resolve().parents[1]
def main():
    target=ROOT/'.local-tls'
    target.mkdir(mode=0o700,exist_ok=True)
    if any(target.iterdir()):
        raise SystemExit('Refusing to overwrite existing TLS files; inspect them first')
    def openssl(*args):
        subprocess.run(['openssl',*args],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    previous=os.umask(0o077)
    try:
        openssl('req','-x509','-newkey','rsa:3072','-nodes','-keyout',str(target/'ca-key.pem'),'-out',str(target/'ca.pem'),'-days','365','-subj','/CN=Finanzas AI Local Development CA','-addext','basicConstraints=critical,CA:TRUE,pathlen:0','-addext','keyUsage=critical,keyCertSign,cRLSign')
        openssl('req','-new','-newkey','rsa:2048','-nodes','-keyout',str(target/'key.pem'),'-out',str(target/'server.csr'),'-subj','/CN=localhost')
        (target/'server.ext').write_text('basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature,keyEncipherment\nextendedKeyUsage=serverAuth\nsubjectAltName=DNS:localhost,IP:127.0.0.1,IP:::1\n')
        openssl('x509','-req','-in',str(target/'server.csr'),'-CA',str(target/'ca.pem'),'-CAkey',str(target/'ca-key.pem'),'-CAcreateserial','-out',str(target/'cert.pem'),'-days','90','-sha256','-extfile',str(target/'server.ext'))
        openssl('verify','-CAfile',str(target/'ca.pem'),'-verify_hostname','localhost',str(target/'cert.pem'))
    finally:
        os.umask(previous)
    print('Local TLS prepared. No macOS trust was installed.')
if __name__=='__main__':main()
