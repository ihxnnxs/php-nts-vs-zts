import os, time, subprocess as sp, json, signal, socket, sqlite3, random, itertools, sys, fcntl
from pathlib import Path
from run import root, FCGI, metrics, expected

lock=open('build/matrix.lock','w')
fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
smoke='--smoke' in sys.argv
short=not smoke and '--full' not in sys.argv
warm,seconds=(.2,.5) if smoke else (10,30)
output=root/('pilot.jsonl' if smoke else 'matrix.jsonl')
if short:
    warm,seconds=3,10
    output=root/'short.jsonl'
    def abort(*args):
        raise SystemExit(124)
    signal.signal(signal.SIGTERM,abort)
    signal.signal(signal.SIGALRM,abort)
    signal.alarm(765)
sock=str(root/'build/matrix.sock')
db=sqlite3.connect('build/posts.db')
db.execute('CREATE TABLE IF NOT EXISTS posts(id INTEGER PRIMARY KEY,title TEXT,author INTEGER)')
db.executemany('INSERT OR REPLACE INTO posts VALUES(?,?,?)',((i,f'Post {i}',i%10) for i in range(1,10001)))
db.commit()
db.close()
x=42
for _ in range(20000):x=(x*1664525+1013904223)&0xffffffff
def encode(obj):return json.dumps(obj,separators=(',',':')).encode()
answers={'feed':expected,'cpu':encode({'value':x}),'sql':encode([dict(id=i,title=f'Post {i}',author=i%10) for i in range(5001,5051)])}

def measure(engine,route,workers,clients,mode):
    d=root/'build'/mode
    ini=['-n','-d',f'extension={d}/sqlite/modules/sqlite3.so','-d','opcache.enable=1','-d','opcache.enable_cli=1','-d','opcache.jit=disable','-d','opcache.validate_timestamps=0','-d','display_errors=stderr']
    fc=FCGI(sock,'/'+route)
    (root/'build/packet').write_bytes(fc.msg)
    (root/'build/body').write_bytes(answers[route])
    if engine=='fpm':
        conf=root/'build/matrix.conf'
        conf.write_text(f'[global]\nerror_log={root}/build/fpm.log\n[bench]\nlisten={sock}\npm=static\npm.max_children={workers}\n')
        cmd=[d/'sapi/fpm/php-fpm',*ini,'-F','-y',conf]
        endpoint=sock
    else:
        with socket.socket() as s:
            s.bind(('127.0.0.1',0))
            port=s.getsockname()[1]
        endpoint=f'http://127.0.0.1:{port}/{route}'
        conf=root/'build/matrix.yaml'
        conf.write_text(f'''version: "3"
server:
  command: "{d}/sapi/cli/php {' '.join(ini)} {root}/app.php rr"
  relay: pipes
http:
  address: 127.0.0.1:{port}
  pool:
    num_workers: {workers}
logs:
  level: error
''')
        cmd=['build/rr','serve','-c',conf]
    def load(duration):
        return json.loads(sp.check_output(['taskset','-c','2,4','build/load',endpoint,'build/packet','build/body',str(clients),str(duration)],timeout=duration+20))
    with open('build/matrix.log','ab') as log:
        proc=sp.Popen(['taskset','-c','6,8,10,12',*cmd],env={**os.environ,'GOMAXPROCS':'4'},start_new_session=True,stdout=log,stderr=log)
        try:
            until=time.monotonic()+12
            while True:
                try:
                    if engine=='fpm':
                        assert fc()==answers[route]
                    else:
                        with socket.create_connection(('127.0.0.1',port),timeout=1):pass
                    break
                except (ConnectionError,FileNotFoundError):
                    if time.monotonic()>until or proc.poll()!=None:raise
                    time.sleep(.03)
            load(warm)
            cpu,_=metrics(proc.pid)
            result=load(seconds)
            end,rss=metrics(proc.pid)
            if proc.poll()!=None or end<=cpu: raise RuntimeError('invalid server CPU sample')
            return dict(mode=mode,**result,cpu_us=(end-cpu)*1e6/result['count'],rss_mib=rss)
        finally:
            try:
                os.killpg(proc.pid,signal.SIGTERM)
                proc.wait(timeout=3)
            except sp.TimeoutExpired:
                os.killpg(proc.pid,signal.SIGKILL)
                proc.wait()
            except ProcessLookupError:pass

def power():
    ac=Path('/sys/class/power_supply/ACAD/online')
    return not ac.exists() or ac.read_text().strip()=='1'

rng=random.Random(861)
cases=list(itertools.product(['fpm','rr'],answers,[1,4],[1,16,64]))
if short:
    cases=[(e,'feed',4,16) for e in ['fpm','rr']]
done=set()
if not smoke and output.exists():
    done={json.loads(line)['id'] for line in output.read_text().splitlines()}
with output.open('w' if smoke else 'a') as out:
    for pair in range(1,2 if smoke else 11 if short else 16):
        order=cases.copy()
        rng.shuffle(order)
        for case in order:
            engine,route,workers,clients=case
            key=f'{engine}-{route}-{workers}-{clients}-{pair}'
            if key in done:continue
            modes=['nts','zts'][::(-1)**(pair+cases.index(case))]
            while True:
                if short and not power():sys.exit('Power disconnected')
                while not power():time.sleep(30)
                t=time.clock_gettime(time.CLOCK_BOOTTIME)
                rows=[measure(*case,mode) for mode in modes]
                if power() and time.clock_gettime(time.CLOCK_BOOTTIME)-t<2*(warm+seconds)+15:break
                print('Repeating interrupted pair',key,flush=True)
            entry=dict(id=key,pair=pair,engine=engine,route=route,workers=workers,clients=clients,rows=rows,utc=time.strftime('%FT%TZ',time.gmtime()))
            print(json.dumps(entry),file=out,flush=True)
            os.fsync(out.fileno())
            print(key,*(f"{r['mode']} {r['rps']:.1f}" for r in rows),flush=True)
