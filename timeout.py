import subprocess, time, json, pathlib, sys
root=pathlib.Path(__file__).resolve().parent
code='set_time_limit(1); sleep(2); echo "done\\n";'
for name in sys.argv[1:] or ['nts','zts','control']:
    cmd=[str(root/'build'/name/'sapi/cli/php')] if ':' not in name else ['docker','run','--rm','--network','none',name,'php']
    info=subprocess.check_output(cmd+['-n','-v'],text=True).splitlines()[0]
    for i in range(3):
        start=time.monotonic()
        p=subprocess.run(cmd+['-n','-r',code],capture_output=True,text=True,timeout=15)
        print(json.dumps(dict(build=name,version=info,attempt=i+1,elapsed=time.monotonic()-start,exit=p.returncode,output=(p.stdout+p.stderr).strip())),flush=True)
