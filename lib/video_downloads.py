"""Persistent queue for direct, public HTTPS video downloads."""
import http.client
import ipaddress
import json
import os
from pathlib import Path
import shutil
import socket
import sqlite3
import ssl
import subprocess
import time
import re
import unicodedata
from urllib.parse import urlsplit, urljoin, parse_qs
import uuid

ROOT = Path(os.environ.get('UPLOAD_FOLDER', '/srv/tamestorage/uploads')) / 'Admin' / 'Movies'
DB = Path(os.environ.get('USER_DATA_FILE', '/srv/tamestorage/.tamestorage_state/users.json')).parent / 'video_downloads.sqlite'
LIMIT = 100 * 1024**3
RESERVE = 2 * 1024**3

def connection():
    db = sqlite3.connect(DB, timeout=15)
    db.row_factory = sqlite3.Row
    db.execute('CREATE TABLE IF NOT EXISTS downloads (id TEXT PRIMARY KEY, title TEXT, url TEXT, status TEXT, received INTEGER DEFAULT 0, total INTEGER DEFAULT 0, filename TEXT DEFAULT "", message TEXT DEFAULT "", created REAL, folder_name TEXT DEFAULT "")')
    columns = {row[1] for row in db.execute('PRAGMA table_info(downloads)')}
    if 'folder_name' not in columns:
        db.execute('ALTER TABLE downloads ADD COLUMN folder_name TEXT DEFAULT ""')
    return db

def _clean_name(value, fallback='Video'):
    value = unicodedata.normalize('NFKC', str(value or ''))
    value = re.sub(r'[\\/:*?"<>|\x00-\x1f]', '-', value)
    value = re.sub(r'\s+', ' ', value).strip(' .')
    value = value[:90].rstrip(' .')
    return value or fallback

def _hdwatch_details(url):
    parts = [p for p in urlsplit(str(url or '')).path.split('/') if p]
    if len(parts) < 3 or parts[0].lower() != 'series':
        return None
    slug = re.sub(r'-\d+$', '', parts[1])
    if not slug:
        return None
    series = _clean_name(slug.replace('-', ' ').title())
    episode = _clean_name(parts[2], 'Episode')
    return series, episode

def media_labels(row):
    """Return readable NAS folder and filename stem for a queued item."""
    details = _hdwatch_details(row.get('url'))
    if details:
        series, episode = details
        match = re.fullmatch(r'(\d+)[-x](\d+)', episode, re.I)
        stem = f'S{int(match.group(1)):02d}E{int(match.group(2)):02d} - {episode}' if match else episode
        return series, _clean_name(stem)
    title = _clean_name(row.get('title'), 'Video')
    return title, title

def _assigned_folder_names(db):
    return {str(r[0]) for r in db.execute("SELECT folder_name FROM downloads WHERE folder_name != ''")}

def _ensure_folder_name(db, row, used=None):
    current = str(row.get('folder_name') or '').strip()
    if current:
        return current
    base, _ = media_labels(row)
    # Episodes from the same HDWatch series intentionally share one folder.
    details = _hdwatch_details(row.get('url'))
    used = used if used is not None else _assigned_folder_names(db)
    candidate = base
    if not details:
        number = 2
        while candidate in used:
            candidate = f'{base} ({number})'
            number += 1
    db.execute('UPDATE downloads SET folder_name=? WHERE id=?', (candidate, row['id']))
    row['folder_name'] = candidate
    used.add(candidate)
    return candidate

def items():
    with connection() as db:
        rows = [dict(r) for r in db.execute('SELECT * FROM downloads ORDER BY created DESC')]
        used = _assigned_folder_names(db)
        for row in rows:
            _ensure_folder_name(db, row, used)
        return rows

def update(key, **fields):
    with connection() as db:
        db.execute('UPDATE downloads SET ' + ','.join(k+'=?' for k in fields) + ' WHERE id=?', [*fields.values(), key])

