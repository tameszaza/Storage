"""Notification is an untrusted wake-up hint. pull.py verifies GitHub independently."""
import collections
import json
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import re
import subprocess
import time
import urllib.request
URL = 'https://ntfy.sh/tamestorage-web-ci-837347887-wake/json?since=latest'
STATE = Path.home()/'.local/state/tamestorage-web-deploy'
class Wake:
    def __init__(self):
        self.starts=collections.deque()
        self.seen=collections.deque(maxlen=100)
        self.pending=False
    def event(self, data, now):
        if data.get('event')=='message' and re.fullmatch(r'web:[0-9]{1,20}',data.get('message','')):
            key=data['message']
            if key not in self.seen:
                self.seen.append(key)
                self.pending=True
        while self.starts and now-self.starts[0]>=300:self.starts.popleft()
        if self.pending and len(self.starts)<3:
            self.pending=False
            self.starts.append(now)
            return True
        return False
def main():
    from control import start
    control_server=start()
    wake=Wake()
    while True:
        try:
            req=urllib.request.Request(URL,headers={'User-Agent':'Tamestorage-deploy-wake'})
            with urllib.request.urlopen(req,timeout=65) as stream:
                logging.info('Notification stream connected')
                while True:
                    line=stream.readline(16385)
                    if not line:break
                    if len(line)>16384:raise ValueError('Oversized notification')
                    try:data=json.loads(line)
                    except (ValueError,UnicodeError):continue
                    if not isinstance(data,dict):continue
                    if wake.event(data,time.monotonic()):
                        logging.info('Wake received; verifying GitHub CI')
                        result=subprocess.run(['systemctl','--user','start','tamestorage-web-deploy.service'],timeout=610)
                        logging.info('Deployment service finished with status %s',result.returncode)
        except Exception as e:
            logging.warning('Notification connection interrupted (%s); retrying',type(e).__name__)
        time.sleep(10)
if __name__=='__main__':
    STATE.mkdir(parents=True,exist_ok=True)
    logging.basicConfig(level=logging.INFO,format='%(asctime)s %(levelname)s %(message)s',handlers=[RotatingFileHandler(STATE/'notify.log',maxBytes=131072,backupCount=1)])
    main()
