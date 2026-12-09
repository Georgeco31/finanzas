"""One-command disposable full stack. Never launches the production financial agent."""
from pathlib import Path
import argparse,json,os,socket,subprocess,sys
ROOT=Path(__file__).resolve().parents[1]
def available(port):
    with socket.socket() as s:s.bind(('127.0.0.1',port))
def main():
    parser=argparse.ArgumentParser();parser.add_argument('--web-port',type=int,default=3000);parser.add_argument('--backend-port',type=int,default=9443);args=parser.parse_args()
    for p in (args.web_port,args.backend_port):
        if not 1024<=p<=65535:parser.error('Use unprivileged local ports')
        available(p) # Refuse occupied ports; do not kill or replace another service.
    if args.web_port==args.backend_port:parser.error('Use distinct listeners')
    if not (ROOT/'apps/web/.next/BUILD_ID').is_file():raise SystemExit('First run: npm --prefix apps/web run build')
    children=[]
    try:
        backend=subprocess.Popen([sys.executable,'-B',str(ROOT/'scripts/serve_phase5_fixture.py'),'--port',str(args.backend_port)],cwd=ROOT,stdout=subprocess.PIPE,text=True,env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'})
        children.append(backend);line=backend.stdout.readline()
        if not line:raise RuntimeError('Fixture failed before readiness')
        metadata=json.loads(line);fixture=json.loads(Path(metadata['fixture']).read_text());base=Path(fixture['root'])
        environment={**os.environ,'NODE_ENV':'production','NEXT_TELEMETRY_DISABLED':'1','FINANZAS_WEB_ORIGIN':f'https://localhost:{args.web_port}','FINANZAS_BACKEND_ORIGIN':fixture['backend_origin'],'FINANZAS_BACKEND_CA':fixture['ca'],'FINANZAS_TLS_CERT':str(base/'cert.pem'),'FINANZAS_TLS_KEY':str(base/'key.pem')}
        for name in ['GOOGLE_API_KEY','AGENTOS_SIGNING_KEY']:
            environment.pop(name,None)
        web=subprocess.Popen(['node','server.mjs'],cwd=ROOT/'apps/web',env=environment);children.append(web)
        print('Disposable data only; controlled model; schema-5 migration completed.',flush=True)
        print('Fixture metadata:',metadata['fixture'],flush=True)
        print('Stop both test services with Ctrl+C.',flush=True)
        web.wait()
    except KeyboardInterrupt:pass
    finally:
        for child in reversed(children):
            if child.poll() is None:
                child.terminate()
                try:child.wait(5)
                except subprocess.TimeoutExpired:child.kill();child.wait(3)
if __name__=='__main__':main()
