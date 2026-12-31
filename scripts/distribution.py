"""Publish verified snapshots, then separately promote exact release bytes to a feed."""
import argparse
import base64
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import urllib.request
import zipfile

from common import (HASH, RAW, REPO, ROOT, SHA, TAG, WEB, api, check_control, dump, match,
                    read, release_url, require, sha256)
from verify import required_files, summary, validate

BASE = f"repos/{REPO}"


def read_asset(asset, limit):
    """Public readback only. Never send credentials to asset or redirect URLs."""
    size = asset["size"]
    digest = match(HASH, (asset.get("digest") or "").removeprefix("sha256:"), "asset digest")
    url = asset["browser_download_url"]
    require(0 < size <= limit and url.startswith(WEB + "/releases/download/preview-"),
            "Unexpected release URL or file size")
    for delay in (2, 5, 10, 0):
        try:
            with urllib.request.urlopen(url, timeout=60) as response:
                content = response.read(size + 1)
            require(len(content) == size and hashlib.sha256(content).hexdigest() == digest,
                    f"GitHub asset mismatch: {asset['name']}")
            return content
        except OSError:
            if not delay:
                raise RuntimeError(f"Readback failed: {asset['name']}") from None
            time.sleep(delay)


def verify_release(tag, directory, expected=None):
    match(TAG, tag, "preview tag")
    release = api(f"{BASE}/releases/tags/{tag}")
    require(release["prerelease"] and not release["draft"] and release["tag_name"] == tag,
            "Select a published preview release")
    assets = {a["name"]: a for a in release["assets"]}
    data = json.loads(read_asset(assets["build.json"], 128 * 1024))
    plan = data["plan"]
    require(plan["tag"] == tag and set(assets) == required_files(plan), "Wrong release contents")
    # Build IDs and job names are validated before deriving any local path.
    for name, asset in assets.items():
        require(asset["browser_download_url"] == release_url(tag, name), "Wrong asset URL")
        if expected:
            require(asset["digest"] == "sha256:" + sha256(directory / name), "Uploaded bytes changed")
        (directory / name).write_bytes(read_asset(asset, 96 * 1024**2))
    return validate(directory, expected, shared=True, check_helper=bool(expected))


def report(text):
    print(text)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as out:
            out.write(text + "\n")


def publish(directory, plan):
    tag = plan["tag"]
    require(tag == f"preview-{os.environ['GITHUB_RUN_ID']}-{os.environ['GITHUB_RUN_ATTEMPT']}"
            and plan["controlSha"] == os.environ["GITHUB_SHA"]
            and plan["runNumber"] == int(os.environ["GITHUB_RUN_NUMBER"]), "Wrong workflow run")
    data = validate(directory, plan, shared=True)
    require(sha256(directory / "build.json") == os.environ["EXPECTED_MANIFEST"],
            "Different build metadata than the Windows job")
    label = "整包" if plan["mode"] == "host" else "ACR " + ", ".join(data["jobs"][:3])
    title = f"AEAssist {data['version']} · {label} · {plan['sourceSha'][:9]}"
    notes = summary(data, True)
    # Keep the release in draft until GitHub confirms every digest.
    subprocess.run(["gh", "release", "create", tag, "--repo", REPO, "--target", plan["controlSha"],
                    "--draft", "--prerelease", "--latest=false", "--title", title, "--notes-file", "-",
                    *[str(p) for p in sorted(directory.iterdir())]], input=notes, encoding="utf-8", check=True)
    drafts = api(f"{BASE}/releases?per_page=100")
    draft = next(r for r in drafts if r["tag_name"] == tag and r["draft"])
    uploaded = {a["name"]: a["digest"] for a in draft["assets"]}
    expected = {p.name: "sha256:" + sha256(p) for p in directory.iterdir()}
    require(uploaded == expected, "Draft upload failed validation; no feed was changed")
    api(f"{BASE}/releases/{draft['id']}", method="PATCH",
        payload={"draft": False, "prerelease": True, "make_latest": "false"})
    verify_release(tag, directory, plan)
    report(notes)


