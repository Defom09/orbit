"""Durable trusted-device hashes. Raw credentials never reach disk on the PC."""
import json
import math
import os
from pathlib import Path
import tempfile
import time

TRUST_SECONDS = 90 * 24 * 60 * 60


class DeviceStore:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)

    def load(self):
        if not self.path.exists():
            return {}
        data = json.loads(self.path.read_text())
        if not isinstance(data, dict) or data.get('version') != 1 or not isinstance(data.get('devices'), dict):
            raise ValueError('Invalid trusted-device store; refusing to load credentials.')
        records = {}
        for key, expires in data['devices'].items():
            if (len(key) != 64 or any(c not in '0123456789abcdef' for c in key) or
                    type(expires) not in (float, int) or not math.isfinite(expires)):
                raise ValueError('Invalid trusted-device record.')
            if time.time() < expires <= time.time() + TRUST_SECONDS + 60:
                records[key] = expires
        return records

    def save(self, records):
        fd, name = tempfile.mkstemp(prefix='.devices-', dir=self.path.parent)
        try:
            with os.fdopen(fd, 'w') as target:
                json.dump({'version': 1, 'devices': records}, target)
                target.flush()
                os.fsync(target.fileno())
            os.replace(name, self.path)
            directory = os.open(self.path.parent, os.O_RDONLY | os.O_DIRECTORY)
            try: os.fsync(directory)
            finally: os.close(directory)
        finally:
            Path(name).unlink(missing_ok=True)
