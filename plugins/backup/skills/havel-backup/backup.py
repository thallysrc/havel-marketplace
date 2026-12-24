#!/usr/bin/env python3
import hashlib, json, os, platform, re, shutil, subprocess, sys
from pathlib import Path

HOME = Path.home()
BOTS = HOME / ".havel/bots"
SKILLS = HOME / ".claude/skills"
KEEP = HOME / ".havel/backup"
COPY, STATE, SETTINGS = KEEP / "copy", KEEP / "state.json", KEEP / "settings.json"
MAX_BYTES = 2_000_000
HOME_MARK = "{{HOME}}"
GIT_LOGIN = ["-c", "credential.helper=", "-c", "credential.helper=!gh auth git-credential"]

def havel_folder():
    if platform.system() == "Darwin":
        return HOME / "Library/Application Support/io.havel.app"
    if platform.system() == "Windows":
        return Path(os.environ["APPDATA"]) / "io.havel.app"
    return Path(os.environ.get("XDG_CONFIG_HOME", HOME / ".config")) / "io.havel.app"

HAVEL = havel_folder()
BOT_LIST, ROUTINES, WORKFLOWS = HAVEL / "workspaces.json", HAVEL / "routines.json", HAVEL / "automations"

SECRETS = re.compile(
    r"sk-[A-Za-z0-9_-]{20,}|gsk_[A-Za-z0-9]{20,}|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_\w{30,}|glpat-[\w-]{18,}|xox[abeoprs]-[\w-]{10,}"
    r"|AKIA[0-9A-Z]{16}|AIza[\w-]{30,}|eyJ[\w-]{15,}\.eyJ[\w-]{15,}|-----BEGIN [A-Z ]*PRIVATE KEY"
    r"|(?i:\bbearer\s+[\w.~+/-]{16,})|(?i:[\w-]*(?:secret|token|passw(?:or)?d|senha|api[_-]?key)[\w-]*[\"']?\s*[:=]\s*[\"']?[\w./+-]{12,})"
)

class Stopped(Exception):
    pass

