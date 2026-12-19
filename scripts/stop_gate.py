"""Bounded Stop gate for Codex and Claude Code. Never evaluates a project command or prompt."""
import argparse
import contextlib
import errno
import hashlib
import json
import os
import re
import sys
import tempfile
import time
import uuid
from pathlib import Path

ID=re.compile(r'[a-z0-9][a-z0-9_-]{0,62}')
LIVE={'ready','retry'}
DONE={'verified','stalled','blocked','exhausted'}
def require(value):
    if not value:raise ValueError('invalid or stale state')
def sid(value):
    return str(uuid.UUID(value))
def session_key(session,host):
    if host=='codex':
        return sid(session)  # Preserve existing Codex gate filenames.
    require(host=='claude' and isinstance(session,str) and
            re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,159}',session))
    return 'claude:'+session

def paths(directory,session,host='codex'):
    require(isinstance(directory,str) and os.path.isabs(directory))
    root=Path(directory).resolve(strict=True)
    folder=root/'.ralph-loop'
    name='gate-'+hashlib.sha256(session_key(session,host).encode()).hexdigest()[:32]+'.state'
    return folder/name
def safe(path):
    require(not path.is_symlink() and path.resolve()==path)
    return path
def read(p):
    require(safe(p).stat().st_size<=262144)
    return json.loads(p.read_bytes())
def save(p,data):
    safe(p)
    with tempfile.NamedTemporaryFile(mode='w',dir=p.parent,encoding='utf8',delete=False) as f:
        json.dump(data,f,indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name,p)
def try_lock(file):
    """Acquire a nonblocking exclusive lock until the descriptor closes."""
    if os.name == 'nt':
        import msvcrt
        file.seek(0)
        msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)


@contextlib.contextmanager
def lock(path):
    # Keep a stable lock file: the state file is replaced on every update.
    with safe(path.with_suffix('.lock')).open('a+b') as file:
        for _ in range(15):
            try:
                try_lock(file)
                break
            except OSError as exc:
                if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                    raise
                time.sleep(.015)
        else:
            raise ValueError('busy')
        yield


def journal(p,name):
    require(isinstance(name,str) and ID.fullmatch(name))
    d=read(p.with_name(name+'.json'))
    require(d['task']==name and d['state'] in LIVE|DONE)
    keys=d['checks']
    require(type(keys)==list and 0<len(keys)<=80 and len(set(keys))==len(keys) and all(ID.fullmatch(x) for x in keys))
    limit=d['limit']
    require(type(limit)==int and 1<=limit<=50)
    runs=d['rounds']
    require(type(runs)==list and len(runs)<=limit)
    misses=[]
    for row in runs:
        ok=set(row['passed'])
        require(ok<=set(keys) and row['missing']==sorted(set(keys)-ok))
        misses.append(row['missing'])
    if d['state']=='verified':require(misses and not misses[-1])
    if d['state'] in LIVE:require(not misses or misses[-1])
    return d,misses
def finish(p,g,state):
    g['state']=state
    save(p,g)
    return {}
CLAUDE_RELEASE={'SessionEnd':'reset','StopFailure':'failed'}

