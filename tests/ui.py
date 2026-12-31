"""Run AE's off-screen UI suites locally against an already trusted, verified preview."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from build import SCRIPTS, build_simulator, clean_checkout, prepare_sdk
from common import require
from packages import extract, HOST_ZIP
from verify import validate


def matching_simulator(args, info, work):
    if args.simulator:
        return args.simulator.resolve()
    # Build the matching harness in isolation. Compatibility changes stay in the
    # simulator, and the UI exercises the downloaded binaries below.
    runtime = clean_checkout(args.source.resolve(), info["plan"]["sourceSha"], work / "s")
    sdk, meta = prepare_sdk(runtime, args.sdk.resolve() if args.sdk else None)
    if meta["sha256"] != info["dalamud"]["sha256"]:
        print("Warning: local Dalamud.dll differs from the preview build.", file=sys.stderr)
    props = ["-nologo", "-v:q", "-p:Configuration=Release", "-p:Platform=x64",
             "-p:GenerateTimelineApiDocs=false", f"-p:DalamudDevPath={sdk}",
             f"-p:CustomAfterMicrosoftCommonTargets={SCRIPTS / 'Preview.targets'}",
             f"-p:AEAssistReleaseVersion={info['base']}", f"-p:PreviewVersion={info['version']}"]
    build_simulator(runtime, work, props, ui=True)
    return runtime / "Output/Release/Simulator"


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("packages", type=Path)
    origin = cli.add_mutually_exclusive_group(required=True)
    origin.add_argument("--simulator", type=Path, help="Already built Output/Release/Simulator")
    origin.add_argument("--source", type=Path, help="Local AE checkout at build.json plan.sourceSha")
    cli.add_argument("--sdk", type=Path, help="Local Dalamud DLL directory for --source")
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--suite", choices=("host", "combat", "all"), default="host")
    args = cli.parse_args()
    if args.sdk and not args.source:
        cli.error("--sdk requires --source")
    info = validate(args.packages)
    require(info["plan"]["mode"] == "host", "Supply a full host package")
    report = args.out.resolve()
    require(not report.exists(), f"Refusing to overwrite {report}")
    with tempfile.TemporaryDirectory(prefix="ae-ui-") as tmp:
        simulator = matching_simulator(args, info, Path(tmp))
        release = Path(tmp) / "Output/Release"
        sim = release / "Simulator"
        extract(args.packages / HOST_ZIP, release)
        sim.mkdir()
        for folder in ("runtimes/win-x64", "images"):
            shutil.copytree(simulator / folder, sim / folder)
        for f in simulator.iterdir():
            if f.is_file() and (f.suffix == ".dll" or f.match("AEAssist4.Simulator.*.json")):
                shutil.copyfile(f, sim / f.name)
        for dll in release.glob("AEAssist4*.dll"):
            shutil.copyfile(dll, sim / dll.name)
        shutil.copyfile(release / "AEAssist4.json", sim / "AEAssist4.json")
        report.mkdir(exist_ok=False, parents=True)
        subprocess.run(["dotnet", "AEAssist4.Simulator.dll", "--ui-test", f"--suite={args.suite}",
                        "--lang=zh-CN", "--viewport=1440x900", f"--out={report}", f"--acr={release / 'ACR'}"],
                       cwd=sim, env={**os.environ, "TEMP": tmp, "TMP": tmp}, timeout=300, check=True)
    require((report / "report.html").is_file(), "No UI report")


if __name__ == "__main__":
    main()
