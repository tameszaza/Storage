import secrets
from flask import abort, jsonify, render_template, request, session, send_from_directory, url_for
from lib.security import admin_required
from lib import video_downloads as videos

def register_routes(app):
    @app.get('/videos')
    @admin_required
    def videos_page():
        session.setdefault('video_csrf', secrets.token_urlsafe(32))
        return render_template('videos.html', video_csrf=session['video_csrf'])

    @app.get('/videos/status')
    @admin_required
    def videos_status():
        result = []
        for row in videos.items():
            item = {k:v for k,v in row.items() if k != 'url'}
            item['folder_url'] = url_for('index', path='Admin/Movies/' + str(row.get('folder_name') or ''))
            item['folder_label'] = 'Admin / Movies / ' + str(row.get('folder_name') or 'Movies')
            result.append(item)
        return jsonify(items=result)

    @app.post('/videos/action')
    @admin_required
    def videos_action():
        if not secrets.compare_digest(request.headers.get('X-CSRF-Token',''), session.get('video_csrf','invalid')):
            abort(403)
        data = request.get_json() or {}
        try:
            if data.get('action') == 'add':
                title = str(data.get('title','')).strip()[:120]
                url = str(data.get('url','')).strip()
                if not title or len(url) > 4096:
                    raise ValueError('Enter a title and a valid video link.')
                videos.enqueue(title, url)
            elif data.get('action') == 'delete':
                videos.remove(str(data.get('id','')))
            elif data.get('action') == 'retry':
                with videos.connection() as db:
                    db.execute("UPDATE downloads SET status='queued', message='', received=0 WHERE id=? AND status='failed'", (data.get('id'),))
                    if db.total_changes:
                        videos.wake_worker()
            else:
                abort(400)
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        return jsonify(ok=True)

    @app.get('/videos/<key>/file')
    @admin_required
    def videos_file(key):
        row = next((r for r in videos.items() if r['id'] == key and r['status']=='ready'), None)
        if not row:
            abort(404)
        return send_from_directory(videos.folder(key), row['filename'], conditional=True, as_attachment=request.args.get('download') == '1')

    @app.get('/videos/<key>/still')
    @admin_required
    def video_still(key):
        """One seek for the featured video only. Never run a background scan."""
        import subprocess
        from flask import Response
        row = next((r for r in videos.items() if r['id'] == key and r['status'] == 'ready'), None)
        if not row:
            abort(404)
        folder = videos.folder(key, row)
        path = folder / row['filename']
        if path.parent != folder or path.is_symlink() or not path.is_file():
            abort(404)
        try:
            frame = subprocess.run([
                'ffmpeg', '-v', 'error', '-nostdin', '-protocol_whitelist', 'file',
                '-format_whitelist', 'mov,mp4,m4a,3gp,3g2,mj2,matroska,webm',
                '-threads', '1', '-ss', '60' if row['received'] > 100 * 1024**2 else '1', '-noaccurate_seek', '-i', str(path),
                '-map', '0:V:0', '-frames:v', '1', '-filter_threads', '1',
                '-vf', 'scale=min(1280\\,iw):-2', '-threads', '1', '-q:v', '4',
                '-f', 'image2pipe', '-c:v', 'mjpeg', '-'
            ], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=6)
        except (OSError, subprocess.TimeoutExpired):
            return '', 204
        if frame.returncode or not frame.stdout:
            return '', 204
        return Response(frame.stdout, mimetype='image/jpeg',
                        headers={'Cache-Control': 'private, max-age=86400'})