def check_origin(plan, directory):
    _, run, attempt = plan["tag"].split("-")
    r = api(f"{BASE}/actions/runs/{run}/attempts/{attempt}")
    require(r["event"] == "workflow_dispatch" and r["conclusion"] == "success"
            and r["path"].split("@")[0] == ".github/workflows/build-preview.yml"
            and r["head_branch"] == "main" and r["head_sha"] == plan["controlSha"]
            and r["run_number"] == plan["runNumber"] and r["run_attempt"] == int(attempt),
            "Only successful Build preview runs from main can be promoted")
    manifest = sha256(directory / "build.json")
    # The completed job's display name is independent of mutable Release assets.
    jobs = api(f"{BASE}/actions/runs/{run}/attempts/{attempt}/jobs")["jobs"]
    receipts = [j["name"][8:] for j in jobs if j["name"].startswith("Share / ")
                and j["conclusion"] == "success"]
    if receipts:
        require(receipts == [manifest], "Release differs from the original verified build")
        return
    # First-generation snapshots: compare against the original Actions archive.
    artifacts = api(f"{BASE}/actions/runs/{run}/artifacts")["artifacts"]
    available = [a for a in artifacts if not a["expired"] and a["name"] == plan["tag"]]
    require(len(available) == 1, "Original artifact unavailable. Run Build preview again.")
    artifact, = available
    require(0 < artifact["size_in_bytes"] < 120 * 1024**2, "Unusual artifact size")
    with tempfile.TemporaryDirectory() as temp:
        archive = Path(temp) / "original.zip"
        with archive.open("wb") as f:
            subprocess.run(["gh", "api", f"{BASE}/actions/artifacts/{int(artifact['id'])}/zip"],
                           check=True, stdout=f)
        require("sha256:" + sha256(archive) == artifact["digest"], "Invalid Actions artifact")
        with zipfile.ZipFile(archive) as z:
            require(z.getinfo("build.json").file_size <= 128 * 1024 and
                    hashlib.sha256(z.read("build.json")).hexdigest() == manifest,
                    "Release differs from the original artifact")


def feed_changes(current, data, directory):
    """Produce one complete commit. Reject the whole change if any selected job is stale."""
    index = deepcopy(current)
    require(index["schemaVersion"] == 1, "Unknown channel schema")
    plan = data["plan"]
    tag, version = plan["tag"], data["version"]
    order = [plan["runNumber"], int(tag.split("-")[-1])]
    result = {f"history/{tag}.json": dump(data)}
    host = plan["mode"] == "host"
    keys = ["host"] if host else [f"acr/{version}/{job}" for job in data["jobs"]]
    for key in keys:
        old = index["channels"].get(key)
        if old:
            require(order > old["order"], f"Stale or already published build: {key}")
            if host:
                require(tuple(map(int, version.split("."))) > tuple(map(int, old["version"].split("."))),
                        "Host downgrade blocked. For a rollback build a new revision or use a one-off link.")
        index["channels"][key] = {
            "tag": tag, "version": version, "sourceSha": plan["sourceSha"], "repo": plan["repo"],
            "order": order, "previous": old["tag"] if old else None}
        name = "pluginmaster.json" if host else "acr-" + key.split("/")[-1] + ".json"
        target = "host/pluginmaster.json" if host else key + ".json"
        result[target] = (directory / name).read_text(encoding="utf-8")
    result["index.json"] = dump(index)
    return result


def current_channels():
    refs = api(f"{BASE}/git/matching-refs/heads/channels")
    head = next((r["object"]["sha"] for r in refs if r["ref"] == "refs/heads/channels"), None)
    if not head:
        return None, {"schemaVersion": 1, "channels": {}}
    match(SHA, head, "channel commit")
    blob = api(f"{BASE}/contents/index.json?ref={head}")
    return head, json.loads(base64.b64decode(blob["content"]))


