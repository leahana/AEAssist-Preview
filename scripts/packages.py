"""Package contracts used by both the Windows builder and the isolated release job."""
import json
import re
import stat
import struct
import zipfile

from common import JOB, WEB, file_info, match, release_url, require

HOST_NAME = "AEAssist4 · 临时测试版"
HOST_ZIP = "AEAssist4.zip"
ENTRY = "AEAssist4.json"
COMMON = "AEAssist4.ACR.Common.dll"
LIMIT = 384 * 1024**2


def check_archive(z):
    """Bound expansion and reject paths that alias or escape on Windows."""
    files = z.infolist()
    require(0 < len(files) <= 20000 and sum(f.file_size for f in files) <= LIMIT, "ZIP size limit")
    seen = set()
    for item in files:
        name = item.filename
        parts = name.split("/")
        require(not re.search(r'[\\:*?"<>|\x00-\x1f]', name)
                and all(p and not p.endswith((" ", ".")) and
                        not re.fullmatch(r"(con|prn|aux|nul|com\d|lpt\d)(\..*)?", p, re.I)
                        for p in parts)
                and not stat.S_ISLNK(item.external_attr >> 16)
                and name.casefold() not in seen and not item.flag_bits & 1, "Unsafe ZIP entry")
        seen.add(name.casefold())
    require(z.testzip() is None, "ZIP CRC mismatch")


def extract(archive, root):
    root.mkdir(parents=True, exist_ok=False)
    with zipfile.ZipFile(archive) as z:
        check_archive(z)
        z.extractall(root)


def package_contract(data, job):
    # ECMA-335 custom attribute: package ID and one named Int32 ContractVersion property.
    # Fail closed if the author changes the declaration. The real loader checks it again.
    package_id = ("AEAssist.ACR." + job).encode("ascii")
    prefix = b"\x01\x00" + bytes([len(package_id)]) + package_id + b"\x01\x00T\x08\x0fContractVersion"
    require(data.startswith(b"MZ") and data.count(prefix) == 1, f"Wrong package identity: {job}")
    contract, = struct.unpack_from("<i", data, data.index(prefix) + len(prefix))
    require(1 <= contract <= 65535, "Bad package contract")
    return contract


def acr_info(plan, directory, job):
    match(JOB, job, "job")
    name = job + ".zip"
    with zipfile.ZipFile(directory / name) as z:
        check_archive(z)
        required = {f"{job}/{job}.dll", f"{job}/{COMMON}", f"{job}/LICENSE"}
        require(required <= set(z.namelist()) <= required | {job + "/timeline-api.json"},
                f"Unexpected ACR contents: {job}")
        contract = package_contract(z.read(f"{job}/{job}.dll"), job)
        require(z.read(f"{job}/{COMMON}").startswith(b"MZ"), "Missing shared DLL")
    return {"schemaVersion": 1, "kind": "acr", "job": job, "sourceSha": plan["sourceSha"],
            "contractVersion": contract, "target": plan["target"]["version"], "tag": plan["tag"],
            "url": release_url(plan["tag"], name) if plan["share"] else "",
            **file_info(directory / name)}


def preview_fields(plan):
    return {"Name": HOST_NAME, "RepoUrl": WEB, "AcceptsFeedback": False,
            "Punchline": "临时测试版，请备份配置并停用其他 AEAssist4 来源。",
            "Description": (f"{plan['repo']} @ {plan['sourceSha'][:10]} · {plan['tag']}\n"
                            f"{plan['notes'] or '宿主、界面及内置职业验证'}\n"
                            "与正式版共用插件标识。切换来源时保留配置重装，先还原外部职业测试包。"),
            "IconUrl": f"https://raw.githubusercontent.com/{plan['repo']}/{plan['sourceSha']}/src/AEAssist4/images/icon.png"}


def host_entry(plan, archive, version, jobs, timestamp):
    """Derive all install routes here, never copy formal release URLs."""
    with zipfile.ZipFile(archive) as z:
        check_archive(z)
        files = set(z.namelist())
        required = {"AEAssist4.dll", "AEAssist4.deps.json", ENTRY, "images/icon.png",
                    "Packs/_official/pack.json", "AEAssist4.CombatRoutine.Contracts.dll",
                    "AEAssist4.ImGuiEx.dll", "AEAssist4.Jobs.dll", "LICENSE"}
        require(required <= files and not any(n.lower().endswith((".pdb", ".log", ".exe"))
                                              or n.startswith(("AEAssist4/", "Log/", "Tools/"))
                                              for n in files), "Unexpected host layout")
        bundled = {n.split("/")[1] for n in files if n.startswith("ACR/")}
        require(bundled == set(jobs) and jobs, "Bundled jobs do not match the source")
        for job in jobs:
            match(JOB, job, "bundled job")
            require({f"ACR/{job}/{job}.dll", f"ACR/{job}/{COMMON}"} <= files, "Incomplete ACR")
        schema = json.loads(z.read("Packs/_official/pack.json"))["schema"]
        dirs = {n.split("/")[2] for n in files if n.startswith("Packs/_official/")}
        require((schema == "aeassist4-content-pack-v1" and {"duties", "timeline"} <= dirs)
                or (schema == "aeassist4-content-pack-v2" and {"duties", "index", "global"} <= dirs
                    and not dirs.intersection({"timeline", "shards"})), "Bad official pack layout")
        manifest = json.loads(z.read(ENTRY))
    require(manifest["InternalName"] == "AEAssist4" and manifest["AssemblyVersion"] == version
            and type(manifest["DalamudApiLevel"]) is int and manifest["DalamudApiLevel"] >= 15,
            "Invalid host manifest or version")
    fields = preview_fields(plan)
    require(all(manifest.get(k) == v for k, v in fields.items()), "Preview identity mismatch")
    entry = {k: manifest[k] for k in (
        "Author", "InternalName", "AssemblyVersion", "DalamudApiLevel", "ApplicableVersion",
        "Tags", "LoadRequiredState", "LoadSync", "CanUnloadAsync", "LoadPriority", "MinimumDalamudVersion"
    ) if k in manifest}
    url = release_url(plan["tag"], HOST_ZIP) if plan["share"] else ""
    return [{**entry, **fields, "IsHide": False, "IsTestingExclusive": False,
             "DownloadLinkInstall": url, "DownloadLinkUpdate": url, "DownloadLinkTesting": url,
             "Changelog": fields["Description"], "LastUpdate": timestamp}]
