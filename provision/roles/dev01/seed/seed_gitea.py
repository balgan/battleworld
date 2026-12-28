#!/usr/bin/env python3
"""Load the generated company content into a running Gitea.

    seed_gitea.py --url http://127.0.0.1:3000 --container gitea --content <content/git> --state <dir>

Environment: GITEA_ADMIN_USER, GITEA_ADMIN_PASSWORD, optional GITEA_ADMIN_EMAIL.

Creates the site admin (through the gitea CLI inside the container), an API token for it, the users and
the organisation from users.json, then replays every repository under repos/ commit by commit with the
recorded author, date and message and pushes it. Finally account, repository and activity timestamps are
moved back to the dates in the content so the instance looks as old as its history.

Safe to re-run: existing users, organisations and fully pushed repositories are left alone.
Outputs in --state: gitea-token (the admin API token) and shas.json ({"owner/repo": [commit hash, ...]}).
Stdlib only; needs git and docker on the PATH.
"""
import argparse
import base64
import datetime as dt
import json
import os
import pathlib
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request

TOKEN_NAME = "jenkins"


def log(msg):
    print("[gitea-seed] %s" % msg, flush=True)


class Api(object):
    def __init__(self, base, user=None, password=None, token=None):
        self.base = base.rstrip("/") + "/api/v1"
        self.user, self.password, self.token = user, password, token

    def call(self, method, path, body=None, sudo=None, basic=False, ok=(200, 201, 202, 204)):
        headers = {"Accept": "application/json"}
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if self.token and not basic:
            headers["Authorization"] = "token " + self.token
        else:
            raw = ("%s:%s" % (self.user, self.password)).encode("utf-8")
            headers["Authorization"] = "Basic " + base64.b64encode(raw).decode("ascii")
        if sudo:
            headers["Sudo"] = sudo
        req = urllib.request.Request(self.base + path, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                status, raw, hdrs = resp.status, resp.read(), resp.headers
        except urllib.error.HTTPError as exc:
            status, raw, hdrs = exc.code, exc.read(), exc.headers
        payload = None
        if raw:
            try:
                payload = json.loads(raw.decode("utf-8"))
            except ValueError:
                payload = raw.decode("utf-8", "replace")
        if ok is not None and status not in ok:
            raise RuntimeError("%s %s -> %s %s" % (method, path, status, str(payload)[:300]))
        return status, payload, hdrs


def wait_ready(url, seconds=300):
    end = time.time() + seconds
    while time.time() < end:
        try:
            with urllib.request.urlopen(url.rstrip("/") + "/api/v1/version", timeout=5) as resp:
                if resp.status == 200:
                    return json.loads(resp.read().decode())["version"]
        except Exception:  # noqa: BLE001
            pass
        time.sleep(3)
    raise RuntimeError("Gitea did not answer on %s within %ss" % (url, seconds))


def gitea_cli(container, *args, check=True):
    cmd = ["docker", "exec", "-u", "git", container, "gitea"] + list(args)
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True)
    if check and res.returncode != 0:
        raise RuntimeError("gitea %s failed: %s" % (" ".join(args[:3]), res.stdout.strip()[-400:]))
    return res


def ensure_admin(container, user, password, email):
    listing = gitea_cli(container, "admin", "user", "list", "--admin").stdout
    names = [line.split()[1] for line in listing.splitlines()[1:] if len(line.split()) > 1]
    if user in names:
        gitea_cli(container, "admin", "user", "change-password", "--username", user, "--password", password)
        return False
    gitea_cli(container, "admin", "user", "create", "--admin", "--username", user, "--password", password,
              "--email", email, "--must-change-password=false")
    return True


def ensure_token(api, state):
    """Reuse the saved admin token when it still works, otherwise (re)create it."""
    path = state / "gitea-token"
    if path.exists():
        token = path.read_text().strip()
        probe = Api(api.base[:-len("/api/v1")], token=token)
        status, _, _ = probe.call("GET", "/user", ok=None)
        if status == 200:
            return token
    api.call("DELETE", "/users/%s/tokens/%s" % (api.user, TOKEN_NAME), basic=True, ok=None)
    _, payload, _ = api.call("POST", "/users/%s/tokens" % api.user, {"name": TOKEN_NAME, "scopes": ["all", "sudo"]}, basic=True)
    token = payload["sha1"]
    path.write_text(token + "\n")
    os.chmod(str(path), 0o600)
    return token