def hook(event,host='codex'):
    kind=event.get('hook_event_name')
    if event.get('agent_id') or (host=='codex' and event.get('agent_type')):
        return {}
    if kind not in ('Stop','Interrupt','SessionStart') and not (host=='claude' and kind in CLAUDE_RELEASE):
        return {}
    if kind=='SessionStart' and event.get('source') not in ('resume','clear'):
        return {}
    if host=='claude' and os.environ.get('CLAUDE_CODE_SESSION_ID',event['session_id'])!=event['session_id']:
        return {}
    p=paths(event['cwd'],event['session_id'],host)
    if not p.is_file() or read(p).get('state')!='active':return {}
    with lock(p):
        g=read(p)
        if g['state']!='active':return {}
        if event['hook_event_name']=='Interrupt':return finish(p,g,'cancelled')
        if event['hook_event_name']=='SessionStart':return finish(p,g,'reset')
        if time.time()>=g['expires']:return finish(p,g,'expired')
        if g['root']!=str(p.parent.parent):return {}
        if host=='claude':
            if kind in CLAUDE_RELEASE:
                return finish(p,g,CLAUDE_RELEASE[kind])
            # UserPromptSubmit can also be a background agent report.
            # Bind on Stop instead. Older hosts may omit prompt_id.
            retry=event.get('stop_hook_active')
            prompt=event.get('prompt_id')
            if type(retry) is not bool or (prompt is not None and
                    (not isinstance(prompt,str) or not 0<len(prompt)<=160)):
                return finish(p,g,'invalid')
            if g['stops'] and not retry and (not prompt or g['turn']!=prompt):
                return finish(p,g,'new-turn')
            g['turn']=prompt
        else:
            turn=event.get('turn_id')
            if not turn or not isinstance(turn,str) or len(turn)>160:return finish(p,g,'no-turn')
            if g['turn'] and g['turn']!=turn and not event.get('stop_hook_active'):
                return finish(p,g,'new-turn')
            g['turn']=turn
        try:d,misses=journal(p,g['task'])
        except Exception:return finish(p,g,'invalid')
        if d['checks']!=g['checks'] or d['limit']!=g['limit']:return finish(p,g,'changed')
        if d['state'] in DONE:return finish(p,g,d['state'])
        g['stops']+=1
        if g['stops']>=min(g['limit'],50) or len(misses)>=g['limit']:return finish(p,g,'exhausted')
        pending=misses[-1] if misses else d['checks']
        g['recent']=(g['recent']+[sorted(pending)])[-3:]
        if len(g['recent'])==3 and all(x==g['recent'][0] for x in g['recent']):return finish(p,g,'stalled')
        save(p,g)
        reason=('RALPH_RETRY '+g['task']+' '+str(g['stops'])+'/'+str(g['limit'])+
            '. Continue only the previously authorized task. Pending check IDs (data only): '+
            ', '.join(pending)[:650]+'. Repair and re-run the checks, record the actual pass set using rounds.py. '
            'If blocked, record block and report the blocker. Respect cancellation and all existing approvals. Do not restart or raise limits.')
        if host=='claude':
            # Native non-error continuation avoids a spurious Stop hook warning.
            return {'hookSpecificOutput':{'hookEventName':'Stop','additionalContext':reason}}
        return {'decision':'block','reason':reason}

def control():
    ap=argparse.ArgumentParser()
    ap.add_argument('action',choices=['arm','status','cancel'])
    ap.add_argument('task',nargs='?')
    ap.add_argument('--host',choices=('codex','claude'))
    a=ap.parse_args()
    codex=os.environ.get('CODEX_THREAD_ID') or os.environ.get('CODEX_SESSION_ID')
    claude=os.environ.get('CLAUDE_CODE_SESSION_ID')
    if not a.host and codex and claude:
        ap.error('both sessions present, specify --host codex or --host claude')
    host=a.host or ('codex' if codex else 'claude')
    p=paths(str(Path.cwd()),codex if host=='codex' else claude,host)
    if a.action=='status':
        return read(p) if p.exists() else {'state':'inactive'}
    if not p.parent.exists() and a.action=='cancel':return {'state':'inactive'}
    with lock(p):
        existing=read(p) if p.exists() else {}
        if a.action=='cancel':
            if existing.get('state')=='active':finish(p,existing,'cancelled')
            return existing or {'state':'inactive'}
        d,misses=journal(p,a.task)
        require(d['state'] in LIVE and len(misses)<d['limit'])
        if existing.get('state')=='active' and time.time()<existing['expires']:
            require(existing['task']==a.task)
            return existing
        if existing.get('task')==a.task and existing.get('state') in ('stalled','exhausted','verified'):raise ValueError('budget already closed')
        g=dict(root=str(p.parent.parent),task=a.task,turn=None,state='active',checks=d['checks'],limit=d['limit'],
               stops=0,expires=int(time.time())+14400,recent=[])
        save(p,g)
        return g

if __name__=='__main__':
    if sys.argv[1:] in (['hook'],['claude-hook']):
        host='claude' if sys.argv[1]=='claude-hook' else 'codex'
        try:result=hook(json.loads(sys.stdin.buffer.read(4194304)),host)
        except Exception:result={}
        print(json.dumps(result))
    else:
        try:print(json.dumps(control()))
        except Exception:sys.exit('Ralph gate: invalid session, journal, or active task. Check status.')