def advance(head, changes, tag):
    owner = api(BASE)["owner"]
    require(owner["login"] == "leahana" and owner["id"] == 53849184, "Unexpected preview owner")
    identity = {"name": "Annsheng", "email": f"{owner['id']}+{owner['login']}@users.noreply.github.com"}
    tree = {}
    if head:
        tree["base_tree"] = api(f"{BASE}/git/commits/{head}")["tree"]["sha"]
    else:
        changes["README.md"] = f"# AEAssist 预览订阅\n\n由 Promote preview 维护。[安装和还原]({WEB})\n"
        changes["LICENSE"] = (ROOT / "LICENSE").read_text(encoding="utf-8")
    tree["tree"] = [{"path": path, "mode": "100644", "type": "blob", "content": content}
                    for path, content in changes.items()]
    tree_id = api(f"{BASE}/git/trees", method="POST", payload=tree)["sha"]
    commit = api(f"{BASE}/git/commits", method="POST", payload={
        "tree": tree_id, "parents": [head] if head else [], "author": identity, "committer": identity,
        "message": f"chore(preview): 更新测试渠道至 {tag}\n\nRelease-Note-en: Promote {tag} to the test feed."})
    sha = commit["sha"]
    if head:
        # A concurrent writer advances the ref first => non-fast-forward and safe failure.
        api(f"{BASE}/git/refs/heads/channels", method="PATCH", payload={"sha": sha, "force": False})
    else:
        api(f"{BASE}/git/refs", method="POST", payload={"ref": "refs/heads/channels", "sha": sha})
    for path, text in changes.items():
        if path.endswith(".json"):
            blob = api(f"{BASE}/contents/{path}?ref={sha}")
            require(base64.b64decode(blob["content"]) == text.encode(), "Committed feed differs")
    return sha


def promote(tag, dry_run):
    with tempfile.TemporaryDirectory() as temp:
        directory = Path(temp)
        data = verify_release(tag, directory)
        check_origin(data["plan"], directory)
        head, current = current_channels()
        changes = feed_changes(current, data, directory)
        urls = [f"{RAW}/{k}" for k in changes if k.startswith(("host/", "acr/"))]
        summary = f"### {tag} · {data['version']}\n\n" + "\n\n".join(urls)
        if dry_run:
            report("仅预演，未写入渠道。\n\n" + summary)
        else:
            sha = advance(head, changes, tag)
            report(f"已核对 [channels 提交]({WEB}/commit/{sha})。\n\n" + summary)


def cleanup_preview():
    """Read-only inventory. Never remove a release or a tag."""
    _, index = current_channels()
    keep = set()
    for key, value in index["channels"].items():
        keep.update([value["tag"], value.get("previous")])
    releases = []
    page = 1
    while True:
        batch = api(f"{BASE}/releases?per_page=100&page={page}")
        releases.extend(batch)
        if len(batch) < 100:
            break
        page += 1
    # A retained ACR may target a separate preview host. Protect every such target.
    known = []
    for release in releases:
        if not release["prerelease"] or release["draft"]:
            continue
        tag = release["tag_name"]
        if not tag.startswith("preview-"):
            continue
        match(TAG, tag, "tag")
        metadata = next((a for a in release["assets"] if a["name"] == "build.json"), None)
        if metadata:
            p = json.loads(read_asset(metadata, 128 * 1024))["plan"]
            if p["target"]:
                keep.add(p["target"]["tag"])
            known.append(tag)
    print("仅供人工复核，不会删除。旧版、当前及上一版、已知宿主依赖均已排除。")
    for tag in known:
        if tag not in keep:
            print(tag)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("publish", "promote", "cleanup-preview"))
    parser.add_argument("--directory", type=Path)
    args = parser.parse_args()
    if args.action == "cleanup-preview":
        cleanup_preview()
    else:
        check_control()
        if args.action == "publish":
            publish(args.directory, json.loads(os.environ["BUILD_PLAN"]))
        else:
            promote(os.environ["PREVIEW_TAG"].strip(), os.environ.get("DRY_RUN") != "false")