def ensure_users(api, users):
    created = 0
    for u in users:
        body = {"username": u["username"], "email": u["email"], "password": u["password"], "full_name": u["full_name"],
                "must_change_password": False, "send_notify": False, "visibility": u.get("visibility", "public")}
        status, payload, _ = api.call("POST", "/admin/users", body, ok=None)
        if status == 201:
            created += 1
        elif status != 422:
            raise RuntimeError("create user %s -> %s %s" % (u["username"], status, str(payload)[:200]))
        patch = {"login_name": u["username"], "source_id": 0, "full_name": u["full_name"], "email": u["email"],
                 "location": u.get("location", ""), "description": u.get("description", ""),
                 "visibility": u.get("visibility", "public"), "active": True, "admin": bool(u.get("is_admin")),
                 "allow_create_organization": True, "prohibit_login": False, "restricted": False}
        api.call("PATCH", "/admin/users/%s" % u["username"], patch)
    return created


def ensure_org(api, org, users):
    status, _, _ = api.call("GET", "/orgs/%s" % org["name"], ok=None)
    if status != 200:
        api.call("POST", "/orgs", {"username": org["name"], "full_name": org["full_name"], "description": org["description"],
                                   "website": org.get("website", ""), "location": org.get("location", ""),
                                   "visibility": org.get("visibility", "public"), "repo_admin_change_team_access": True})
    _, teams, _ = api.call("GET", "/orgs/%s/teams" % org["name"])
    by_name = {t["name"]: t["id"] for t in teams}
    for owner in org.get("owners", []):
        api.call("PUT", "/teams/%d/members/%s" % (by_name["Owners"], owner))
    for team in org.get("teams", []):
        if team["name"] not in by_name:
            _, made, _ = api.call("POST", "/orgs/%s/teams" % org["name"], {
                "name": team["name"], "description": team.get("description", ""), "permission": team.get("permission", "write"),
                "includes_all_repositories": True, "can_create_org_repo": True,
                "units": ["repo.code", "repo.issues", "repo.pulls", "repo.releases", "repo.wiki"]})
            by_name[team["name"]] = made["id"]
        for member in team["members"]:
            api.call("PUT", "/teams/%d/members/%s" % (by_name[team["name"]], member))
    # People list their membership publicly, like most small teams never bother to change.
    for u in users:
        api.call("PUT", "/orgs/%s/public_members/%s" % (org["name"], u["username"]), sudo=u["username"], ok=None)


def git(args, cwd, env, stdin=None):
    res = subprocess.run(["git"] + args, cwd=str(cwd), env=env, input=stdin, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         universal_newlines=True)
    if res.returncode != 0:
        raise RuntimeError("git %s failed in %s: %s" % (" ".join(args[:2]), cwd, (res.stderr or res.stdout).strip()[-500:]))
    return res.stdout.strip()


def base_env(state):
    """A git environment that ignores whatever configuration the machine running the seeder has."""
    home = state / "git-home"
    home.mkdir(parents=True, exist_ok=True)
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update({"HOME": str(home), "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_TERMINAL_PROMPT": "0",
                "LC_ALL": "C"})
    return env


def replay(repo_dir, work, env):
    """Rebuild one repository from commits.json. Returns the list of commit hashes, oldest first."""
    commits = json.loads((repo_dir / "commits.json").read_text(encoding="utf-8"))
    if work.exists():
        shutil.rmtree(str(work))
    work.mkdir(parents=True)
    git(["init", "-q", "-b", "main", "."], work, env)
    for key, value in (("core.autocrlf", "false"), ("core.filemode", "true"), ("commit.gpgsign", "false"),
                       ("core.hooksPath", os.devnull), ("gc.auto", "0")):
        git(["config", key, value], work, env)
    shas = []
    for c in commits:
        for ch in c["changes"]:
            target = work / ch["path"]
            if ch["op"] == "delete":
                if target.exists():
                    target.unlink()
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(str(repo_dir / ch["blob"]), str(target))
            os.chmod(str(target), 0o755 if ch.get("mode") == "100755" else 0o644)
        cenv = dict(env)
        cenv.update({"GIT_AUTHOR_NAME": c["author"]["name"], "GIT_AUTHOR_EMAIL": c["author"]["email"],
                     "GIT_COMMITTER_NAME": c["author"]["name"], "GIT_COMMITTER_EMAIL": c["author"]["email"],
                     "GIT_AUTHOR_DATE": c["date"], "GIT_COMMITTER_DATE": c["date"]})
        git(["add", "-A", "."], work, cenv)
        git(["commit", "-q", "--no-verify", "-F", "-"], work, cenv, stdin=c["message"] + "\n")
        shas.append(git(["rev-parse", "HEAD"], work, env))
        for tag in c.get("tags", []):
            git(["tag", tag], work, env)
    return shas


