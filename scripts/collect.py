"""Count current public source snapshots. No builds, submodules or private archives."""
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import tarfile
import tempfile
import time
import tomllib
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, build_opener, HTTPRedirectHandler

CONFIG = tomllib.loads(Path("config.toml").read_text())
CACHE = Path(".cache")
CLOC_URL = "https://raw.githubusercontent.com/AlDanial/cloc/v2.06/cloc"
CHECKSUM = "ed9fbdd081a2ceb933ea490b3c1cfacc87d3898ae2650d0d6756439695a836c8"
RULES = sha256(Path(__file__).read_bytes() + Path("config.toml").read_bytes()).hexdigest()
IGNORE = set("Markdown JSON XML YAML Text SVG TOML XSD Properties INI ProGuard".split())
IGNORE.update(["MSBuild script", "Visual Studio Solution", "C# Designer"])
NORMALIZE = {"C/C++ Header": "C++", "Bourne Shell": "Shell", "Arduino Sketch": "Arduino"}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def fetch(url, api=False):
    req = Request(url, headers={"User-Agent": "hjo12-profile"})
    if api and os.getenv("GITHUB_TOKEN"):
        req.add_unredirected_header("Authorization", "Bearer " + os.environ["GITHUB_TOKEN"])
    for attempt in range(4):
        try:
            with build_opener(NoRedirect()).open(req, timeout=90) as response:
                data = response.read(150_000_001)
                if len(data) > 150_000_000:
                    raise ValueError("Download limit exceeded")
                return data
        except (URLError, TimeoutError, ConnectionError) as exc:
            if attempt == 3 or (isinstance(exc, HTTPError) and exc.code < 500
                                and exc.code not in (429, 408)):
                raise
            time.sleep(2 ** (attempt + 1))


def api(path):
    return json.loads(fetch("https://api.github.com/" + path, api=True))


def discover():
    seen = set()
    owners = [("users", CONFIG["user"], "owner")]
    owners.extend(("orgs", org, "public") for org in CONFIG["organizations"])
    for kind, owner, scope in owners:
        page = 1
        found = 0
        while True:
            batch = api(f"{kind}/{owner}/repos?type={scope}&per_page=100&page={page}")
            for repo in batch:
                name = repo["full_name"]
                if (repo["private"] or repo["visibility"] != "public" or repo["fork"]
                        or name in CONFIG["exclude"] or repo["id"] in seen):
                    continue
                if (not re.fullmatch(r"[\w.-]+/[\w.-]+", name)
                        or name.split("/")[0].lower() != owner.lower()):
                    raise ValueError("Unexpected owner")
                seen.add(repo["id"])
                if repo["disabled"]:
                    raise ValueError(f"Disabled repository: {name}")
                branch = quote(repo["default_branch"], safe="")
                try:
                    sha = api(f"repos/{name}/commits/{branch}")["sha"]
                except HTTPError as error:
                    if error.code == 409 and not repo["size"]:
                        continue
                    raise
                if not re.fullmatch("[a-f0-9]{40}", sha):
                    raise ValueError("Bad commit ID")
                found += 1
                yield str(repo["id"]), name, sha
            if len(batch) < 100:
                break
            page += 1
        if not found:
            raise ValueError(f"Empty inventory for {owner}")


def excluded(path):
    if set(path.parts[:-1]) & set(CONFIG["exclude_directories"]):
        return True
    if re.search(r"\.min\.(js|css)$|\.g\.cs$|\.generated\.|\.designer\.cs$|\.lock$", path.name):
        return True
    return "assets" in path.parts and path.name in {"viewer.js", "audio.js"}


def unpack(data, sha, dest):
    from io import BytesIO
    total = 0
    with tarfile.open(fileobj=BytesIO(data), mode="r:gz") as archive:
        if archive.pax_headers.get("comment") != sha:
            raise ValueError("Archive commit mismatch")
        for i, member in enumerate(archive):
            path = PurePosixPath(member.name)
            total += member.size
            if path.is_absolute() or ".." in path.parts or i >= 100000 or total > 700_000_000:
                raise ValueError("Unsafe archive or extraction limit exceeded")
            if not member.isfile() or excluded(PurePosixPath(member.name.lower())):
                continue
            archive.extract(member, dest, filter="data")


def count(root, tool):
    proc = subprocess.run(["perl", str(tool.resolve()), "--json", "--by-file", "--quiet",
                           "--skip-uniqueness", "--timeout=0", "."], cwd=root,
                          env={"PATH": os.defpath, "LC_ALL": "C.UTF-8"},
                          check=True, capture_output=True, text=True, timeout=360)
    if proc.stderr.strip():
        raise RuntimeError(proc.stderr[:500])
    records = json.loads(proc.stdout)
    counts = Counter()
    for path, entry in records.items():
        lang = entry.get("language")
        if not lang or lang in IGNORE or not entry["code"]:
            continue
        lang = NORMALIZE.get(lang, lang)
        if lang == "Gradle" and path.endswith(".kts"):
            lang = "Kotlin"
        counts[lang] += entry["code"]
    return dict(counts)


def main():
    CACHE.mkdir(exist_ok=True)
    cloc = CACHE / "cloc"
    if not cloc.exists():
        cloc.write_bytes(fetch(CLOC_URL))
    if sha256(cloc.read_bytes()).hexdigest() != CHECKSUM:
        raise ValueError("cloc checksum mismatch")
    cache_file = CACHE / "counts.json"
    cache = json.loads(cache_file.read_text()) if cache_file.exists() else {}
    updated = {}
    totals = Counter()
    repos = 0
    for rid, name, sha in discover():
        key = f"{rid}:{sha}:{RULES}"
        print(name, sha[:9], "cache" if key in cache else "scan", flush=True)
        if key not in cache:
            with tempfile.TemporaryDirectory() as tmp:
                unpack(fetch(f"https://codeload.github.com/{name}/tar.gz/{sha}"), sha, tmp)
                cache[key] = count(tmp, cloc)
        updated[key] = cache[key]
        totals.update(cache[key])
        repos += bool(cache[key])
    report = {"repos": repos, "counts": dict(totals)}
    print(report)
    cache_file.write_text(json.dumps(updated, sort_keys=True))
    Path(".cache/summary.json").write_text(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