def folder(key, row=None):
    if str(uuid.UUID(key)) != key:
        raise ValueError('Invalid download')
    if row is None:
        with connection() as db:
            found = db.execute('SELECT * FROM downloads WHERE id=?', (key,)).fetchone()
            row = dict(found) if found else None
    if row:
        name = row.get('folder_name') or media_labels(row)[0]
        path = ROOT / _clean_name(name)
        legacy = ROOT / key
        if legacy.exists() and not path.exists():
            path = legacy
    else:
        path = ROOT / key
    if ROOT.is_symlink() or path.is_symlink() or ROOT.parent.is_symlink():
        raise ValueError('The Movies folder cannot be a symbolic link')
    return path

def validate_url(url):
    u = urlsplit(url)
    if u.scheme != 'https' or not u.hostname or u.username or u.password or u.port not in (None, 443):
        raise ValueError('Use a public HTTPS link to a video file.')
    return u

def youtube_url(url):
    """Select one public video and discard playlist, tracking and redirect parameters."""
    parts = validate_url(url)
    host = parts.hostname.lower().rstrip('.')
    path = parts.path.rstrip('/')
    if host == 'youtu.be':
        video_id = path[1:]
    elif host in {'youtube.com', 'www.youtube.com', 'm.youtube.com', 'music.youtube.com',
                  'www.youtube-nocookie.com', 'youtube-nocookie.com'}:
        if path == '/watch':
            ids = parse_qs(parts.query, keep_blank_values=True).get('v', [])
            video_id = ids[0] if len(ids) == 1 else ''
        else:
            match = re.fullmatch(r'/(?:shorts|embed|live)/([A-Za-z0-9_-]{11})', path)
            video_id = match[1] if match else ''
    else:
        return None
    if parts.port not in (None, 443) or not re.fullmatch(r'[A-Za-z0-9_-]{11}', video_id):
        raise ValueError('Paste a single YouTube video or Shorts link.')
    return 'https://www.youtube.com/watch?v=' + video_id


def wake_worker():
    # Called while holding the SQLite write lock. The worker reads after commit.
    DB.with_suffix('.wake').touch()


def enqueue(title, url):
    url = youtube_url(url) or url
    with connection() as db:
        db.execute('BEGIN IMMEDIATE')
        # A serial worker handles one item at a time; keep a larger persisted
        # queue so a requested series can continue unattended without opening
        # concurrent browser sessions or downloads.
        if db.execute("SELECT count(*) FROM downloads WHERE status IN ('queued','downloading')").fetchone()[0] >= 250:
            raise ValueError('The queue is full. Wait for downloads to finish.')
        key = str(uuid.uuid4())
        row = {'id': key, 'title': title, 'url': url, 'folder_name': ''}
        used = _assigned_folder_names(db)
        folder_name = _ensure_folder_name(db, row, used)
        db.execute('INSERT INTO downloads (id,title,url,status,created,folder_name) VALUES (?,?,?,?,?,?)', (key,title,url,'queued',time.time(),folder_name))
        wake_worker()
    return key

def remove(key):
    folder(key)
    with connection() as db:
        db.execute("UPDATE downloads SET status='deleting', message='Stopping and removing files…' WHERE id=?", (key,))

        wake_worker()

def deleting(key):
    with connection() as db:
        row = db.execute('SELECT status FROM downloads WHERE id=?', (key,)).fetchone()
        return not row or row[0] == 'deleting'

