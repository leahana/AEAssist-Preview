"""Validate immutable build metadata and package layout without running downloaded code."""
import argparse
import json
import os
import re
import subprocess
import tempfile
import zipfile
from pathlib import Path

from common import (DALAMUD, DALAMUD_HASH, HASH, JOB, ROOT, SHA, SOURCES, TAG, VERSION, WEB,
                    file_info, host_version, match, read, release_url, require, safe_notes, sha256)
from packages import HOST_ZIP, acr_info, host_entry


def required_files(plan):
    files = {"build.json", "SHA256SUMS.txt", "LICENSE"}
    if plan["mode"] == "host":
        return files | {HOST_ZIP} | ({"pluginmaster.json"} if plan["share"] else set())
    files.add("Install-AcrPreview.ps1")
    for job in plan["jobs"]:
        match(JOB, job, "job")
        files.update([job + ".zip", f"acr-{job}.json"])
    return files


def assembly_version(archive):
    # AssemblyName reads the PE header. Never load or run source DLLs here.
    with tempfile.TemporaryDirectory() as temp:
        dll = Path(temp) / "host.dll"
        with zipfile.ZipFile(archive) as z:
            dll.write_bytes(z.read("AEAssist4.dll"))
        return subprocess.check_output(
            ["pwsh", "-NoProfile", "-NonInteractive", "-Command",
             "[Reflection.AssemblyName]::GetAssemblyName($env:PREVIEW_DLL).Version.ToString()"],
            env={**os.environ, "PREVIEW_DLL": str(dll)}, encoding="utf-8").strip()


def validate(directory, expected=None, *, shared=False, check_helper=True):
    data = read(directory / "build.json")
    plan = data["plan"]
    require(data["schemaVersion"] == 1 and (expected is None or plan == expected),
            "Build does not match resolved inputs")
    require(plan["repo"] in SOURCES.values() and plan["mode"] in ("host", "acr"), "Bad source or mode")
    match(SHA, plan["sourceSha"], "source commit")
    match(SHA, plan["controlSha"], "controller commit")
    safe_notes(plan["notes"])
    match(VERSION, data["base"], "base")
    match(VERSION + r"\.\d{1,5}", data["version"], "version")
    require(type(plan["runNumber"]) is int and plan["runNumber"] > 0, "Invalid sequence number")
    if shared:
        require(plan["share"] is True, "Build-only artifacts cannot be shared")
        match(TAG, plan["tag"], "release tag")
        require(data["dalamud"]["source"] == DALAMUD and
                data["dalamud"]["fingerprint"] == DALAMUD_HASH, "Unexpected SDK")
    else:
        match(r"(?:preview|local)-\d+-\d+", plan["tag"], "build tag")
    names = required_files(plan)
    require({f.name for f in directory.iterdir()} == names and
            all(f.is_file() and not f.is_symlink() for f in directory.iterdir()), "Unexpected files")
    hashes = {name: file_info(directory / name) for name in names - {"SHA256SUMS.txt"}}
    require(data["files"] == {k: v for k, v in hashes.items() if k != "build.json"},
            "Build hashes do not match")
    checksums = {f"{info['sha256']}  {name}" for name, info in hashes.items()}
    lines = (directory / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines()
    require(len(lines) == len(checksums) and set(lines) == checksums, "Checksum list mismatch")
    jobs, smoke = data["jobs"], data["runtime"]
    require(0 < len(jobs) <= 48 and sorted(set(jobs)) == jobs and
            all(re.fullmatch(JOB, name, re.ASCII) for name in jobs), "Invalid job list")
    require(sorted(smoke["jobs"]) == jobs and smoke["mode"] == plan["mode"]
            and smoke["hostVersion"] == data["version"] and smoke["rotations"] >= len(jobs)
            and smoke["checks"] == len(jobs) + (len(jobs) > 1), "Missing runtime checks")
    if plan["mode"] == "host":
        version = host_version(data["base"], plan["runNumber"], int(plan["tag"].split("-")[-1]))
        require(version == data["version"] and plan["jobs"] == [] and not plan["target"], "Bad host plan")
        expected_master = host_entry(plan, directory / HOST_ZIP, version, jobs, data["created"])
        require(assembly_version(directory / HOST_ZIP) == version, "Wrong DLL version")
        if plan["share"]:
            require(read(directory / "pluginmaster.json") == expected_master, "Bad install manifest")
    else:
        target = plan["target"]
        require(jobs == plan["jobs"] and target["version"] == data["version"]
                and target["repo"] in SOURCES.values(), "Bad ACR target")
        match(SHA, target["sha"], "runtime source SHA")
        match(HASH, target["sha256"], "target digest")
        for job in jobs:
            require(read(directory / f"acr-{job}.json") == acr_info(plan, directory, job),
                    f"ACR manifest mismatch: {job}")
        if check_helper:
            require(sha256(directory / "Install-AcrPreview.ps1") == sha256(ROOT / "Install-AcrPreview.ps1"),
                    "Installer differs from the controller")
    return data


def summary(data, shared):
    p, smoke = data["plan"], data["runtime"]
    tag, version = p["tag"], data["version"]
    text = [f"## AEAssist {'整包' if p['mode'] == 'host' else '独立 ACR'} · {version}",
            f"[{p['repo']} @ {p['sourceSha'][:10]}](https://github.com/{p['repo']}/commit/{p['sourceSha']})",
            f"共 {len(data['jobs'])} 个职业包，{smoke['rotations']} 个循环，已通过 {smoke['checks']} 次无头加载检查。",
            p["notes"] or "按测试说明复现并记录版本和职业。"]
    if shared:
        text.append(f"单次测试 · [{tag}]({WEB}/releases/tag/{tag})。本次未更改固定渠道。")
    else:
        text.append("本次产物可在运行页下方下载，保留 7 天。")
    if p["mode"] == "host":
        if shared:
            text += ["在 Dalamud 自定义插件库中添加本次固定地址", release_url(tag, "pluginmaster.json")]
        text += ["先备份配置、还原外部测试职业、停用原源。保留配置切换安装，禁止同时启用两个 AEAssist4。",
                 f"[恢复正式版]({WEB}#restore) · ZIP SHA-256 `{data['files'][HOST_ZIP]['sha256']}`"]
    else:
        text += [f"仅适用于 AE {version}。脱战并停用 AE 后，逐职业安装。数据根目录为实际使用的 AEAssist4 目录，不含 ACR 子目录。",
                 f"[安装助手和还原方法]({WEB}/blob/{p['controlSha']}/docs/acr-helper.md)"]
        for job in data["jobs"]:
            text.append(f"[{job}]({release_url(tag, job+'.zip')})" if shared else job)
            if shared:
                text.append(f"    .\\Install-AcrPreview.ps1 -Action Install -DataRoot $data -Job {job} -Target {version} -Tag {tag}")
    return "\n\n".join(text) + "\n"


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory", type=Path)
    args = cli.parse_args()
    expected = json.loads(os.environ["BUILD_PLAN"]) if "BUILD_PLAN" in os.environ else None
    data = validate(args.directory, expected)
    if os.environ.get("GITHUB_OUTPUT"):
        with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as out:
            print(f"manifest={sha256(args.directory / 'build.json')}", file=out)
    print("Verified", data["plan"]["tag"], data["jobs"])
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as output:
            output.write(summary(data, False))
