"""Resolve inputs before any source code runs; send immutable checkout IDs to the build."""
import json
import os
import re
from pathlib import Path

from common import (HASH, REPO, SHA, SOURCES, TAG, UPSTREAM, VERSION, api, check_control,
                    jobs_for, match, require, safe_notes, source_commit)


def target_host(value):
    """An independent ACR is compiled against an actual, downloadable host."""
    if value == "latest":
        release = api(f"repos/{UPSTREAM}/releases/latest")
    elif value.startswith("preview-"):
        tag = match(TAG, value, "preview tag")
        release = api(f"repos/{REPO}/releases/tags/{tag}")
        require(release["prerelease"] and not release["draft"], "Not a shared preview")
    else:
        version = value.removeprefix("v")
        if re.fullmatch(VERSION + r"\.0", version):
            version = version[:-2]
        match(VERSION, version, "official tag or preview tag")
        release = api(f"repos/{UPSTREAM}/releases/tags/v{version}")

    tag = release["tag_name"]
    assets = {a["name"]: a for a in release["assets"]}
    require("AEAssist4.zip" in assets, "Target release has no AEAssist4.zip")
    asset = assets["AEAssist4.zip"]
    digest = match(HASH, (asset["digest"] or "").removeprefix("sha256:"), "host SHA-256")
    if tag.startswith("preview-"):
        # The release tag belongs to this control repository, not to the tested source.
        from distribution import read_asset
        metadata = json.loads(read_asset(assets["build.json"], 128 * 1024))
        info = metadata["plan"]
        require(info["tag"] == tag and info["mode"] == "host"
                and info["repo"] in SOURCES.values()
                and metadata["files"]["AEAssist4.zip"]["sha256"] == digest, "Invalid target metadata")
        repo, sha, version = info["repo"], info["sourceSha"], metadata["version"]
        asset_repo = REPO
    else:
        repo = asset_repo = UPSTREAM
        version = match("v" + VERSION, tag, "official release")[1:] + ".0"
        sha = source_commit(repo, tag)
    match(SHA, sha, "target commit")
    match(VERSION + r"\.[0-9]{1,5}", version, "target host version")
    return {"repo": repo, "sha": sha, "version": version, "tag": tag, "assetRepo": asset_repo,
            "sha256": digest, "size": asset["size"]}


def resolve(env):
    notes = safe_notes(env["NOTES"])
    source, ref = env["SOURCE"], env["SOURCE_REF"].strip() or "main"
    require(source in SOURCES, "Unknown source")
    mode = match("acr|host", env["MODE"], "mode")
    repo = SOURCES[source]
    if ref == "latest":
        require(repo == UPSTREAM, "Select upstream to build its latest official tag")
        ref = match("v" + VERSION, api(f"repos/{repo}/releases/latest")["tag_name"], "latest tag")
    jobs = jobs_for(env["JOBS"]) if mode == "acr" else []
    target = target_host(env["TARGET"].strip() or "latest") if jobs else None
    run_id, attempt = int(env["GITHUB_RUN_ID"]), int(env["GITHUB_RUN_ATTEMPT"])
    return {"repo": repo, "ref": ref, "sourceSha": source_commit(repo, ref),
            "controlSha": match(SHA, env["GITHUB_SHA"], "control SHA"),
            "mode": mode, "jobs": jobs, "target": target, "notes": notes,
            "tag": f"preview-{run_id}-{attempt}", "runNumber": int(env["GITHUB_RUN_NUMBER"]),
            "share": env["SHARE"] == "true"}


if __name__ == "__main__":
    check_control()
    plan = resolve(os.environ)
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as output:
        print("plan=" + json.dumps(plan, ensure_ascii=True, separators=(",", ":")), file=output)
    print(f"{plan['repo']} @ {plan['sourceSha']} · {plan['mode']} · {plan['tag']}")
    if plan["target"]:
        print("ACR host:", plan["target"]["tag"], plan["target"]["sha"])
