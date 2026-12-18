# Website CI and deployment

Storage is the mesh monorepo. The root website is its automatic deployment unit.
GitHub Actions workflow web.yml checks Python syntax and Jinja templates on pushes and pull requests. Only a successful push to main is eligible for deployment. After CI completes successfully, web-notify.yml sends an untrusted wake-up hint through ntfy.sh. A small user service holds an outbound JSON stream and starts the deployer immediately. The deployer independently fetches fresh GitHub CI status; notification contents never select code or commands. There is no scheduled GitHub polling. Server → Services → Recheck GitHub requests a manual check if a notification was missed. No runner, incoming port, GitHub credential or Docker socket is exposed to Actions.

The installed deployer is ~/.local/lib/tamestorage-web-deploy/{pull,check}.py. Its state and source hashes are in ~/.local/state/tamestorage-web-deploy/current.json. Source is installed in /srv/docker/tamestorage. Existing compose/environment settings remain local. Directory mounts for lib, routes, templates and static, plus app.py, allow supported source changes without rebuilding dependencies.

The explicit files.json manifest separates the main website from phone/aircon source sharing the monorepo directories. Add a new web file to this manifest to deploy it. Automatic scope is app.py, Python and MJS under lib/routes, HTML templates and static assets. Source removals within that managed set are applied too. Dependencies, Dockerfiles, compose, environment files, workers, native services, clients and other mesh services require a separate deployment. Do not commit secrets. Public web assets remain public.

The deployer validates source checksums, refuses unpublished server edits and serializes updates. It restarts only web and waits for Docker health plus HTTP 200. Failed updates restore previous source bytes held in memory and restart web again. Rollback cannot undo application data changes or guarantee recovery after host power loss during file replacement. Publish server edits before the next deployment. To pause notifications for maintenance, stop tamestorage-web-notify.service. The currently installed deployer itself is updated deliberately, never by repository source updates.

Commands on the main server as tameszaza:
- systemctl --user status tamestorage-web-notify.service
- systemctl --user start tamestorage-web-deploy.service
- tail -40 ~/.local/state/tamestorage-web-deploy/deploy.log
- systemctl --user stop tamestorage-web-notify.service
- systemctl --user start tamestorage-web-notify.service
- tail -40 ~/.local/state/tamestorage-web-deploy/notify.log

Checks run on GitHub infrastructure. The server does no dependency installation or Docker image build. Updates briefly restart the website. A CI failure leaves the current release running and appears in GitHub Actions. Deployment errors appear as failed systemd runs and in deploy.log, capped at two 128 KiB files. Existing monitoring checks website availability.

Verified initial source alignment and Python/Jinja checks on the running environment. Tests simulate successful deployment, local-edit refusal and rollback on health failure. See the server SERVICES.md for the live activation state.

The notification relay is external infrastructure. The public topic carries only public CI run IDs, no credentials, source, host address or deployment authority. During a relay outage, use the admin Recheck GitHub button or start the deploy service manually. Burst wakeups are coalesced to three checks per five minutes, with one pending check retained. Network reconnection waits ten seconds; bounded logs use two 128 KiB files. GitHub notification success confirms relay acceptance, not successful server deployment. Read deploy.log and current.json for the actual result.

The Recheck GitHub POST route uses existing Admin authentication and CSRF. It sends only a fixed operation to the private Unix socket /srv/tamestorage/.tamestorage_state/web-deploy/control.sock. The notification service owns the socket and can only start the existing deploy unit. The button acknowledges the request, not completion. deploy.log records success, pending CI, local edits or failures. No browser or server GitHub polling is added by this control. The obsolete timer was disabled and removed.