def command(words, where=None):
    try:
        return subprocess.run(words, cwd=where, capture_output=True, text=True, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    except FileNotFoundError:
        raise Stopped(f"{words[0]} is not installed on this computer") from None

def git(*args, where=COPY, strict=True):
    r = command(["git", *GIT_LOGIN, *args], where)
    if strict and r.returncode:
        raise Stopped(f"git {args[0]} failed: {(r.stderr or r.stdout).strip()[-300:]}")
    return r

def read(p, fallback=None):
    return json.loads(p.read_text("utf-8")) if p.is_file() else fallback

def write(p, data):
    p.parent.mkdir(parents=True, exist_ok=True)
    fresh = p.with_name(p.name + ".backup-new")
    fresh.write_bytes(data if isinstance(data, bytes) else as_bytes(data))
    os.replace(fresh, p)

def as_bytes(v):
    return (json.dumps(v, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()

def without_home(v):
    return json.loads(json.dumps(v, ensure_ascii=False).replace(json.dumps(str(HOME))[1:-1], HOME_MARK))

def with_home(v):
    return json.loads(json.dumps(v, ensure_ascii=False).replace(HOME_MARK, json.dumps(str(HOME))[1:-1]))

def files_in(root, patterns=("**/*",)):
    found = {}
    for pattern in patterns:
        for p in root.glob(pattern):
            parts = p.relative_to(root).parts
            if p.is_file() and not p.is_symlink() and p.stat().st_size <= MAX_BYTES and not {".git", "node_modules", "__pycache__"} & set(parts):
                found["/".join(parts)] = p.read_bytes()
    return found

BOT_FILES = ("*.md", ".claude/skills/**/*", ".claude/rules/**/*", ".claude/agents/**/*", ".claude/commands/**/*", ".havel/learned.json")

def here():
    items = {}
    routines = (read(ROUTINES) or {}).get("routines", [])
    for bot in (read(BOT_LIST) or {}).get("workspaces", []):
        root = Path(bot["root"])
        if bot.get("kind") != "bot" or root.parent != BOTS or not root.is_dir():
            continue
        item = files_in(root, BOT_FILES)
        item["bot.json"] = as_bytes(without_home({k: v for k, v in bot.items() if k != "activeThreadId"}))
        own = [{k: v for k, v in r.items() if k not in ("paused", "lastRun")} for r in routines if r.get("botId") == bot["root"]]
        if own:
            item["routines.json"] = as_bytes(without_home(own))
        items[f"bots/{root.name}"] = item
    for p in sorted(WORKFLOWS.glob("*.json")):
        flow = read(p)
        if "graph" in flow:
            items[f"workflows/{p.stem}"] = {"workflow.json": as_bytes(without_home({k: v for k, v in flow.items() if k != "paused"}))}
    for p in sorted(SKILLS.glob("*/SKILL.md")):
        if not p.parent.is_symlink():
            items[f"skills/{p.parent.name}"] = files_in(p.parent)
    return items

def in_backup():
    items = {}
    for kind in ("bots", "workflows", "skills"):
        for p in sorted((COPY / kind).glob("*")):
            if p.is_dir() and (kind != "bots" or (p / "bot.json").is_file()):
                items[f"{kind}/{p.name}"] = files_in(p)
    return items

def digest(item):
    total = hashlib.sha256()
    for name in sorted(item):
        total.update(name.encode() + b"\0" + hashlib.sha256(item[name]).digest())
    return total.hexdigest()

def secrets_in(item):
    return [f"{name} line {n}" for name, data in item.items() for n, line in enumerate(data.decode("utf-8", "ignore").splitlines(), 1) if SECRETS.search(line)]

def bring(key, item):
    kind, name = key.split("/", 1)
    if kind == "skills":
        for rel, data in item.items():
            write(SKILLS / name / rel, data)
    elif kind == "workflows":
        target = WORKFLOWS / f"{name}.json"
        flow = with_home(json.loads(item["workflow.json"]))
        write(target, {**flow, "paused": (read(target) or {}).get("paused", True)})
    else:
        root = BOTS / name
        for rel, data in item.items():
            if rel not in ("bot.json", "routines.json"):
                write(root / rel, data)
        doc = read(BOT_LIST) or {"version": 1, "workspaces": []}
        bot = {**with_home(json.loads(item["bot.json"])), "root": str(root)}
        current = next((b for b in doc["workspaces"] if b.get("root") == str(root)), None)
        if current is None:
            doc["workspaces"].append(bot)
        else:
            current.update(bot)
        write(BOT_LIST, doc)
        if "routines.json" in item:
            doc = read(ROUTINES) or {"version": 1, "routines": []}
            for r in with_home(json.loads(item["routines.json"])):
                current = next((x for x in doc["routines"] if x["id"] == r["id"]), None)
                if current is None:
                    doc["routines"].append({**r, "botId": str(root), "paused": True, "lastRun": None})
                else:
                    current.update({**r, "botId": str(root)})
            write(ROUTINES, doc)

def check_private(repo):
    r = command(["gh", "repo", "view", repo, "--json", "visibility", "-q", ".visibility"])
    if r.returncode:
        raise Stopped(f"could not confirm that {repo} exists and is private. Sign in to GitHub with: gh auth login")
    if r.stdout.strip() != "PRIVATE":
        raise Stopped(f"{repo} is NOT private. Nothing was sent.")

def choose(repo, create):
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
        raise Stopped("write the repository as owner/name")
    if create:
        r = command(["gh", "repo", "create", repo, "--private"])
        if r.returncode:
            raise Stopped(f"could not create {repo}: {(r.stderr or r.stdout).strip()[-300:]}")
    check_private(repo)
    if (read(SETTINGS) or {}).get("repo") != repo:
        shutil.rmtree(COPY, ignore_errors=True)
        STATE.unlink(missing_ok=True)
    write(SETTINGS, {"repo": repo})
    print(f"REPOSITORY        {repo} is private and is now the backup")

def prepare():
    repo = (read(SETTINGS) or {}).get("repo")
    if repo is None:
        raise Stopped("no backup repository chosen yet. Ask the person which private repository to use")
    check_private(repo)
    KEEP.mkdir(parents=True, exist_ok=True)
    if not (COPY / ".git").is_dir():
        shutil.rmtree(COPY, ignore_errors=True)
        git("clone", "-q", f"https://github.com/{repo}.git", str(COPY), where=KEEP)
    git("fetch", "-q", "origin")
    if git("rev-parse", "-q", "--verify", "origin/main", strict=False).returncode == 0:
        git("checkout", "-q", "-B", "main", "origin/main")
        git("reset", "-q", "--hard", "origin/main")
        git("clean", "-qfd")

def run(mode, keep_local):
    prepare()
    state, local, saved, report = read(STATE) or {}, here(), in_backup(), []
    outgoing = []
    for key, item in local.items():
        now, before, stored = digest(item), state.get(key), saved.get(key)
        if stored is not None and digest(stored) == now:
            state[key] = now
            continue
        if stored is not None and key not in keep_local:
            if before == now:
                bring(key, stored)
                state[key] = digest(here()[key])
                report.append(f"UPDATED HERE      {key} (it changed on another computer)")
                continue
            if before is None:
                report.append(f"DIFFERENT         {key} is already in the backup with other content. Neither was touched.")
                continue
            if before != digest(stored):
                report.append(f"CHANGED IN BOTH   {key}. This computer's version was kept; the other is in the GitHub history.")
        found = secrets_in(item)
        if found:
            report.append(f"NOT SENT          {key}: it seems to hold a password or key in {', '.join(found[:5])}")
            continue
        shutil.rmtree(COPY / key, ignore_errors=True)
        for rel, data in item.items():
            write(COPY / key / rel, data)
        state[key] = now
        outgoing.append(key)
    for key, item in saved.items():
        if key in local:
            continue
        if mode == "restore":
            bring(key, item)
            state[key] = digest(here()[key])
            report.append(f"RESTORED          {key}")
        elif key in state:
            report.append(f"DELETED HERE      {key} is still in the backup")
        else:
            report.append(f"ONLY IN BACKUP    {key}")
    if outgoing:
        git("add", "-A")
        if git("diff", "--cached", "--quiet", strict=False).returncode:
            git("-c", "user.name=Havel backup", "-c", "user.email=backup@havel.invalid", "commit", "-qm", f"backup from {platform.node()}: {', '.join(outgoing)}"[:200])
            git("push", "-q", "origin", "HEAD:main")
        report += [f"SAVED             {c}" for c in outgoing]
    write(STATE, state)
    print("\n".join(report) if report else "ALL UP TO DATE")

USAGE = "usage: backup.py repository owner/name [--create] | save [--keep-local bots/name ...] | restore"

if __name__ == "__main__":
    mode, *rest = sys.argv[1:] or [""]
    try:
        if mode == "repository" and rest:
            choose(rest[0], "--create" in rest)
        elif mode in ("save", "restore"):
            run(mode, set(rest) - {"--keep-local"})
        else:
            sys.exit(USAGE)
    except Stopped as why:
        sys.exit(f"STOPPED           {why}")
