# Website CI and deployment

Storage is the mesh monorepo. The root website is its automatic deployment unit.
GitHub Actions workflow web.yml checks Python syntax and Jinja templates on pushes and pull requests. Only a successful push to main is eligible for deployment. A user systemd timer on the main server polls every five minutes. No runner, incoming port, GitHub credential or Docker socket is exposed to Actions.

The installed deployer is ~/.local/lib/tamestorage-web-deploy/{pull,check}.py. Its state and source hashes are in ~/.local/state/tamestorage-web-deploy/current.json. Source is installed in /srv/docker/tamestorage. Existing compose/environment settings remain local. Directory mounts for lib, routes, templates and static, plus app.py, allow supported source changes without rebuilding dependencies.

The explicit files.json manifest separates the main website from phone/aircon source sharing the monorepo directories. Add a new web file to this manifest to deploy it. Automatic scope is app.py, Python and MJS under lib/routes, HTML templates and static assets. Source removals within that managed set are applied too. Dependencies, Dockerfiles, compose, environment files, workers, native services, clients and other mesh services require a separate deployment. Do not commit secrets. Public web assets remain public.

The deployer validates source checksums, refuses unpublished server edits and serializes updates. It restarts only web and waits for Docker health plus HTTP 200. Failed updates restore previous source bytes held in memory and restart web again. Rollback cannot undo application data changes or guarantee recovery after host power loss during file replacement. Publish server edits before the next deployment, or stop the timer while doing maintenance. The currently installed deployer itself is updated deliberately, never by repository source updates.

Commands on the main server as tameszaza:
- systemctl --user status tamestorage-web-deploy.timer
- systemctl --user start tamestorage-web-deploy.service
- tail -40 ~/.local/state/tamestorage-web-deploy/deploy.log
- systemctl --user stop tamestorage-web-deploy.timer

Checks run on GitHub infrastructure. The server does no dependency installation or Docker image build. Updates briefly restart the website. A CI failure leaves the current release running and appears in GitHub Actions. Deployment errors appear as failed systemd runs and in deploy.log, capped at two 128 KiB files. Existing monitoring checks website availability.

Verified initial source alignment and Python/Jinja checks on the running environment. Tests simulate successful deployment, local-edit refusal and rollback on health failure. See the server SERVICES.md for the live activation state.
