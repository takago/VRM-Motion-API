"""Extract the pinned upstream Silero model and license from its wheel."""
import hashlib
import sys
from pathlib import Path
from zipfile import ZipFile

SHA256 = '8a31f1e58e73cdc20820d842f757e678e0ae1b0ee1cb7b8aa50f20f8fd7f7638'


def install(wheel, output):
    wheel, output = Path(wheel), Path(output)
    if hashlib.sha256(wheel.read_bytes()).hexdigest() != SHA256:
        raise ValueError('Silero VAD wheel checksum mismatch')
    output.mkdir(parents=True, exist_ok=True)
    with ZipFile(wheel) as archive:
        model = 'silero_vad/data/silero_vad.onnx'
        (output / 'silero_vad.onnx').write_bytes(archive.read(model))
        licenses = [n for n in archive.namelist()
                    if Path(n).name.lower() in ('license', 'license.txt', 'license.md')]
        if not licenses:
            raise ValueError('Silero VAD license missing from wheel')
        (output / 'LICENSE').write_bytes(archive.read(licenses[0]))


if __name__ == '__main__':
    install(*sys.argv[1:])
