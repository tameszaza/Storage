"""Installed locally. Poll trusted successful main-branch CI, deploy website only."""
import fcntl
import hashlib
import io
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import urllib.request
from check import allowed, validate
ROOT = Path('/srv/docker/tamestorage')
STATE = Path.home()/'.local/state/tamestorage-web-deploy'
API = 'https://api.github.com/repos/tameszaza/Storage'
def fetch(url):
    req=urllib.request.Request(url,headers={'User-Agent':'Tamestorage-web-deploy','Accept':'application/vnd.github+json'})
    with urllib.request.urlopen(req,timeout=45) as r:
        return r.read()
def digest(b):
    return hashlib.sha256(b).hexdigest()
def up():
    subprocess.run(['docker','compose','up','-d','--no-deps','--no-build','--force-recreate','--wait','--wait-timeout','120','web'],cwd=ROOT,check=True,timeout=180)
    for _ in range(10):
        try:
            with urllib.request.urlopen('http://127.0.0.1:5000/',timeout=5) as r:
                if r.status == 200: return
        except Exception: time.sleep(2)
    raise RuntimeError('Website health check failed')
def main():
    STATE.mkdir(parents=True,exist_ok=True)
    with open(STATE/'lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        runs=json.loads(fetch(API+'/actions/workflows/web.yml/runs?branch=main&event=push&per_page=10&_fresh='+str(int(time.time()))))['workflow_runs']
        if not runs or runs[0]['status'] != 'completed' or runs[0]['conclusion'] != 'success':
            logging.info('Waiting for latest main push to pass CI');return
        run=runs[0]
        if run['head_repository']['full_name'] != 'tameszaza/Storage': raise RuntimeError('Unexpected repository')
        sha=run['head_sha']
        old=json.loads((STATE/'current.json').read_text())
        if old.get('commit')==sha:
            logging.info('Website up to date '+sha);return
        for name,h in old['files'].items():
            p=ROOT/name
            if not p.is_file() or digest(p.read_bytes())!=h:
                raise RuntimeError('Local website edits need publishing before deploy: '+name)
        tree=json.loads(fetch(API+'/git/trees/'+sha+'?recursive=1'))
        if tree.get('truncated'): raise RuntimeError('Repository tree incomplete')
        manifest=json.loads(fetch('https://raw.githubusercontent.com/tameszaza/Storage/'+sha+'/deploy/web-cicd/files.json'))
        if not isinstance(manifest,list) or not all(isinstance(n,str) and allowed(n) for n in manifest):
            raise RuntimeError('Invalid website file manifest')
        files={}
        for entry in tree['tree']:
            name=entry['path']
            if name not in manifest: continue
            if entry['type']!='blob' or entry['mode'] not in ('100644','100755'):
                raise RuntimeError('Unsupported website entry '+name)
            if '..' in Path(name).parts: raise RuntimeError('Invalid path')
            p=ROOT/name
            data=p.read_bytes() if p.is_file() else b''
            blob=hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()
            if blob!=entry['sha']:
                data=fetch('https://raw.githubusercontent.com/tameszaza/Storage/'+sha+'/'+name)
                if hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()!=entry['sha']:
                    raise RuntimeError('Source checksum mismatch '+name)
            files[name]=data
        if set(files)!=set(manifest): raise RuntimeError('Missing manifest files')
        if not files or 'app.py' not in files: raise RuntimeError('Incomplete website source')
        validate(files)
        for name in files.keys()-old['files'].keys():
            if (ROOT/name).exists(): raise RuntimeError('Unmanaged existing file: '+name)
        # Rollback bytes stay in memory and are released after a healthy deployment.
        previous={name:(ROOT/name).read_bytes() for name in old['files']}
        updates={n:b for n,b in files.items() if previous.get(n)!=b}
        removals=previous.keys()-files.keys()
        changed=bool(updates or removals)
        for name in updates.keys()|removals:
            p=ROOT/name
            if p.exists() and not os.access(p,os.W_OK):
                raise RuntimeError('Changed source is not writable: '+name)
        try:
            if changed:
                for name,data in updates.items():
                    p=ROOT/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data)
                for name in removals: (ROOT/name).unlink()
                up()
            new={'commit':sha,'run':run['html_url'],'files':{n:digest(b) for n,b in files.items()}}
            tmp=STATE/'current.tmp'
            tmp.write_text(json.dumps(new,sort_keys=True));os.replace(tmp,STATE/'current.json')
            logging.info('Deployed '+sha+(' (source already matched)' if not changed else ''))
        except BaseException:
            if changed:
                for name in updates.keys()-previous.keys(): (ROOT/name).unlink(missing_ok=True)
                for name in (updates.keys() & previous.keys()) | removals: (ROOT/name).write_bytes(previous[name])
                up()
            raise
if __name__=='__main__':
    STATE.mkdir(parents=True,exist_ok=True)
    logging.basicConfig(level=logging.INFO,format='%(asctime)s %(levelname)s %(message)s',handlers=[RotatingFileHandler(STATE/'deploy.log',maxBytes=131072,backupCount=1),logging.StreamHandler()])
    try:
        main()
    except Exception:
        logging.exception('Website deployment failed; check current release')
        sys.exit(1)