def migrate_legacy_folders():
    """Move UUID-named movie directories into readable NAS folders.

    This is deliberately opt-in and is used once during deployment. Existing
    download IDs remain unchanged, so links, queue actions and the database
    continue to work after the move.
    """
    ROOT.mkdir(parents=True, exist_ok=True)
    moved = []
    for row in items():
        legacy = ROOT / row['id']
        if not legacy.is_dir() or legacy.is_symlink():
            continue
        target = ROOT / _clean_name(row.get('folder_name') or media_labels(row)[0])
        target.mkdir(parents=True, exist_ok=True)
        current_filename = row.get('filename') or ''
        new_filename = current_filename
        for source in sorted(legacy.iterdir()):
            if not source.is_file():
                continue
            desired = source.name
            if source.name == current_filename and row.get('status') == 'ready':
                _, stem = media_labels(row)
                desired = _clean_name(stem) + source.suffix.lower()
            destination = target / desired
            if destination.exists() and destination.resolve() != source.resolve():
                stem, suffix = destination.stem, destination.suffix
                number = 2
                while destination.exists():
                    destination = target / f'{stem} ({number}){suffix}'
                    number += 1
                desired = destination.name
            shutil.move(str(source), str(destination))
            if source.name == current_filename:
                new_filename = desired
            moved.append((row['id'], source.name, str(destination.relative_to(ROOT))))
        try:
            legacy.rmdir()
        except OSError:
            pass
        if new_filename != current_filename:
            update(row['id'], filename=new_filename)
    return moved

def remove_files(row):
    """Delete only this queue item's files, preserving sibling episodes."""
    path = folder(row['id'], row)
    if not path.exists():
        return
    work = path / ('.youtube-' + str(uuid.UUID(row['id'])))
    if work.is_dir() and not work.is_symlink():
        shutil.rmtree(work)
    filename = str(row.get('filename') or '')
    if filename:
        candidate = path / filename
        if candidate.is_file() and not candidate.is_symlink():
            candidate.unlink()
    for name in ('video.part', 'segments.ts', 'remux.mp4', 'stream.log'):
        candidate = path / name
        if candidate.is_file() and not candidate.is_symlink():
            candidate.unlink()
    try:
        path.rmdir()
    except OSError:
        pass

def public_response(url, headers=None):
    # Resolve and pin each connection to a public address, including redirects.
    for _ in range(6):
        u = validate_url(url)
        addresses = socket.getaddrinfo(u.hostname, 443, type=socket.SOCK_STREAM)
        if not addresses or any(not ipaddress.ip_address(a[4][0]).is_global for a in addresses):
            raise ValueError('Private network addresses are not supported.')
        conn = http.client.HTTPSConnection(u.hostname, timeout=20)
        raw = socket.create_connection(addresses[0][4][:2], timeout=20)
        try:
            conn.sock = ssl.create_default_context().wrap_socket(raw, server_hostname=u.hostname)
            conn.request('GET', (u.path or '/') + ('?' + u.query if u.query else ''), headers={'User-Agent':'Mozilla/5.0','Accept-Encoding':'identity', **(headers or {})})
            response = conn.getresponse()
        except Exception:
            raw.close()
            conn.close()
            raise
        if response.status in (301,302,303,307,308):
            url = urljoin(url, response.getheader('Location', ''))
            conn.close()
            continue
        if response.status != 200:
            conn.close()
            raise ValueError('The source returned HTTP ' + str(response.status) + '. Check the link or try again later.')
        return conn, response
    raise ValueError('The source redirects too many times.')

def download(row):
    key = row['id']
    path = folder(key, row)
    path.mkdir(parents=True, exist_ok=True)
    partial = path / 'video.part'
    conn = None
    old = path / row['filename'] if row.get('filename') else None
    row['_upgrade'] = bool(old and old.is_file() and not old.is_symlink())
    try:
        youtube = youtube_url(row['url'])
        if youtube:
            received = download_youtube(key, youtube, partial)
        elif urlsplit(row['url']).hostname in ('hdwatch.pro', 'www.hdwatch.pro'):
            from lib.video_streams import download_page
            received = download_page(row, partial)
            if deleting(key):
                return
            total = received
        else:
            received = direct_download(row, partial)
        if deleting(key):
            return
        finish(row, partial, received)
    except Exception as exc:
        if not deleting(key):
            message = str(exc) if isinstance(exc, ValueError) else 'The download failed or timed out. Check the source and retry.'
            if row['_upgrade'] and old.is_file():
                update(key, status='ready', received=old.stat().st_size, total=old.stat().st_size,
                       message=('Original kept; upgrade unavailable: ' + message)[:300])
            else:
                update(key, status='failed', message=message[:300])
    finally:
        partial.unlink(missing_ok=True)
        for name in ('segments.ts', 'remux.mp4', 'stream.log'):
            (path / name).unlink(missing_ok=True)

