"""Windows builder. Receives no publishing credentials and writes only to isolated directories."""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path
from xml.etree import ElementTree

from common import (DALAMUD, DALAMUD_HASH, JOB, REPO, ROOT, SOURCES, file_info, git, host_version,
                    jobs_for, match, read, require, safe_notes, save, sha256)
from packages import COMMON, ENTRY, HOST_ZIP, acr_info, extract, host_entry, preview_fields

SCRIPTS = ROOT / "scripts"
OLD_MOCK = "d3a6dcc7352270559f973c52ebb6aaa94dbeaa76"


def run(*args):
    subprocess.run([str(a) for a in args], check=True, cwd=ROOT)


def clean_checkout(source, sha, to):
    require(git(source, "rev-parse", "HEAD") == sha, "Unexpected checkout SHA")
    # Do not stage, edit or build in the user's checkout. Ignore existing obj, output and local configs.
    run("git", "-c", "core.autocrlf=false", "clone", "-q", "--no-hardlinks",
        "--no-checkout", "--local", source, to)
    run("git", "-C", to, "-c", "core.autocrlf=false", "checkout", "-q", "--detach", sha)
    return to


def prepare_sdk(source, sdk):
    setup = source / "tools/setup-dalamud-dev.mjs"
    if sdk:
        run("node", setup, "--dir", sdk, "--check")
        return sdk, {"source": "local", "sha256": sha256(sdk / "Dalamud.dll")}
    sdk = source / "artifacts/dalamud-dev"
    run("node", setup, "--region", "cn", "--tag", DALAMUD, "--dir", sdk)
    meta = read(sdk / ".dalamud-source.json")
    require(meta["version"] == DALAMUD and meta["fingerprint"] == DALAMUD_HASH,
            "Different Dalamud headers than expected")
    return sdk, {"source": DALAMUD, "fingerprint": DALAMUD_HASH, "sha256": sha256(sdk / "Dalamud.dll")}


def job_projects(source):
    result = {}
    for project in sorted((source / "acr/src").glob("AEAssist.ACR.*/AEAssist.ACR.*.csproj")):
        job = ElementTree.parse(project).findtext(".//AssemblyName")
        match(JOB, job, "ACR assembly name")
        require(job not in result and project.stem == "AEAssist.ACR." + job, "Ambiguous ACR project")
        result[job] = project
    require(result, "No ACR projects in this commit")
    return result


def build_simulator(runtime, work, props, ui=False):
    # Keep the older mock usable with current CN ICharacter. Never patch production code.
    mock = "test/AEAssist4.Simulator.Mocks/WorldGameObject.cs"
    compatibility = git(runtime, "rev-parse", "HEAD:" + mock) == OLD_MOCK
    if compatibility:
        text = (runtime / mock).read_text(encoding="utf-8-sig")
        needle = "    public uint CurrentHp => Read().CurrentHp;"
        require(text.count(needle) == 1, "Unexpected simulator mock")
        patched = work / "WorldGameObject.cs"
        patched.write_text(text.replace(needle, "    public ulong ContentId => 0;\n" + needle),
                           encoding="utf-8", newline="\n")
        props = [*props, f"-p:PreviewMock={patched}"]
        print("Simulator only: using the ContentId test double for the 1.7.0 baseline.")
    if ui:
        suite = "test/AEAssist4.Simulator/Automation/Suites/MainWindowAndHostModulesSuite.cs"
        if git(runtime, "rev-parse", "HEAD:" + suite) == "b6d6dc01f4b92e21bf83247e790c6dfb231014a1":
            # Same visibility assertion as 1.8.4, after scrolling the fifth card into view.
            lines = (runtime / suite).read_text(encoding="utf-8-sig").splitlines(keepends=True)
            card, = [line for line in lines if 'mandragora_crew.name")).ExpectVisible' in line]
            titan = next(line for line in lines if 'titan_hard.name")).ExpectVisible' in line)
            lines.remove(card)
            lines.insert(lines.index(titan), card)
            patched = work / "MainWindowAndHostModulesSuite.cs"
            patched.write_text("".join(lines), encoding="utf-8", newline="\n")
            props = [*props, f"-p:PreviewUiSuite={patched}"]
            print("Simulator UI only: checking the fifth duty card after scrolling, as in v1.8.4.")
    run("dotnet", "build", runtime / "test/AEAssist4.Simulator/AEAssist4.Simulator.csproj", *props)
    return compatibility


