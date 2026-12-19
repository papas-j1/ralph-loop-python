"""Bounded progress journal. No execution, network, transcript or credentials."""
import argparse
import datetime
import json
import os
import re
import tempfile
from pathlib import Path

def token(s):
    if not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,62}',s) or re.fullmatch(r'con|prn|aux|nul|(?:com|lpt)[0-9]',s):
        raise argparse.ArgumentTypeError('use a short safe task or check ID')
    return s

def main():
    p=argparse.ArgumentParser()
    p.add_argument('task',type=token)
    actions=p.add_subparsers(dest='op',required=True)
    init=actions.add_parser('init')
    init.add_argument('--checks',type=token,nargs='+',required=True)
    init.add_argument('--limit',type=int,default=20)
    actions.add_parser('status')
    actions.add_parser('resume')
    actions.add_parser('record').add_argument('--passed',type=token,nargs='*',required=True)
    actions.add_parser('block').add_argument('--reason',required=True,type=token)
    a=p.parse_args()
    folder=Path.cwd()/'.ralph-loop'
    path=folder/(a.task+'.json')
    if path.resolve()!=path or path.is_symlink():
        p.error('linked state path')
    if a.op=='init':
        if not 1<=a.limit<=50 or len(a.checks)!=len(set(a.checks)):
            p.error('limit 1..50 and unique checks required')
        if path.exists():p.error('state exists, use status')
        folder.mkdir(exist_ok=True)
        data=dict(task=a.task,checks=a.checks,limit=a.limit,state='ready',rounds=[])
    else:
        if not path.is_file():p.error('initialize the task first')
        data=json.loads(path.read_text(encoding='utf8'))
        if data['task']!=a.task:p.error('task mismatch')
    runs=data['rounds']
    if a.op=='resume':
        if data['state']!='blocked':p.error('only blocked tasks resume')
        data.pop('reason')
        data['state']='retry'
    if a.op in ('record','block'):
        if data['state'] not in ('ready','retry') or len(runs)>=data['limit']:
            p.error('task stopped')
        if a.op=='block':
            data.update(state='blocked',reason=a.reason)
        else:
            if not set(a.passed)<=set(data['checks']):p.error('unknown check')
            missing=sorted(set(data['checks'])-set(a.passed))
            runs.append(dict(at=datetime.datetime.now(datetime.timezone.utc).isoformat(),passed=sorted(set(a.passed)),missing=missing))
            same=len(runs)>=3 and all(r['missing']==missing for r in runs[-3:])
            data['state']=('verified' if not missing else 'exhausted' if len(runs)>=data['limit'] else 'stalled' if same else 'retry')
    if a.op!='status':
        with tempfile.NamedTemporaryFile(dir=folder,mode='w',encoding='utf8',delete=False) as f:
            json.dump(data,f,indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(f.name,path)
    print(json.dumps(data))
if __name__=='__main__':main()
