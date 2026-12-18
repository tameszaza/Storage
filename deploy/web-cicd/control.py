"""Local socket exposes only a fixed website recheck operation."""
import json
import os
from pathlib import Path
import socketserver
import subprocess
import threading
SOCKET = Path('/srv/tamestorage/.tamestorage_state/web-deploy/control.sock')
class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        self.request.settimeout(3)
        try:
            data=json.loads(self.rfile.readline(1025))
            if data != {'action':'recheck'}:
                self.wfile.write(b'{"ok":false,"error":"Invalid operation."}\n');return
            subprocess.run(['systemctl','--user','start','--no-block','tamestorage-web-deploy.service'],check=True,timeout=5)
            self.wfile.write(b'{"ok":true}\n')
        except (OSError,ValueError,subprocess.SubprocessError):
            self.wfile.write(b'{"ok":false,"error":"Recheck unavailable."}\n')
def start():
    SOCKET.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    if SOCKET.exists():
        if not SOCKET.is_socket():raise RuntimeError('Control path is not a socket')
        SOCKET.unlink()
    server=socketserver.UnixStreamServer(str(SOCKET),Handler)
    os.chmod(SOCKET,0o600)
    threading.Thread(target=lambda:server.serve_forever(poll_interval=60),daemon=True).start()
    return server