def target_zip(target, work, supplied):
    path = supplied or work / "target.zip"
    require(0 < target["size"] < 96 * 1024**2, "Unexpected host ZIP size")
    if not supplied:
        url = f"https://github.com/{target['assetRepo']}/releases/download/{target['tag']}/{HOST_ZIP}"
        for delay in (1, 4, 0):
            try:
                with urllib.request.urlopen(url, timeout=60) as response:
                    path.write_bytes(response.read(target["size"] + 1))
                break
            except OSError:
                if not delay:
                    raise RuntimeError("Unable to fetch the target host ZIP") from None
                time.sleep(delay)
    require(file_info(path) == {k: target[k] for k in ("sha256", "size")}, "Target host digest mismatch")
    return path


def package_jobs(plan, source, projects, props, package, out):
    for job in plan["jobs"]:
        require(job in projects, f"Unknown {job}. Available: {', '.join(projects)}")
        run("dotnet", "build", projects[job], *props)
        files = source / "Output/Release/ACR" / job
        allowed = {job + ".dll", COMMON}
        dlls = {p.name for p in files.glob("*.dll")}
        require(dlls == allowed, f"Unexpected DLLs in {job}: {sorted(dlls)}")
        folder = package / job
        folder.mkdir(parents=True)
        with zipfile.ZipFile(out / (job + ".zip"), "w", zipfile.ZIP_DEFLATED) as z:
            for name in sorted(allowed):
                shutil.copyfile(files / name, folder / name)
                z.write(folder / name, job + "/" + name)
            z.write(source / "LICENSE", job + "/LICENSE")
        save(out / f"acr-{job}.json", acr_info(plan, out, job))


def package_host(plan, source, jobs, props, version, timestamp, out):
    base = version.rsplit(".", 1)[0]
    # Concurrent Restore invocations of the shared references race on project.assets.json.
    # Use separate MSBuild evaluations so that newly restored targets are picked up.
    graph = source / "tools/build-fast.proj"
    run("dotnet", "msbuild", graph, "-m:1", "-t:Restore", "-p:FastScope=all", *props)
    run("dotnet", "msbuild", graph, "-m:4", "-t:Build", "-p:FastScope=all", *props)
    built = source / "Output/Release"
    manifest = built / "AEAssist4" / ENTRY
    data = read(manifest)
    require(data["AssemblyVersion"] == version, "Unexpected host version before packaging")
    save(manifest, {**data, **preview_fields(plan)})
    for script, extra in (("stage-dev-timelines.ps1", []),
                          ("package-dalamud-release.ps1", ["-Version", base, "-RepoSlug", REPO, "-Force"])):
        run("pwsh", "-NoProfile", "-File", source / "tools" / script, "-Configuration", "Release", *extra)
    # The source script checks the exact content-pack schema for this commit. Ship its ZIP
    # plus the source license; the temporary formal pluginmaster file is never distributed.
    archive = out / HOST_ZIP
    shutil.copyfile(built / HOST_ZIP, archive)
    with zipfile.ZipFile(archive, "a", zipfile.ZIP_DEFLATED) as z:
        if "LICENSE" not in z.namelist():
            z.write(source / "LICENSE", "LICENSE")
    if plan["share"]:
        save(out / "pluginmaster.json", host_entry(plan, archive, version, jobs, timestamp))
    else:
        host_entry(plan, archive, version, jobs, timestamp)


