"""Pinned Sherpa release assets. Only explicit installation uses the network."""

import fcntl
import hashlib
import json
import os
import shutil
import tarfile
import tempfile
from pathlib import Path
from uuid import uuid4

from stt.integration.local import data_dir

NAME = "sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8"
ARCHIVE = NAME + ".tar.bz2"
VAD = "silero_vad.onnx"
BASE = "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/"
RELEASE = "6fc4426b54aa549a0019b8a75b8dea59164e71790a37ac56a045ad57f915f714"
FILES = {
    "decoder.int8.onnx": (
        7257753,
        "4d097bae3bac5c96018d5293ba39f1b657296102b142affda40378f38b020f41",
    ),
    "encoder.int8.onnx": (
        652282309,
        "92a10bd9c23936ea0566c29f963bc57c2a5df4261b6a8921c39abea66557ca8b",
    ),
    "joiner.int8.onnx": (
        1739080,
        "77a29f3e5ac7d37074e0af465391b80f314015d5b97f0f90c6c7767f1d56f428",
    ),
    "tokens.txt": (9384, "ec182b70dd42113aff6c5372c75cac58c952443eb22322f57bbd7f53977d497d"),
    VAD: (643854, "9e2449e1087496d8d4caba907f23e0bd3f78d91fa552479bb9c23ac09cbb1fd6"),
}
SIZE = sum(size for size, _ in FILES.values())


def location():
    return data_dir() / "models" / "current"


def status(path):
    try:
        for name, (size, _) in FILES.items():
            file = path / name
            if not file.is_file():
                return f"Missing {name}"
            if file.stat().st_size != size or file.is_symlink():
                return f"Damaged {name}"
    except OSError:
        return "Cannot read model files"
    return ""


def transfer(src, name, size, digest, progress, out=None):
    h = hashlib.sha256()
    count = 0
    while block := src.read(1024 * 1024):
        count += len(block)
        if count > size:
            raise ValueError(f"Unexpected size of {name}")
        h.update(block)
        if out:
            out.write(block)
        progress(name, count * 100 // size)
    if count != size or h.hexdigest() != digest:
        raise ValueError(f"SHA-256 mismatch for {name}. Check the release version.")
    return h.hexdigest()


def ignore(*args):
    pass


def validate(path, progress=ignore):
    if issue := status(path):
        raise ValueError(issue)
    hashes = {}
    for name, (size, digest) in FILES.items():
        with (path / name).open("rb") as src:
            hashes[name] = transfer(src, name, size, digest, progress)
    return hashes


def download(folder, progress):
    from urllib.request import urlopen

    for name, size, digest in [(ARCHIVE, 482440461, RELEASE), (VAD, *FILES[VAD])]:
        progress(name, 0)
        with urlopen(BASE + name, timeout=15) as src, (folder / name).open("wb") as out:
            transfer(src, name, size, digest, progress, out)
    return folder / ARCHIVE


def populate(source, target, progress):
    if source.is_dir():
        for name, meta in FILES.items():
            file = source / name
            if not file.is_file() or file.is_symlink():
                raise ValueError(f"Missing regular file {name}")
            with file.open("rb") as src, (target / name).open("xb") as out:
                transfer(src, name, *meta, progress, out)
        return
    with source.open("rb") as archive:
        transfer(archive, ARCHIVE, 482440461, RELEASE, progress)
        archive.seek(0)
        # No archive paths are used for filesystem writes.
        with tarfile.open(fileobj=archive, mode="r|bz2") as tar:
            for member in tar:
                name = Path(member.name).name
                if name in FILES and member.name == f"{NAME}/{name}" and member.isfile():
                    with tar.extractfile(member) as src, (target / name).open("xb") as out:
                        transfer(src, name, *FILES[name], progress, out)
    with (source.parent / VAD).open("rb") as src, (target / VAD).open("xb") as out:
        transfer(src, VAD, *FILES[VAD], progress, out)


def install(source=None, progress=ignore):
    current = location()
    root = current.parent
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (root / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for stale in root.glob(".stage-*"):
            if stale.is_dir() and not stale.is_symlink():
                shutil.rmtree(stale)
        with tempfile.TemporaryDirectory(prefix=".stage-", dir=root) as temp:
            stage = Path(temp)
            target = stage / "bundle"
            target.mkdir()
            populate(Path(source) if source else download(stage, progress), target, progress)
            hashes = validate(target, progress)
            (target / "sha256.json").write_text(json.dumps(hashes, indent=2))
            progress("Activating verified models", 100)
            old = current.resolve() if current.is_symlink() else None
            dest = root / ("bundle-" + uuid4().hex)
            target.rename(dest)
            link = stage / "current"
            link.symlink_to(dest.name)
            os.replace(link, current)
            if (
                old
                and old.parent == root
                and old.name.startswith("bundle-")
                and len(old.name) == 39
                and (old / "sha256.json").is_file()
            ):
                shutil.rmtree(old, ignore_errors=True)
