"""Read-only receipts for fixed services. No model-provided commands or endpoints."""
import json
import os
import re
import sqlite3
import stat
import subprocess
import time
from dataclasses import dataclass
from datetime import datetime

import state as s

REPOS = {"homelab": ("scrungus-homelab/config", "deploy.yaml"),
         "arc": ("scrungus/arc", "documentation.yml")}
APPS = {"accounts": ("identity", "accounts", "/healthz"),
        "arc-controller": ("arc-controller", "arc-controller", "/ready")}
SHA = r"[0-9a-f]{40}"
UUID = r"[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}"
RULE = re.compile(
    rf"(?:(?:push|ci) (?:homelab|arc) {SHA}|(?:live|release) (?:accounts|arc-controller) {SHA}"
    rf"|migration (?:identity|arc-controller) migrate-[a-z0-9-]{{1,45}} {UUID}|invitation {UUID})"
)


@dataclass(frozen=True)
class Result:
    ref: str = ""
    reason: str = ""
    retry: bool = False


def contract(goal):
    if goal.startswith("verify: "):
        return "", goal[8:]
    if " => " in goal:
        return tuple(goal.rsplit(" => ", 1))
    return None


def invoke(*args):
    # Restrict commands to projections of public metadata, never credentials or pod logs.
    proc = subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, timeout=5, cwd=s.HOME,
                          env=dict(os.environ, GH_PROMPT_DISABLED="1", GH_NO_UPDATE_NOTIFIER="1"))
    if proc.returncode or len(proc.stdout) > 12000:
        raise OSError("receipt unavailable")
    return proc.stdout.decode().strip()


def gh(repo, path, projection):
    return invoke("/usr/bin/gh", "api", "--hostname", "github.com", "--method", "GET",
                  "repos/" + repo + "/" + path, "--jq", projection)


def kube(ns, kind, name, *fields):
    projection = "".join("{" + f + "}" + '{"|"}' for f in fields)
    value = invoke("/usr/local/bin/kubectl", "--request-timeout=4s", "-n", ns,
                   "get", kind, name, "-o", "jsonpath=" + projection)
    parts = value.split("|")
    if len(parts) != len(fields)+1 or parts[-1]:
        raise ValueError()
    return parts[:-1]


def github(action, project, sha):
    repo, workflow = REPOS[project]
    if action == "push":
        head = gh(repo, "commits/main", ".sha")
        if not re.fullmatch(SHA, head):
            raise ValueError()
        if head != sha:
            return Result(reason="Expected revision is not the current main tip")
        return Result(f"Published {project} main {sha}")
    path = f"actions/workflows/{workflow}/runs?branch=main&head_sha={sha}&per_page=1"
    raw = gh(repo, path, ".workflow_runs[0] | {id,head_sha,head_branch,path,status,conclusion}")
    run = json.loads(raw)
    if not isinstance(run, dict) or not run.get("id"):
        return Result(reason="No matching workflow run yet", retry=True)
    if (run.get("head_sha") != sha or run.get("head_branch") != "main"
            or run.get("path") != ".github/workflows/" + workflow
            or type(run["id"]) is not int or run["id"] <= 0):
        return Result(reason="Workflow revision or identity mismatch")
    if run.get("status") != "completed":
        return Result(reason="Workflow pending", retry=True)
    if run.get("conclusion") != "success":
        return Result(reason=f"Workflow {run['id']} did not pass")
    return Result(f"CI {sha} https://github.com/{repo}/actions/runs/{run['id']}")


def live(app, sha):
    ns, deploy, probe = APPS[app]
    repo, path, destination, revision, sync, health, stamp = kube(
        "argocd", "applications.argoproj.io", ns, ".spec.source.repoURL",
        ".spec.source.path", ".spec.destination.namespace", ".status.sync.revision",
        ".status.sync.status", ".status.health.status", ".status.reconciledAt")
    if (repo, path, destination) != ("https://github.com/scrungus-homelab/config.git",
                                      "helm/" + ns, ns):
        return Result(reason="Argo source or destination mismatch")
    age = time.time() - datetime.fromisoformat(stamp.replace("Z","+00:00")).timestamp()
    if not -30 <= age <= 600 or (revision, sync, health) != (sha, "Synced", "Healthy"):
        return Result(reason="Argo revision, sync or health pending", retry=True)
    gen, seen, want, actual, ready, updated, available, paths = kube(
        ns, "deployment", deploy, ".metadata.generation", ".status.observedGeneration",
        ".spec.replicas", ".status.replicas", ".status.readyReplicas", ".status.updatedReplicas",
        ".status.availableReplicas", ".spec.template.spec.containers[*].readinessProbe.httpGet.path")
    if (not gen or gen != seen or not want.isdigit() or int(want) < 1
            or any(x != want for x in (actual,ready,updated,available)) or probe not in paths.split()):
        return Result(reason="Rollout or readiness probe pending", retry=True)
    return Result(f"Live {app} · Argo {sha} · {ready}/{want} ready via {probe}")


def invitation(op):
    # Use only an owner-provided, consistent local backup. No access to the worker mount.
    path = s.HOME / ".config/telegram-codex/accounts-history.db"
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077
            or path.resolve() != path or info.st_size > 64*1024*1024):
        return Result(reason="Owner history snapshot cannot be trusted")
    db = sqlite3.connect(path.as_uri()+"?mode=ro&immutable=1",uri=True,timeout=1)
    try:
        db.execute("PRAGMA trusted_schema=OFF")
        start = time.monotonic()
        db.set_progress_handler(lambda: int(time.monotonic()-start > 1), 1000)
        row = db.execute("SELECT outcome,target FROM operations WHERE id=?", (op,)).fetchone()
        if row and row[0] == "issued" and re.fullmatch(UUID, str(row[1])):
            return Result("Invitation issued · operation " + op)
        return Result(reason="No issued receipt. Recheck owner Activity before any retry")
    finally:
        db.close()


def read(rule):
    if not RULE.fullmatch(rule):
        return Result(reason="Unsupported verification rule. Check /task")
    parts = rule.split()
    action, target = parts[:2]
    try:
        if action == "invitation":
            return invitation(target)
        if action == "migration":
            name, uid = parts[2:]
            actual, complete, deleting = kube(target, "job", name, ".metadata.uid",
                '.status.conditions[?(@.type=="Complete")].status', ".metadata.deletionTimestamp")
            if actual == uid and complete == "True" and not deleting:
                return Result(f"Migration job completed · {target}/{name} {uid}")
            return Result(reason="Migration Job UID or completion unconfirmed")
        sha = parts[2]
        if action == "release":
            tip = github("push", "homelab", sha)
            if not tip.ref:
                return tip
            ci = github("ci", "homelab", sha)
            if not ci.ref:
                return ci
            deployed = live(target, sha)
            if not deployed.ref:
                return deployed
            return Result(deployed.ref + " · main published · " + ci.ref)
        if action == "live":
            return live(target, sha)
        return github(action, target, sha)
    except (OSError, ValueError, OverflowError, sqlite3.Error, subprocess.TimeoutExpired):
        if action == "invitation":
            return Result(reason="Owner Activity receipt required. Was the invitation issued?")
        return Result(reason=f"{action} lookup unavailable. Check access and connectivity", retry=True)
