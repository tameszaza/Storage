"""Current Excalidraw SVGs on the existing NAS; no model, worker or local copies."""
import fcntl,hashlib,json,os,re,tempfile,unicodedata
from contextlib import contextmanager
from pathlib import Path
from flask import abort,jsonify,request,send_file,Response

HASH=re.compile(r'^[a-f0-9]{64}$')
PENDING=b'<svg xmlns="http://www.w3.org/2000/svg" width="600" height="90"><text x="20" y="48" fill="#888" font-family="sans-serif">Preview pending</text></svg>'

def drawing_id(path):
    if not isinstance(path,str) or len(path)>4096 or '\\' in path or not path.endswith('.md') or any(not x or x in {'.','..'} or x.startswith('.') for x in path.split('/')) or any(ord(x)<32 for x in path):raise ValueError('Invalid drawing path')
    return hashlib.sha256(unicodedata.normalize('NFC',path).encode()).hexdigest()

def atomic(path,body):
    fd,temporary=tempfile.mkstemp(prefix='.preview-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as stream:stream.write(body);stream.flush();os.fsync(stream.fileno())
        os.replace(temporary,path)
    finally:
        if os.path.exists(temporary):os.unlink(temporary)

def register(app,images):
    @contextmanager
    def lock(root,exclusive=False):
        with (root/'.lock').open('a+b') as stream:
            fcntl.flock(stream,fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)
            try:yield
            finally:fcntl.flock(stream,fcntl.LOCK_UN)
    def directory(create=False):
        if not images.ROOT.is_dir():abort(503)
        root=images.KEY.parent/'obsidian-drawing-previews'
        if root.is_symlink():abort(503)
        if create:root.mkdir(exist_ok=True,mode=0o700)
        return root
    def auth():
        import hmac
        try:
            key=images.KEY.read_text().strip();valid=bool(key) and hmac.compare_digest(request.headers.get('Authorization','').removeprefix('Bearer '),key)
        except OSError:abort(503)
        if not valid:abort(401)
    def write():
        auth()
        if request.content_length is None or not 0<request.content_length<=images.LIMIT:abort(413)
        data=request.get_json(silent=True)
        if not isinstance(data,dict):abort(400)
        try:identity=drawing_id(data.get('path'))
        except ValueError:abort(400)
        root=directory(True);target=root/(identity+'.svg');metadata=root/(identity+'.json')
        if target.is_symlink() or metadata.is_symlink():abort(503)
        if request.method=='DELETE':
            with lock(root,True):target.unlink(missing_ok=True);metadata.unlink(missing_ok=True)
            return jsonify(deleted=True)
        source=data.get('sourceHash');svg=data.get('svg')
        if not isinstance(source,str) or not HASH.fullmatch(source) or not isinstance(svg,str):abort(400)
        body=svg.encode()
        if len(body)>images.LIMIT or not re.match(rb'\s*(?:<\?xml[^>]*>\s*)?<svg(?:\s|>)',body) or re.search(rb'<!\s*(?:DOCTYPE|ENTITY)',body,re.I):abort(415)
        digest=hashlib.sha256(body).hexdigest()
        with lock(root,True):
            atomic(target,body)
            atomic(metadata,json.dumps({'path':data['path'],'sourceHash':source,'sha256':digest},ensure_ascii=False).encode())
        response=jsonify(url=images.BASE+'drawings/'+identity+'.svg',sourceHash=source,sha256=digest,bytes=len(body));response.headers['Cache-Control']='no-store';return response
    def read(identity):
        if not HASH.fullmatch(identity):abort(404)
        root=directory();target=root/(identity+'.svg');metadata=root/(identity+'.json')
        handle=None;saved={};exists=False
        if root.is_dir():
            with lock(root):
                try:
                    if target.is_symlink() or metadata.is_symlink():abort(404)
                    saved=json.loads(metadata.read_text());exists=target.is_file() and isinstance(saved,dict) and bool(HASH.fullmatch(str(saved.get('sourceHash',''))))
                    if exists and (not request.args.get('source') or request.args['source']==saved['sourceHash']):handle=target.open('rb')
                except (OSError,ValueError):exists=False;saved={}
        if request.method=='HEAD' and not exists:abort(404)
        if handle:
            response=send_file(handle,mimetype='image/svg+xml',conditional=True,etag=saved.get('sha256'),last_modified=os.fstat(handle.fileno()).st_mtime)
            response.content_length=os.fstat(handle.fileno()).st_size;response.call_on_close(handle.close)
        else:response=Response(PENDING,mimetype='image/svg+xml')
        response.headers['Cache-Control']='private, no-store, max-age=0'
        response.headers['X-Content-Type-Options']='nosniff'
        response.headers['Content-Security-Policy']="default-src 'none'; img-src data: https:; style-src 'unsafe-inline'; font-src data:; sandbox"
        if exists:response.headers['X-Obsidian-Source-SHA256']=saved['sourceHash']
        return response
    app.add_url_rule('/obsidian-images/drawing-preview','obsidian_drawing_write',write,methods=['POST','DELETE'])
    app.add_url_rule('/obsidian-images/drawings/<identity>.svg','obsidian_drawing_read',read,methods=['GET'])