def download_youtube(key, url, partial):
    from yt_dlp import YoutubeDL
    from yt_dlp.utils import DownloadError

    last = 0
    def check_progress(info):
        nonlocal last
        now = time.monotonic()
        if now - last < 1 and info.get('status') != 'finished':
            return
        last = now
        if deleting(key):
            raise ValueError('Cancelled')
        received = info.get('downloaded_bytes') or 0
        if received > LIMIT or shutil.disk_usage(ROOT).free < RESERVE + received:
            raise ValueError('Download stopped to preserve free space.')
        update(key, received=received, total=info.get('total_bytes') or info.get('total_bytes_estimate') or 0,
               message='Downloading YouTube video…')

    update(key, message='Checking YouTube formats…', total=0)
    # A per-job directory isolates split tracks and any interrupted merge.
    work = partial.parent / ('.youtube-' + str(uuid.UUID(key)))
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(mode=0o700)
    try:
        options = {
            'outtmpl': str(Path(work) / 'clip.%(ext)s'),
            'format': 'bv[height<=1080][ext=mp4][vcodec^=avc1]+ba[ext=m4a]/b[height<=1080][ext=mp4]/bv[height<=1080]+ba/b[height<=1080]',
            'merge_output_format': 'mp4',
            'noplaylist': True, 'quiet': True, 'no_warnings': True,
            'cachedir': False, 'socket_timeout': 20, 'retries': 2,
            'fragment_retries': 2, 'max_filesize': LIMIT,
            'source_address': '0.0.0.0',
            'js_runtimes': {'deno': {'path': '/usr/local/bin/deno'}},
            'progress_hooks': [check_progress],
            'match_filter': lambda info, *, incomplete: 'Live stream' if info.get('is_live') else None,
        }
        try:
            with YoutubeDL(options) as client:
                client.extract_info(url, download=True, ie_key='Youtube')
        except DownloadError as exc:
            raise ValueError('YouTube could not download this video. Check access or retry later.') from exc
        outputs = [p for p in Path(work).glob('clip.*') if p.suffix in {'.mp4','.webm','.mkv'}]
        if len(outputs) != 1:
            raise ValueError('YouTube did not return a complete video. Use a public, recorded video.')
        size = outputs[0].stat().st_size
        if size > LIMIT or shutil.disk_usage(ROOT).free < RESERVE:
            raise ValueError('Video exceeds storage limits.')
        outputs[0].replace(partial)
        update(key, total=size, received=size, message='Checking video…')
        return size
    finally:
        shutil.rmtree(work, ignore_errors=True)


def direct_download(row, partial):
    key = row['id']
    conn = None
    try:
        conn, response = public_response(row['url'])
        mime = response.getheader('Content-Type', '').split(';')[0].lower()
        if mime in ('text/html','application/json','application/vnd.apple.mpegurl','application/x-mpegurl'):
            raise ValueError('This is a webpage or stream manifest. Paste a direct MP4, MOV, WebM or MKV file link.')
        total = int(response.getheader('Content-Length', '0'))
        if total < 0 or total > LIMIT or shutil.disk_usage(ROOT).free < total + RESERVE:
            raise ValueError('Not enough free space, or the video exceeds the 100 GB limit.')
        update(key, total=total, received=0, message='Downloading…')
        received, last = 0, 0
        with partial.open('wb') as output:
            while True:
                if deleting(key):
                    return
                data = response.read(256 * 1024)
                if not data:
                    break
                received += len(data)
                if received > LIMIT or shutil.disk_usage(ROOT).free < RESERVE:
                    raise ValueError('Download stopped to preserve 2 GB of free space.')
                output.write(data)
                if time.monotonic() - last > 1:
                    update(key, received=received)
                    last = time.monotonic()
        if total and received != total:
            raise ValueError('The connection ended before the full video arrived. Retry the download.')
        return received
    finally:
        if conn:
            conn.close()

