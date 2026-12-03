# The RoboRobo service on Sterling

`program serve` in one pod in the `bizon` namespace. Every few minutes it
merges what you pushed to each program, records ended Hatteras jobs, and
runs any line with something new to do (see `src/roborobo/service.py` and
`docs/always-on.md`). The pod's home is a volume laid out like your Mac
(`/Users/bizon/Projects/experiments/...`), so the paths `program sync`
renders into program files are the same here.

Turn off the Mac's night runner before starting the service: two runners
would act on the same lines.

```bash
launchctl bootout gui/$(id -u)/org.renci.roborobo.sequel
```

## Once: keys and secrets

1. **A key for Hatteras**, the service's own, with no passphrase:

   ```bash
   ssh-keygen -t ed25519 -N "" -C roborobo-service -f roborobo-hatteras
   ssh-copy-id -i roborobo-hatteras.pub hatteras
   ```

2. **A deploy key per program**, with write access, since the service pushes
   (GitHub → the repository → Settings → Deploy keys → Allow write access):

   ```bash
   ssh-keygen -t ed25519 -N "" -C roborobo-service-sequel -f roborobo-github-sequel
   ```

3. **Host keys**, checked against GitHub's published fingerprints and the
   key your Mac already trusts for `ht1.renci.org`:

   ```bash
   ssh-keyscan github.com ht1.renci.org > known_hosts
   ssh-keygen -lf known_hosts
   ```

4. **The secret** the pod reads them from:

   ```bash
   kubectl create secret generic roborobo-ssh -n bizon \
     --from-file=hatteras=roborobo-hatteras \
     --from-file=github-sequel=roborobo-github-sequel \
     --from-file=known_hosts=known_hosts
   ```

   Then delete the private key files from your Mac, or keep them somewhere
   safe; the cluster has its copy.

5. **Claude**: the service and its agent runs use their own token, made with
   `claude setup-token` while signed in to the account they should draw on,
   so they don't share miner2049er's allowance (on Nov 23 they did, hit the
   limit, and ran Sonnet). Paste it at the prompt; it stays out of your
   shell history:

   ```bash
   read -rs TOKEN && kubectl create secret generic roborobo-claude -n bizon --from-literal=CLAUDE_CODE_OAUTH_TOKEN="$TOKEN" && unset TOKEN
   ```

6. **Your commit identity**: set `GIT_EMAIL` in `deployment.yaml`.

## Build and deploy

```bash
docker buildx build --platform linux/amd64 -t ghcr.io/cbizon/roborobo:0.1-$(git rev-parse --short HEAD) --push deploy/sterling
```

Put the tag and digest the push prints into `deployment.yaml`, then:

```bash
kubectl apply -n bizon -f deploy/sterling/rbac.yaml -f deploy/sterling/pvc.yaml -f deploy/sterling/deployment.yaml -f deploy/sterling/service.yaml
kubectl logs -n bizon -f deploy/roborobo-service
```

The image holds only tools. RoboRobo runs from its clone on the volume, at
`ROBOROBO_REF`, updated each time the pod starts: to pick up a merged
RoboRobo change, restart the pod.

```bash
kubectl rollout restart -n bizon deploy/roborobo-service
```

## Day to day

- **Lines in parallel:** each line runs in its own worktree beside the
  program (`/Users/bizon/Projects/experiments/sequel.L0019`, branch
  `line/L0019`), and the service merges clean runs into main. Set
  `[service] max_parallel_lines` in the program's `program.toml` to run
  several at once (each agent pod asks for 1 CPU of the namespace's 8). A
  line paused by a conflict is fixed in its worktree and resumed with
  `program serve --resume sequel:L0019`.

- **The dashboard:** what needs you (a pause, proposed lines, the latest
  questions, doubted claims, failed jobs, lines held by the limits), then a
  row per line with its last run, the checker's verdicts, jobs in flight and
  a Discuss link that opens a Claude Code thread on that line in your clone.
  It links to the full program map. From the Mac:

  ```bash
  kubectl port-forward -n bizon svc/roborobo-dashboard 8080:80
  ```

  then open <http://localhost:8080/>. It refreshes every minute.

- **Acting from the dashboard:** approve or drop a line the agent proposed;
  answer a line's questions or instruct it (saved to
  `lines/<line>/instruction.md`; nothing starts yet); press **Start** when
  you've said everything, and the line runs next whatever its limits; close,
  pause or reopen a line with a comment; resume a stopped line. A badge on
  each line says where it is: running, asks you, ready when you are,
  queued, waiting on jobs, stopped, idle.
  The page asks once for your dashboard token and keeps it in your browser.
  Make the token once, and read it back when a browser asks:

  ```bash
  kubectl create secret generic roborobo-dashboard -n bizon --from-literal=token=$(openssl rand -hex 24)
  kubectl get secret roborobo-dashboard -n bizon -o jsonpath='{.data.token}' | base64 -d
  ```

  Agent pods can reach the page but never get the token, so they can't act
  as you.
- **Jobs on the Mac** (`[hosts.mac]`, `kind = "pull"`): `roborobo agent` on
  the Mac reaches the API through `kubectl port-forward` and sends a token of
  its own, which lets it take and report jobs on `mac` and nothing else. Make
  it once, keep it in the Mac's Keychain, and restart the service so it reads
  the secret:

  ```bash
  TOKEN=$(openssl rand -hex 24) && kubectl create secret generic roborobo-agent-mac -n bizon --from-literal=token=$TOKEN && security add-generic-password -s roborobo-agent -a mac -w "$TOKEN" && unset TOKEN
  ```

  ```bash
  kubectl rollout restart -n bizon deploy/roborobo-service
  ```

  Then, on the Mac, from RoboRobo's checkout:

  ```bash
  uv run roborobo agent --host mac --port-forward bizon/roborobo-api:8081
  ```

  It keeps the Mac awake (`caffeinate -i`) while it runs; Ctrl-C stops it,
  and any job it was running is reported FAILED. Approving your own files still takes `program approve` and your
  signing key.

- **What it is doing:** the log, or the status file.

  ```bash
  kubectl exec -n bizon deploy/roborobo-service -- cat /Users/bizon/.roborobo/status.md
  ```

- **A paused program** (a run left the repository dirty, `program check`
  failed, or a merge conflicted): fix the cause in the pod's clone, then

  ```bash
  kubectl exec -n bizon deploy/roborobo-service -- uv run --project /Users/bizon/Projects/experiments/research-programs program serve --resume sequel
  ```

- **Instructions and approvals** work as now: write and push from your Mac.
  The service merges them at its next look and runs the lines they name.
  Pull on your Mac to see what the runs did.

## How runs are kept apart from the keys

Each agent run is a Job of its own (`roborobo-<day>-<line>-...`), from the
service's image, on the service's node. It mounts only `Projects/` and uv's
cache from the volume and gets the Claude token; the service's keys are in a
memory-only folder no run mounts. `program submit`, `jobs` and `fetch` in a
run are sent to the service (`roborobo-api`), which runs them with its keys
for the run holding the current token. Watch runs with

```bash
kubectl get jobs -n bizon -l app.kubernetes.io/component=agent
```

## Limits

- Data recorded on your Mac (artifacts with host `local`) isn't visible in
  the pod. Runs here see the program's records, Hatteras artifacts, and
  data they make in the pod.
- The namespace has 8 CPUs in all, so long compute stays on Hatteras; the
  pod requests half a CPU.
