#!/usr/bin/env python3
"""Detect profile EQUIPMENT from recently pushed public projects."""
import json, os, re, urllib.error, urllib.request
from datetime import datetime, timedelta, timezone

STALE_DAYS = 90
MAX_TOOLS = 18
ICON_CDN = "https://cdn.jsdelivr.net/npm/simple-icons@v15/icons/{slug}.svg"

# Display order for the card. Unknown tools append alphabetically.
CATALOG_ORDER = [
    "swift", "xcode", "typescript", "javascript", "react", "nextdotjs",
    "astro", "vite", "tailwindcss", "nodedotjs", "fastify", "express",
    "python", "fastapi", "django", "flask", "textual", "latex", "rust",
    "go", "cplusplus", "sqlite", "postgresql", "mongodb", "redis",
    "prisma", "docker", "kubernetes", "vercel", "claude", "openai",
    "electron", "tauri", "graphql", "supabase", "firebase",
]

LANG_TOOLS = {
    "Swift": ("swift", "Swift"),
    "TypeScript": ("typescript", "TS"),
    "JavaScript": ("javascript", "JS"),
    "Python": ("python", "Python"),
    "TeX": ("latex", "LaTeX"),
    "Rust": ("rust", "Rust"),
    "Go": ("go", "Go"),
    "C++": ("cplusplus", "C++"),
}

PACKAGE_TOOLS = {
    "react": ("react", "React"),
    "react-dom": ("react", "React"),
    "next": ("nextdotjs", "Next.js"),
    "astro": ("astro", "Astro"),
    "vite": ("vite", "Vite"),
    "tailwindcss": ("tailwindcss", "Tailwind"),
    "@tailwindcss/postcss": ("tailwindcss", "Tailwind"),
    "fastify": ("fastify", "Fastify"),
    "express": ("express", "Express"),
    "electron": ("electron", "Electron"),
    "@tauri-apps/api": ("tauri", "Tauri"),
    "typescript": ("typescript", "TS"),
    "@anthropic-ai/sdk": ("claude", "Claude"),
    "openai": ("openai", "OpenAI"),
    "fastapi": ("fastapi", "FastAPI"),
    "django": ("django", "Django"),
    "flask": ("flask", "Flask"),
    "textual": ("textual", "Textual"),
    "prisma": ("prisma", "Prisma"),
    "@prisma/client": ("prisma", "Prisma"),
    "pg": ("postgresql", "Postgres"),
    "postgres": ("postgresql", "Postgres"),
    "mongodb": ("mongodb", "MongoDB"),
    "redis": ("redis", "Redis"),
    "sqlite3": ("sqlite", "SQLite"),
    "better-sqlite3": ("sqlite", "SQLite"),
    "graphql": ("graphql", "GraphQL"),
    "@supabase/supabase-js": ("supabase", "Supabase"),
    "firebase": ("firebase", "Firebase"),
    "docker": ("docker", "Docker"),
}

TEXT_MARKERS = [
    (re.compile(r"\bfrom ['\"]react['\"]|require\(['\"]react['\"]\)"), ("react", "React")),
    (re.compile(r"\bfastify\b"), ("fastify", "Fastify")),
    (re.compile(r"\btextual\b"), ("textual", "Textual")),
    (re.compile(r"@anthropic-ai/sdk|\bclaude\b", re.I), ("claude", "Claude")),
    (re.compile(r"\bnode:sqlite\b|\bsqlite3\b"), ("sqlite", "SQLite")),
    (re.compile(r"\bmlx(?:-audio|_audio)?\b"), ("mlx", "MLX")),
]

MANIFEST_NAMES = {
    "package.json", "requirements.txt", "requirements.lock", "pyproject.toml",
    "Package.swift", "project.yml", "Dockerfile", "docker-compose.yml",
    "docker-compose.yaml", "vercel.json", "astro.config.mjs", "astro.config.js",
    "astro.config.ts", "next.config.ts", "next.config.js", "next.config.mjs",
    "vite.config.ts", "vite.config.js", "vite.config.mjs",
}


def _headers(token):
    h = {"User-Agent": "profile-renderer", "Accept": "application/vnd.github+json"}
    if token:
        h["Authorization"] = f"bearer {token}"
    return h


