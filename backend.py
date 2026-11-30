import re, subprocess, shlex
from pathlib import PurePosixPath

def ssh_args(s):
    return ['ssh','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=8','-p',str(s['port']),'-l',s['user'],'--',s['host']]

def quote_sftp(path):
    if any(c in path for c in '\n\r\x00'): raise ValueError('Nepodporovaný znak v cestě')
    return '"'+path.replace('\\','\\\\').replace('"','\\"')+'"'

def transfer(s,verb,remote,local):
    if verb not in ('get','put'): raise ValueError('Neplatný přenos')
    # OpenSSH batch mode aborts on failed transfers; no local shell involved.
    host=s['host']; dest=s['user']+'@'+('['+host+']' if ':' in host else host)
    args=['sftp','-b','-','-P',str(s['port']),'-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=8','--',dest]
    paths=(remote,local) if verb=='get' else (local,remote)
    return subprocess.run(args,input=verb+' '+ ' '.join(map(quote_sftp,paths))+'\n',capture_output=True,text=True,errors='replace',timeout=300)

def action(kind,verb,target):
    if kind=='docker' and verb in ('start','stop','restart','logs','inspect'):
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*',target): raise ValueError('Neplatný kontejner')
        return 'docker '+verb+(' --tail 200' if verb=='logs' else '')+' -- '+shlex.quote(target)
    if kind=='services' and verb in ('start','stop','restart','status'):
        if not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.@:-]*\.service',target): raise ValueError('Zadej úplný název .service')
        return 'systemctl '+verb+' --no-pager -- '+shlex.quote(target)
    raise ValueError('Nepodporovaná akce')

def remote_path(base,name):
    if not name or name in ('.','..') or '/' in name or any(c in name for c in '\r\n\x00'): raise ValueError('Neplatný název souboru')
    return str(PurePosixPath(base)/name)