def finish(row, partial, received):
        key = row['id']
        path = folder(key, row)
        probe = subprocess.run(['ffprobe','-v','error','-protocol_whitelist','file','-show_entries','stream=codec_type,height:format=format_name','-of','json',str(partial)], capture_output=True, timeout=30)
        metadata = json.loads(probe.stdout or '{}')
        formats = metadata.get('format',{}).get('format_name','')
        if probe.returncode or not any(s.get('codec_type') == 'video' for s in metadata.get('streams',[])):
            raise ValueError('The downloaded file is not a recognized video.')
        if not any(s.get('codec_type')=='video' and s.get('height',0)>0 for s in metadata.get('streams',[])):
            raise ValueError('The downloaded file has no usable video track.')
        extension = '.mp4' if 'mp4' in formats or 'mov' in formats else '.webm' if 'webm' in formats else '.mkv' if 'matroska' in formats else None
        if not extension:
            raise ValueError('Use an MP4, MOV, WebM or MKV video file.')
        from werkzeug.utils import secure_filename
        _, stem = media_labels(row)
        name = (secure_filename(stem)[:100] or 'Video') + extension
        old = path / row['filename'] if row.get('_upgrade') else None
        if old:
            validate_upgrade(old, partial)
            if old.suffix.lower() != extension:
                raise ValueError('Upgrade format changed; keeping the original file.')
            name = old.name
        if not old and (path / name).exists() and path.joinpath(name).resolve() != partial.resolve():
            stem = stem[:90]
            number = 2
            while (path / name).exists():
                name = f'{secure_filename(stem)[:90]} ({number}){extension}'
                number += 1
        with connection() as db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute('SELECT status FROM downloads WHERE id=?',(key,)).fetchone()[0] == 'deleting':
                return
            partial.replace(path / name)
            db.execute("UPDATE downloads SET status='ready', received=?, filename=?, message=? WHERE id=?", (received,name,row.get('_ready_message','Ready to watch'),key))

def media_info(path):
    result = subprocess.run(['ffprobe','-v','error','-show_entries',
        'stream=codec_type,height:format=duration','-of','json',str(path)],
        capture_output=True, timeout=30)
    if result.returncode:
        raise ValueError('Cannot verify video quality; keeping the original.')
    data = json.loads(result.stdout)
    return (max((s.get('height',0) for s in data.get('streams',[]) if s.get('codec_type')=='video'), default=0),
            float(data.get('format',{}).get('duration',0)),
            any(s.get('codec_type')=='audio' for s in data.get('streams',[])))

def validate_upgrade(old, new):
    old_height, old_duration, old_audio = media_info(old)
    height, duration, audio = media_info(new)
    if height < 1080 or height <= old_height:
        raise ValueError('No higher-resolution 1080p version available.')
    if not duration or not old_duration or abs(duration-old_duration)>max(5,old_duration*.02):
        raise ValueError('Upgrade duration differs from original; keeping the original.')
    if old_audio and not audio:
        raise ValueError('Upgrade is missing audio; keeping the original.')

def worker():
    import fcntl
    with DB.with_suffix('.lock').open('w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        drain_queue()


def drain_queue():
    with connection() as db:
        db.execute("UPDATE downloads SET status='queued', received=0 WHERE status='downloading'")
    while True:
        for row in items():
            if row['status'] == 'deleting':
                remove_files(row)
                with connection() as db:
                    db.execute('DELETE FROM downloads WHERE id=?', (row['id'],))
        with connection() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute("SELECT * FROM downloads WHERE status='queued' ORDER BY created LIMIT 1").fetchone()
            if row:
                db.execute("UPDATE downloads SET status='downloading' WHERE id=?", (row['id'],))
            else:
                # New requests take this same lock and recreate the marker.
                if db.execute("SELECT 1 FROM downloads WHERE status='deleting' LIMIT 1").fetchone():
                    continue
                DB.with_suffix('.wake').unlink(missing_ok=True)
                return
        download(dict(row))
