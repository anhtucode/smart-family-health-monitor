"""Test actual native payload parsing without Windows registration or network."""
import json
import subprocess

from bootstrap_dotnet import ROOT, SDK, environment


def main():
    work = ROOT / '.runtime/local-stack/windows-notification-tests'
    work.mkdir(exist_ok=True)
    project = ROOT / 'native/windows-notifications-tests/PayloadTests.csproj'
    subprocess.run([SDK/'dotnet.exe', 'build', project, '-c', 'Release', '--nologo',
        '-o', work/'bin', '-p:BaseIntermediateOutputPath='+str(work/'obj')+'/'],
        env=environment(), check=True, timeout=120)
    result = subprocess.check_output([SDK/'dotnet.exe', work/'bin/PayloadTests.dll'],
                                     env=environment(), text=True, timeout=30)
    report = json.loads(result)
    if report != dict(passed=24, provider_registered=False):
        raise RuntimeError('Unexpected payload test count')
    print(result.strip())


if __name__ == '__main__':
    main()
