"""Linux. Compare within each server only. Single outstanding request."""
import http.client, socket, struct, os, signal, json, time, statistics, subprocess, sys
from pathlib import Path
root = Path(__file__).resolve().parent
os.chdir(root)
client, server = map(int, os.getenv('CPUS','2,6').split(','))
os.sched_setaffinity(0,{client})
expected = json.dumps([dict(id=i,title=f'Post {i}',author=dict(id=i%10,name=f'User {i%10}')) for i in range(1,51)],separators=(',',':')).encode()
class FCGI:
    def __init__(self, sock, route='/feed'):
        self.sock=sock
        def record(k,b=b''):
            return struct.pack('!BBHHBB',1,k,1,len(b),0,0)+b
        env={'SCRIPT_FILENAME':str(root/'app.php'),'SCRIPT_NAME':'/app.php','REQUEST_METHOD':'GET','REQUEST_URI':'/feed','SERVER_PROTOCOL':'HTTP/1.1','SERVER_NAME':'localhost','SERVER_PORT':'80'}
        env['REQUEST_URI']=route
        assert max(map(len,env.values()))<128
        params=b''.join(bytes([len(k),len(v)])+(k+v).encode() for k,v in env.items())
        self.msg=record(1,struct.pack('!HB5x',1,0))+record(4,params)+record(4)+record(5)
    def __call__(self):
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(3)
            s.connect(self.sock)
            s.sendall(self.msg)
            chunks=[]
            while True:
                buf=s.recv(8192)
                if not buf:break
                chunks.append(buf)
        data=b''.join(chunks)
        if not data: raise ConnectionError
        off=0
        body=b''
        while off<len(data):
            _,kind,_,n,pad,_=struct.unpack_from('!BBHHBB',data,off)
            if kind==6: body+=data[off+8:off+8+n]
            if kind==7: raise RuntimeError(data[:600])
            off+=8+n+pad
        return body.partition(b'\r\n\r\n')[2]

def metrics(group):
    ticks=rss=0
    for p in Path('/proc').glob('[0-9]*/stat'):
        try:
            fields=p.read_text().rsplit(')',1)[1].split()
            if int(fields[2])==group:
                ticks+=int(fields[11])+int(fields[12])
                rss+=int(fields[21])
        except (ProcessLookupError,FileNotFoundError,PermissionError): pass
    return ticks/os.sysconf('SC_CLK_TCK'),rss*os.sysconf('SC_PAGE_SIZE')/1048576

def measure(engine,mode,seconds):
    d=root/'build'/mode
    php=d/'sapi/cli/php'
    opts=['-n','-d','opcache.enable=1','-d','opcache.enable_cli=1','-d','opcache.jit=disable','-d','opcache.validate_timestamps=0','-d','display_errors=stderr']
    with socket.socket() as tmp:
        tmp.bind(('127.0.0.1',0))
        port=tmp.getsockname()[1]
    conf=root/'build'/'runtime.conf'
    sock=str(root/'build/fpm.sock')
    if engine=='fpm':
        conf.write_text(f'[global]\nerror_log={root}/build/fpm.log\n[bench]\nlisten={sock}\npm=static\npm.max_children=1\n')
        cmd=[d/'sapi/fpm/php-fpm',*opts,'-F','-y',conf]
        call=FCGI(sock)
    else:
        if engine=='rr':
            conf=conf.with_suffix('.yaml')
            conf.write_text(f'''version: "3"
server:
  command: "{php} {' '.join(opts)} {root}/app.php rr"
  relay: pipes
http:
  address: 127.0.0.1:{port}
  pool:
    num_workers: 1
logs:
  level: error
''')
            cmd=['build/rr','serve','-c',conf]
        else:
            raise ValueError(engine)
        conn=http.client.HTTPConnection('127.0.0.1',port,timeout=3)
        def call():
            conn.request('GET','/feed')
            res=conn.getresponse()
            data=res.read()
            if res.status!=200:raise RuntimeError((res.status,data[:400]))
            return data
    with open('build/server.log','ab') as log:
        proc=subprocess.Popen(['taskset','-c',str(server),*cmd],start_new_session=True,stderr=log,stdout=log,env={**os.environ,'GOMAXPROCS':'1'})
        try:
            until=time.monotonic()+8
            while True:
                try:
                    data=call()
                    if data!=expected:raise RuntimeError((engine,mode,data[:400]))
                    break
                except (ConnectionError,FileNotFoundError):
                    if engine!='fpm':conn.close()
                    if proc.poll()!=None or time.monotonic()>until:raise
                    time.sleep(.04)
            def load(duration):
                samples=[]
                start=t=time.perf_counter()
                while t-start<duration:
                    if call()!=expected:raise RuntimeError('Body mismatch')
                    now=time.perf_counter()
                    samples.append((now-t)*1e6)
                    t=now
                return samples,t-start
            load(min(1,seconds))
            cpu,_=metrics(proc.pid)
            samples,elapsed=load(seconds)
            end,rss=metrics(proc.pid)
            return dict(engine=engine,mode=mode,count=len(samples),seconds=elapsed,rps=len(samples)/elapsed,p95_us=statistics.quantiles(samples,n=100)[94],cpu_us=(end-cpu)*1e6/len(samples),rss_mib=rss)
        finally:
            if engine!='fpm':conn.close()
            try:
                os.killpg(proc.pid,signal.SIGTERM)
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid,signal.SIGKILL)
                proc.wait()
            except ProcessLookupError:pass

if __name__=='__main__':
    engines=sys.argv[1:] or ['fpm','rr']
    pairs=int(os.getenv('PAIRS',6))
    seconds=float(os.getenv('SECONDS_PER_RUN',3))
    with open(os.getenv('RESULT','results.jsonl'),'x') as out:
        for i in range(pairs):
            for engine in engines[i%len(engines):]+engines[:i%len(engines)]:
                for mode in ['nts','zts'][::(-1)**i]:
                    result=measure(engine,mode,seconds)
                    print(json.dumps(dict(pair=i+1,**result)),file=out,flush=True)
                    print(i+1,engine,mode,round(result['rps']),flush=True)
