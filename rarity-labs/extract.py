"""Read only exact English price members. Never unpack untrusted paths to disk."""
import os
import re
import subprocess
import time
import zlib
import py7zr
from py7zr.io import BytesIOFactory
from download import ARCH, digest

def read_day(day):
    start = time.monotonic()
    path = ARCH/f'prices-{day}.ppmd.7z'
    sha = digest(path.read_bytes())
    if sha != path.with_suffix('.7z.sha256').read_text().strip():
        raise ValueError(f'Invalid SHA256 for {day}')
    pattern = re.compile(rf'{day}/3/([0-9]+)/prices')
    with py7zr.SevenZipFile(path) as z:
        members = [m for m in z.list() if pattern.fullmatch(m.filename)]
        names = [m.filename for m in members]
        size = sum(m.uncompressed for m in members)
        if not names or len(names)!=len(set(names)) or size>100_000_000:
            raise ValueError(f'Unexpected member list for {day}')
        exe = os.getenv('RARITY_7Z')
        if exe:
            data = subprocess.check_output([exe,'x','-so',str(path),f'{day}/3/*/prices'],timeout=180)
            if len(data)!=size:
                raise ValueError('Unexpected total length')
        else:
            factory = BytesIOFactory(size)
            z.extract(targets=names,factory=factory)
        result = {}
        offset = 0
        for m in members:
            end = offset+m.uncompressed
            raw = data[offset:end] if exe else factory.get(m.filename).read()
            if len(raw)!=m.uncompressed or zlib.crc32(raw)!=m.crc32:
                raise ValueError(f'Corrupt member {m.filename}')
            gid=int(pattern.fullmatch(m.filename)[1])
            if gid in result:
                raise ValueError(f'Duplicate group {gid}')
            result[gid]=raw
            offset=end
    return sha, result, time.monotonic()-start