def _get_json(url, token):
    req = urllib.request.Request(url, headers=_headers(token))
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def _get_text(url, token):
    headers = _headers(token)
    headers["Accept"] = "application/vnd.github.raw"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")


def load_previous_metrics(user):
    path = os.environ.get("PREVIOUS_METRICS")
    if path and os.path.exists(path):
        with open(path) as f:
            return json.load(f)
    url = os.environ.get(
        "PREVIOUS_METRICS_URL",
        f"https://raw.githubusercontent.com/{user}/{user}/scene/metrics.json",
    )
    try:
        with urllib.request.urlopen(url, timeout=20) as r:
            return json.load(r)
    except Exception:
        return {}


def _add(found, tool, seen):
    if not tool:
        return
    slug, label = tool
    prev = found.get(slug)
    if not prev or seen > prev["last_seen"]:
        found[slug] = {"slug": slug, "label": label, "last_seen": seen}


def tools_from_package_json(text):
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return {("nodedotjs", "Node.js")}
    found = {("nodedotjs", "Node.js")}
    deps = {}
    for key in ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies"):
        deps.update(data.get(key) or {})
    for name in deps:
        tool = PACKAGE_TOOLS.get(name)
        if tool:
            found.add(tool)
    if data.get("engines", {}).get("node"):
        found.add(("nodedotjs", "Node.js"))
    return found


def tools_from_requirements(text):
    found = set()
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        name = re.split(r"[<>=!~\[]", line, 1)[0].strip().lower()
        tool = PACKAGE_TOOLS.get(name)
        if tool:
            found.add(tool)
        if name in {"mlx", "mlx-audio"}:
            found.add(("mlx", "MLX"))
    return found


def tools_from_text(text):
    found = set()
    for pattern, tool in TEXT_MARKERS:
        if pattern.search(text):
            found.add(tool)
    return found


def tools_from_tree(paths):
    found = set()
    joined = "\n".join(paths)
    if any(p.endswith(".xcodeproj") or p.endswith(".xcodeproj/project.pbxproj")
           or p == "project.yml" or p.endswith("/project.yml") for p in paths):
        found.add(("xcode", "Xcode"))
    if any(p.endswith(".tex") for p in paths):
        found.add(("latex", "LaTeX"))
    if any(os.path.basename(p) in {"Dockerfile", "docker-compose.yml", "docker-compose.yaml"}
           or p.endswith("/Dockerfile") for p in paths):
        found.add(("docker", "Docker"))
    if any(os.path.basename(p) == "vercel.json" for p in paths):
        found.add(("vercel", "Vercel"))
    if any(os.path.basename(p) == "package.json" for p in paths):
        found.add(("nodedotjs", "Node.js"))
    if any(os.path.basename(p) in {"requirements.txt", "requirements.lock", "pyproject.toml"}
           for p in paths):
        found.add(("python", "Python"))
    if any(os.path.basename(p) == "Package.swift" for p in paths):
        found.add(("swift", "Swift"))
    if any(os.path.basename(p).startswith("next.config.") for p in paths):
        found.add(("nextdotjs", "Next.js"))
    if any(os.path.basename(p).startswith("vite.config.") for p in paths):
        found.add(("vite", "Vite"))
    if any(os.path.basename(p).startswith("astro.config.") for p in paths):
        found.add(("astro", "Astro"))
    return found


def _wanted_manifest(path):
    base = os.path.basename(path)
    if base in MANIFEST_NAMES:
        return True
    if path.endswith(".txt") and "requirements" in base:
        return True
    return False


