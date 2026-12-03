"""Small, explicit shared folder. No arbitrary filesystem paths or overwrites."""
import os
from pathlib import Path
import secrets

MAX_FILE = 25 * 1024 * 1024


class SharedFiles:
    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)

    @staticmethod
    def name(value):
        if (not isinstance(value, str) or not value or len(value.encode('utf-8')) > 180 or
                value.startswith('.') or any(c in value for c in '/\\\x00') or
                any(ord(c) < 32 for c in value)):
            raise ValueError("Use a simple filename without folders or hidden-file prefixes.")
        return value

    def list(self):
        result = []
        for path in sorted(self.root.iterdir()):
            if path.is_symlink() or not path.is_file() or path.name.startswith('.'):
                continue
            size = path.stat().st_size
            if size <= MAX_FILE:
                result.append({"name": path.name, "size": size})
        return result[:500]

    def read(self, name):
        path = self.root / self.name(name)
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        import stat
        with os.fdopen(fd, 'rb') as source:
            info = os.fstat(source.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_FILE:
                raise ValueError("Only regular files up to 25 MB can be downloaded.")
            content = source.read(MAX_FILE + 1)
            if len(content) > MAX_FILE:
                raise ValueError("File grew beyond the 25 MB limit.")
            return content

    def write(self, name, content):
        name = self.name(name)
        if len(content) > MAX_FILE:
            raise ValueError("File limit is 25 MB.")
        temp = self.root / ('.upload-' + secrets.token_hex(12))
        try:
            fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, 'wb') as target:
                target.write(content)
            os.link(temp, self.root / name, follow_symlinks=False)
        except FileExistsError:
            raise ValueError("A file with that name already exists. Rename it first.")
        finally:
            temp.unlink(missing_ok=True)
        return name
