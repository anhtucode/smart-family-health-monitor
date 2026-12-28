"""Install only project-scoped Android runtime test packages under the accepted SDK license."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import subprocess
import urllib.request
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
SDK = ROOT/".tools/android-sdk"
SOURCES = {
    "emulator":"https://dl.google.com/android/repository/repository2-1.xml",
    "system-images;android-30;default;x86_64":
        "https://dl.google.com/android/repository/sys-img/android/sys-img2-1.xml",
}


def plan():
    consent = json.loads((ROOT/".runtime/android-sdk-consent.json").read_text(encoding="utf-8"))
    packages = []
    metadata = []
    for name,url in SOURCES.items():
        data = urllib.request.urlopen(url,timeout=30).read(8000001)
        if len(data)>8000000:
            raise RuntimeError("Unexpected Android repository size")
        root = ET.fromstring(data)
        matches = []
        for package in root.findall("remotePackage"):
            channel = package.find("channelRef")
            if package.get("path") != name or (channel is not None and channel.get("ref") != "channel-0"):
                continue
            license_id = package.find("uses-license").get("ref")
            license_text = next(item.text for item in root.findall("license") if item.get("id") == license_id)
            if license_id != "android-sdk-license" or hashlib.sha256(license_text.encode()).hexdigest() != consent["license_text_sha256"]:
                raise RuntimeError("Emulator requires a different license; no new license accepted")
            revision = ".".join(package.findtext("revision/"+part) for part in ("major","minor","micro")
                                if package.findtext("revision/"+part) is not None)
            for archive in package.findall("archives/archive"):
                if archive.findtext("host-os") not in (None,"windows"):
                    continue
                complete = archive.find("complete")
                location = complete.findtext("url")
                if not re.fullmatch(r"[A-Za-z0-9_.-]+\.zip",location):
                    raise RuntimeError("Unexpected Android download name")
                prefix = url.rsplit("/",1)[0]+"/"
                matches.append(dict(path=name,revision=revision,url=prefix+location,
                                    size=int(complete.findtext("size")),publisher_sha1=complete.findtext("checksum")))
        if len(matches) != 1:
            raise RuntimeError("Android runtime package selection is ambiguous or missing")
        packages.extend(matches)
        metadata.append(dict(url=url,sha256=hashlib.sha256(data).hexdigest()))
    return dict(prepared_at=datetime.now(timezone.utc).isoformat(),sdk_path=str(SDK),
                metadata=metadata,packages=packages,total_archive_bytes=sum(p["size"] for p in packages),
                license_sha256=consent["license_text_sha256"],same_previously_accepted_sdk_license=True,
                windows_features_changed=False,hypervisor_driver_installed=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install",action="store_true")
    options = parser.parse_args()
    record = plan()
    target = ROOT/"output/android-emulator-plan.json"
    target.write_text(json.dumps(record,indent=2)+"\n",encoding="utf-8")
    if not options.install:
        print("Prepared emulator packages; same accepted SDK license;",
              round(record["total_archive_bytes"]/1048576),"MiB; not installed")
        return
    with (ROOT/".runtime/android-emulator-install.log").open("wb") as log:
        command = ["powershell.exe","-NoProfile","-File",str(ROOT/"scripts/android-sdkmanager.ps1"),
                   "--install","--channel=0",*[p["path"].replace(";","/") for p in record["packages"]]]
        subprocess.run(command,cwd=ROOT,check=True,stdin=subprocess.DEVNULL,stdout=log,
                       stderr=subprocess.STDOUT,timeout=2400)
    embedded = {}
    for package in record["packages"]:
        folder = SDK.joinpath(*package["path"].split(";"))
        local = ET.fromstring((folder/"package.xml").read_bytes()).find("localPackage")
        actual = ".".join(local.findtext("revision/"+part) for part in ("major","minor","micro")
                          if local.findtext("revision/"+part) is not None)
        if local.get("path") != package["path"] or actual != package["revision"]:
            raise RuntimeError("Installed emulator package differs from the reviewed revision")
        match = re.search(r"^Pkg\.Revision\s*=\s*(\S+)",(folder/"source.properties").read_text(encoding="utf-8"),re.M)
        embedded[package["path"]] = match[1] if match else None
    record.update(installed_at=datetime.now(timezone.utc).isoformat(),packages_installed_verified=True,
                  package_xml_revisions_verified=True,embedded_source_properties_revisions=embedded,
                  avd_created=False,apk_runtime_verified=False)
    (ROOT/"output/android-emulator-toolchain.json").write_text(json.dumps(record,indent=2)+"\n",encoding="utf-8")
    print("Android emulator and AOSP image installed inside the project; no AVD or runtime test yet")


if __name__ == "__main__":
    main()