def detect_repo_tools(user, token, repo):
    """Return {(slug, label), ...} for one public repo."""
    found = set()
    seen_langs = []
    primary = (repo.get("primaryLanguage") or {}).get("name")
    if primary:
        seen_langs.append(primary)
    for edge in ((repo.get("languages") or {}).get("edges") or []):
        name = ((edge.get("node") or {}).get("name"))
        if name:
            seen_langs.append(name)
    for name in seen_langs:
        tool = LANG_TOOLS.get(name)
        if tool:
            found.add(tool)

    homepage = repo.get("homepageUrl") or ""
    if "vercel.app" in homepage:
        found.add(("vercel", "Vercel"))

    branch = ((repo.get("defaultBranchRef") or {}).get("name")) or "main"
    name = repo["name"]
    try:
        tree = _get_json(
            f"https://api.github.com/repos/{user}/{name}/git/trees/{branch}?recursive=1",
            token,
        )
    except Exception:
        return found

    paths = [n["path"] for n in tree.get("tree") or [] if n.get("type") == "blob" or n.get("path", "").endswith(".xcodeproj")]
    # Trees mark directories as type=tree; keep those too for .xcodeproj folders.
    paths += [n["path"] for n in tree.get("tree") or [] if n.get("type") == "tree"]
    found |= tools_from_tree(paths)

    manifests = [p for p in paths if _wanted_manifest(p)]
    # Cap fetches so one huge monorepo cannot stall the profile job.
    for path in manifests[:12]:
        try:
            text = _get_text(
                f"https://api.github.com/repos/{user}/{name}/contents/{path}?ref={branch}",
                token,
            )
        except Exception:
            continue
        base = os.path.basename(path)
        if base == "package.json":
            found |= tools_from_package_json(text)
        elif base in {"requirements.txt", "requirements.lock", "pyproject.toml"} or (
            base.startswith("requirements") and base.endswith(".txt")
        ):
            found |= tools_from_requirements(text)
            found |= tools_from_text(text)
        else:
            found |= tools_from_text(text)
    return found


def active_source_repos(user, repos, today, stale_days=STALE_DAYS):
    cutoff = (today - timedelta(days=stale_days)).isoformat()
    out = []
    for repo in repos:
        name = repo.get("name") or ""
        if name.lower() == user.lower() or repo.get("isFork"):
            continue
        pushed = (repo.get("pushedAt") or "")[:10]
        if pushed and pushed >= cutoff:
            out.append(repo)
    return out


def fetch_icon(slug, cache):
    if slug in cache:
        return cache[slug]
    url = ICON_CDN.format(slug=slug)
    try:
        with urllib.request.urlopen(url, timeout=20) as r:
            svg = r.read().decode("utf-8", "replace")
        match = re.search(r'\sd="([^"]+)"', svg)
        cache[slug] = match.group(1) if match else None
    except Exception:
        cache[slug] = None
    return cache[slug]


def merge_equipment(detected, previous, today, stale_days=STALE_DAYS, limit=MAX_TOOLS):
    cutoff = (today - timedelta(days=stale_days)).isoformat()
    merged = {}
    for item in previous or []:
        slug = item.get("slug")
        if slug and (item.get("last_seen") or "") >= cutoff:
            merged[slug] = {
                "slug": slug,
                "label": item.get("label") or slug,
                "last_seen": item.get("last_seen"),
                "icon": item.get("icon"),
            }
    for item in detected:
        slug = item["slug"]
        prev = merged.get(slug) or {}
        last_seen = max(item.get("last_seen") or "", prev.get("last_seen") or "")
        merged[slug] = {
            "slug": slug,
            "label": item.get("label") or prev.get("label") or slug,
            "last_seen": last_seen,
            "icon": item.get("icon") or prev.get("icon"),
        }
    kept = [item for item in merged.values() if (item.get("last_seen") or "") >= cutoff]
    rank = {slug: i for i, slug in enumerate(CATALOG_ORDER)}
    kept.sort(key=lambda item: (rank.get(item["slug"], 1000), item["label"].lower()))
    return kept[:limit]


def collect_equipment(user, token, repos, previous=None, today=None):
    today = today or datetime.now(timezone.utc).date()
    detected = {}
    for repo in active_source_repos(user, repos, today):
        seen = (repo.get("pushedAt") or "")[:10] or today.isoformat()
        for tool in detect_repo_tools(user, token, repo):
            _add(detected, tool, seen)

    icon_cache = {}
    detected_list = []
    skipped = []
    for item in detected.values():
        icon = fetch_icon(item["slug"], icon_cache)
        if not icon:
            skipped.append(item["slug"])
            continue
        detected_list.append({**item, "icon": icon})

    merged = merge_equipment(detected_list, previous or [], today)
    # Refresh icons for carried-forward tools if the cache omitted them.
    ready = []
    for item in merged:
        icon = item.get("icon") or fetch_icon(item["slug"], icon_cache)
        if not icon:
            skipped.append(item["slug"])
            continue
        ready.append({**item, "icon": icon})
    if skipped:
        print("equipment skipped (no icon):", ", ".join(sorted(set(skipped))))
    return ready
