import csv, json, sys
from collections import defaultdict
from statistics import median
from pathlib import Path

def report(path):
    groups=defaultdict(dict)
    keys=['engine','route','workers','clients']
    for line in path.read_text().splitlines():
        item=json.loads(line)
        case=tuple(item[k] for k in keys)
        pair=item['pair']
        assert pair not in groups[case]
        rows={r['mode']:r for r in item['rows']}
        assert set(rows)=={'nts','zts'}
        groups[case][pair]=rows
    metrics=['rps','p95_us','p99_us','cpu_us','rss_mib']
    records=[]
    for case,pairs in sorted(groups.items()):
        n=len(pairs)
        result=dict(zip(keys,case),pairs=n)
        result['client_peak_cores']=max(r['client_cores'] for p in pairs.values() for r in p.values())
        result['requests']=sum(r['count'] for p in pairs.values() for r in p.values())
        for k in metrics:
            for mode in ['nts','zts']:
                result[k+'_'+mode]=median(p[mode][k] for p in pairs.values())
            changes=sorted(100*(p['zts'][k]/p['nts'][k]-1) for p in pairs.values())
            result[k+'_pct']=median(changes)
            for col in ['lo','hi']:result[k+'_'+col]=''
            if n==15:
                assert set(pairs)==set(range(1,16))
                # P(4 <= Binomial(15, 0.5) <= 11) = 96.484375%.
                result[k+'_lo'],result[k+'_hi']=changes[3],changes[-4]
            elif n==10:
                assert set(pairs)==set(range(1,11))
                # Two-sided sign interval, 1 - 2*(1+10)/1024 = 97.85%.
                result[k+'_lo'],result[k+'_hi']=changes[1],changes[-2]
        records.append(result)
    with path.with_suffix('.csv').open('w') as out:
        writer=csv.DictWriter(out,fieldnames=records[0].keys())
        writer.writeheader()
        writer.writerows(records)
    print('Cases:',len(groups),'pairs:',sum(map(len,groups.values())),'requests:',sum(r['requests'] for r in records))
    print('Peak client CPU (of 2):',max(r['client_peak_cores'] for r in records))
    return records

if __name__=='__main__':
    report(Path(sys.argv[1] if len(sys.argv)>1 else 'matrix.jsonl'))