def push(work, env, url, user, token):
    auth = base64.b64encode(("%s:%s" % (user, token)).encode()).decode()
    penv = dict(env)
    penv.update({"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "http.extraHeader", "GIT_CONFIG_VALUE_0": "Authorization: Basic " + auth})
    git(["push", "-q", "--force", url, "main"], work, penv)
    git(["push", "-q", "--force", "--tags", url], work, penv)


def commit_count(api, owner, name, expect=None, wait=0):
    """Number of commits on the default branch as Gitea reports it (0 for an empty repository).

    Gitea updates a repository's state from the post-receive hook, so right after a push the answer can lag;
    with expect and wait the call polls until the expected number shows up.
    """
    end = time.time() + wait
    while True:
        status, body, hdrs = api.call("GET", "/repos/%s/%s/commits?limit=1&stat=false" % (owner, name), ok=None)
        got = int(hdrs.get("X-Total-Count") or hdrs.get("X-Total") or 0) if status == 200 else 0
        if expect is None or got == expect or time.time() >= end:
            if expect is not None and got != expect:
                log("%s/%s: commit list answered HTTP %s %s" % (owner, name, status, str(body)[:200]))
            return got
        time.sleep(2)


def ensure_repos(api, content, state, url, admin):
    env = base_env(state)
    index = json.loads((content / "repos" / "index.json").read_text(encoding="utf-8"))
    shas_path = state / "shas.json"
    all_shas = json.loads(shas_path.read_text()) if shas_path.exists() else {}
    metas = []
    for entry in index:
        repo_dir = content / entry["dir"]
        meta = json.loads((repo_dir / "repo.json").read_text(encoding="utf-8"))
        metas.append(meta)
        owner, name = meta["owner"], meta["name"]
        full = "%s/%s" % (owner, name)
        status, _, _ = api.call("GET", "/repos/%s" % full, ok=None)
        if status != 200:
            body = {"name": name, "description": meta.get("description", ""), "private": bool(meta.get("private")),
                    "default_branch": meta.get("default_branch", "main"), "auto_init": False}
            if meta.get("owner_type") == "org":
                api.call("POST", "/orgs/%s/repos" % owner, body)
            else:
                api.call("POST", "/admin/users/%s/repos" % owner, body)
        if commit_count(api, owner, name) == meta["commit_count"] and full in all_shas:
            log("%s: already complete (%d commits)" % (full, meta["commit_count"]))
            continue
        work = state / "work" / owner / name
        shas = replay(repo_dir, work, env)
        push(work, env, "%s/%s.git" % (url.rstrip("/"), full), admin, api.token)
        got = commit_count(api, owner, name, expect=meta["commit_count"], wait=60)
        if got != meta["commit_count"]:
            raise RuntimeError("%s: pushed %d commits but Gitea reports %d" % (full, meta["commit_count"], got))
        all_shas[full] = shas
        shas_path.write_text(json.dumps(all_shas, indent=1))
        patch = {"description": meta.get("description", ""), "private": bool(meta.get("private")), "has_wiki": False,
                 "has_projects": False}
        if meta.get("website"):
            patch["website"] = meta["website"]
        api.call("PATCH", "/repos/%s" % full, patch)
        if meta.get("topics"):
            api.call("PUT", "/repos/%s/topics" % full, {"topics": meta["topics"]}, ok=None)
        shutil.rmtree(str(work), ignore_errors=True)
        log("%s: %d commits pushed (%s)" % (full, len(shas), "private" if meta.get("private") else "public"))
    return metas


def unix(iso):
    return int(dt.datetime.fromisoformat(iso).timestamp())


def sql_str(value):
    return "'" + str(value).replace("'", "''") + "'"


def backdate(container, users, org, metas, content, admin):
    """Move 'created' and activity timestamps back to the dates of the generated history."""
    last_seen = {}
    for meta in metas:
        commits = json.loads((content / "repos" / meta["owner"] / meta["name"] / "commits.json").read_text(encoding="utf-8"))
        for c in commits:
            u = c["author"]["username"]
            last_seen[u] = max(last_seen.get(u, 0), unix(c["date"]))
    org_created = unix(org["created"]) - 3 * 86400
    sql = [".timeout 20000", "BEGIN;"]
    sql.append("UPDATE \"user\" SET created_unix=%d, updated_unix=%d WHERE lower_name=%s;" % (org_created - 3600, org_created - 3600, sql_str(admin.lower())))
    sql.append("UPDATE \"user\" SET created_unix=%d, updated_unix=%d WHERE lower_name=%s;" % (org_created, org_created, sql_str(org["name"].lower())))
    for u in users:
        joined = unix(u["joined"]) - 5400
        seen = last_seen.get(u["username"], joined) + 1800
        sql.append("UPDATE \"user\" SET created_unix=%d, updated_unix=%d, last_login_unix=%d WHERE lower_name=%s;"
                   % (joined, seen, seen, sql_str(u["username"].lower())))
    for meta in metas:
        where = "owner_name=%s AND lower_name=%s" % (sql_str(meta["owner"]), sql_str(meta["name"].lower()))
        first, last = unix(meta["created"]), unix(meta["updated"])
        sql.append("UPDATE repository SET created_unix=%d, updated_unix=%d WHERE %s;" % (first - 600, last + 120, where))
        rid = "(SELECT id FROM repository WHERE %s)" % where
        actor = "(SELECT id FROM \"user\" WHERE lower_name=%s)" % sql_str(meta["pushed_by"].lower())
        sql.append("UPDATE action SET created_unix=%d WHERE repo_id=%s AND op_type=1;" % (first - 600, rid))
        sql.append("UPDATE action SET created_unix=%d, act_user_id=%s WHERE repo_id=%s AND op_type<>1;" % (last + 120, actor, rid))
    sql += ["UPDATE org_user SET is_public=1;", "COMMIT;"]
    res = subprocess.run(["docker", "exec", "-i", "-u", "git", container, "sqlite3", "/data/gitea/gitea.db"],
                         input="\n".join(sql) + "\n", stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True)
    if res.returncode != 0:
        raise RuntimeError(res.stdout.strip()[-300:])


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--url", required=True)
    ap.add_argument("--container", required=True)
    ap.add_argument("--content", required=True)
    ap.add_argument("--state", required=True)
    args = ap.parse_args()
    admin = os.environ["GITEA_ADMIN_USER"]
    password = os.environ["GITEA_ADMIN_PASSWORD"]
    content, state = pathlib.Path(args.content), pathlib.Path(args.state)
    state.mkdir(parents=True, exist_ok=True)
    data = json.loads((content / "users.json").read_text(encoding="utf-8"))
    users, org = data["users"], data["org"]
    email = os.environ.get("GITEA_ADMIN_EMAIL") or "%s@%s" % (admin, users[0]["email"].split("@", 1)[1])

    version = wait_ready(args.url)
    log("Gitea %s is up" % version)
    if ensure_admin(args.container, admin, password, email):
        log("site admin '%s' created" % admin)
    api = Api(args.url, user=admin, password=password)
    api.token = ensure_token(api, state)
    log("%d user(s) created, %d total" % (ensure_users(api, users), len(users)))
    ensure_org(api, org, users)
    metas = ensure_repos(api, content, state, args.url, admin)
    marker = state / "gitea-backdated"
    if not marker.exists():
        try:
            backdate(args.container, users, org, metas, content, admin)
            marker.write_text("done\n")
            log("timestamps moved back to the recorded history")
        except Exception as exc:  # noqa: BLE001
            log("warning: could not back-date timestamps: %s" % exc)
    shutil.rmtree(str(state / "work"), ignore_errors=True)
    log("done: %d repositories, %d commits" % (len(metas), sum(m["commit_count"] for m in metas)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
