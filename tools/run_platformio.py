"""Project-local PlatformIO entry point with bounded stalled-network reads."""
import sys
import os
from urllib.parse import urlparse
import platformio.http
from platformio.__main__ import main
from platformio.registry.mirror import RegistryFileMirrorIterator

# PlatformIO 6.2 defaults to an unlimited HTTP read timeout. A stalled mirror
# otherwise never yields to its built-in alternate mirror/retry handling.
platformio.http.__default_requests_timeout__ = (10, 60)
# Optional network troubleshooting: advance the official iterator to its next
# registered mirror. Package checksums and TLS verification are unchanged.
skip_host=os.environ.get('FIRMWARE_MIRROR_SKIP_HOST','').strip().lower()
if skip_host:
    original_next=RegistryFileMirrorIterator.__next__
    def next_mirror(self):
        while True:
            result=original_next(self)
            if urlparse(result[0]).hostname!=skip_host:return result
            print('Skipping configured slow mirror host: '+skip_host,flush=True)
    RegistryFileMirrorIterator.__next__=next_mirror
if __name__ == '__main__':
    sys.exit(main())