def build(plan, args, work):
    print(f"Preparing {plan['repo']} at {plan['sourceSha']}", flush=True)
    source = clean_checkout(args.source, plan["sourceSha"], work / "s")
    projects = job_projects(source)
    base = read(source / "version.json")["version"]
    timestamp = int(time.time())
    sdk, meta = prepare_sdk(source, args.sdk)
    props = ["-nologo", "-v:q", "-p:Configuration=Release", "-p:Platform=x64",
             "-p:GenerateTimelineApiDocs=false", f"-p:DalamudDevPath={sdk}",
             f"-p:CustomAfterMicrosoftCommonTargets={SCRIPTS / 'Preview.targets'}"]
    out = work / "packages"
    out.mkdir()
    host = work / "host"
    if plan["mode"] == "host":
        version = host_version(base, plan["runNumber"], int(plan["tag"].split("-")[-1]))
        jobs = sorted(projects)
        runtime = source
        props += [f"-p:AEAssistReleaseVersion={base}", f"-p:PreviewVersion={version}"]
        package_host(plan, source, jobs, props, version, timestamp, out)
        extract(out / HOST_ZIP, host)
        acr = source / "Output/Release/ACR"
    else:
        target, jobs = plan["target"], plan["jobs"]
        version = target["version"]
        extract(target_zip(target, work, args.target_zip), host)
        require(read(host / ENTRY)["AssemblyVersion"] == version, "Unexpected target host version")
        runtime = source if target["sha"] == plan["sourceSha"] else clean_checkout(
            args.runtime, target["sha"], work / "r")
        acr = work / "acr"
        package_jobs(plan, source, projects, [*props, f"-p:PreviewHostDir={host}"], acr, out)
        props += [f"-p:AEAssistReleaseVersion={version.rsplit('.', 1)[0]}"]
    compatibility = build_simulator(runtime, work, props, bool(args.ui_report))
    report = work / "smoke.json"
    run("pwsh", "-NoProfile", "-File", SCRIPTS / "Test-PreviewRuntime.ps1",
        "-SimulatorDir", runtime / "Output/Release/Simulator", "-HostDir", host,
        "-AcrDir", acr, "-Mode", plan["mode"], "-ReportPath", report)
    smoke = read(report)
    require(sorted(smoke["jobs"]) == jobs and smoke["hostVersion"] == version, "Smoke report mismatch")
    shutil.copyfile(source / "LICENSE", out / "LICENSE")
    if plan["mode"] == "acr":
        shutil.copyfile(ROOT / "Install-AcrPreview.ps1", out / "Install-AcrPreview.ps1")
    info = {"schemaVersion": 1, "plan": plan, "version": version, "base": base, "jobs": jobs,
            "created": timestamp, "runtime": smoke, "mockContentId": compatibility,
            "dalamud": meta, "files": {p.name: file_info(p) for p in sorted(out.iterdir())}}
    save(out / "build.json", info)
    (out / "SHA256SUMS.txt").write_text("".join(
        f"{sha256(p)}  {p.name}\n" for p in sorted(out.iterdir())), encoding="utf-8", newline="\n")
    if args.ui_report:
        run(sys.executable, "-X", "utf8", ROOT / "tests/ui.py", out, "--simulator",
            runtime / "Output/Release/Simulator", "--out", args.ui_report.resolve())
    shutil.copytree(out, args.out)
    print(f"PASS {version} | {smoke['checks']} checks | {len(jobs)} packages | {args.out}")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--source", type=Path, required=True)
    cli.add_argument("--runtime", type=Path, help="Target host source checkout for ACR smoke tests")
    cli.add_argument("--target-zip", type=Path)
    cli.add_argument("--sdk", type=Path, help="Use existing Dalamud DLLs for local builds only")
    cli.add_argument("--out", type=Path, default=ROOT / "dist")
    cli.add_argument("--ui-report", type=Path, help="Local off-screen host UI test output (OpenGL 3.3)")
    cli.add_argument("--mode", choices=("acr", "host"), default="acr")
    cli.add_argument("--jobs", default="SamuraiAI")
    cli.add_argument("--target", default="latest")
    cli.add_argument("--origin", choices=tuple(SOURCES), default="leahana")
    cli.add_argument("--notes", default="")
    args = cli.parse_args()
    if os.environ.get("GITHUB_ACTIONS") == "true":
        plan = json.loads(os.environ["BUILD_PLAN"])
        require(not args.sdk and not args.target_zip, "Runner must use pinned dependencies")
    else:
        from resolve import target_host
        sha = git(args.source, "rev-parse", "HEAD")
        require(not git(args.source, "status", "--porcelain"), "Commit changes or use a clean checkout")
        plan = {"mode": args.mode, "repo": SOURCES[args.origin], "ref": sha, "sourceSha": sha,
                "controlSha": git(ROOT, "rev-parse", "HEAD"), "share": False,
                "tag": f"local-{time.time_ns()}-1", "runNumber": 1, "notes": safe_notes(args.notes),
                "jobs": jobs_for(args.jobs) if args.mode == "acr" else [],
                "target": target_host(args.target) if args.mode == "acr" else None}
    require(not args.ui_report or plan["mode"] == "host", "--ui-report requires host mode")
    if plan["target"] and plan["target"]["sha"] != plan["sourceSha"]:
        require(args.runtime, "Use --runtime with a checkout of the target host tag")
    require(not args.out.exists(), f"Refusing to overwrite {args.out}")
    with tempfile.TemporaryDirectory(prefix="ae-pv-") as temp:
        build(plan, args, Path(temp))


if __name__ == "__main__":
    main()
