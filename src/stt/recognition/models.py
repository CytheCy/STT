"""Pinned recognition assets. Only explicit installation uses the network."""

import fcntl
import hashlib
import json
import os
import shutil
import tarfile
import tempfile
from dataclasses import dataclass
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


DEFAULT = "parakeet-v2"
V3_FILES = {
    "decoder.int8.onnx": (
        11845274,
        "0222a86147299d4dee90edf95b6d13827edb42ad8b7c9cf0b2582f030937c0b5",
    ),
    "encoder.int8.onnx": (
        653312901,
        "269c3819b33395c9a85b68afa6378d76cb52ccb2f38cb9e657285c23e0a1ebe8",
    ),
    "joiner.int8.onnx": (
        6355277,
        "cbd02f3696e9944970111fb439d9c3fd365a80374565f13f2b9c7007d253fc98",
    ),
    "tokens.txt": (93939, "d58544679ea4bc6ac563d1f545eb7d474bd6cfa467f0a6e2c1dc1c7d37e3c35d"),
    VAD: FILES[VAD],
}


@dataclass(frozen=True)
class Model:
    name: str
    precision: str
    filename: str
    size: int
    digest: str
    url: str
    provider: str = "sherpa-onnx"
    runtime: str = "2.0.4"
    license: str = "CC BY 4.0"
    language: str = "English"
    timeout_ms: int = 90000
    contextual: bool = False

    @property
    def label(self):
        return f"{self.name} · {self.precision}"


V3_ARCHIVE = ARCHIVE.replace("-v2-", "-v3-")
CATALOG = {
    DEFAULT: Model("Parakeet TDT 0.6B V2", "INT8", ARCHIVE, 482440461, RELEASE, BASE + ARCHIVE),
    "parakeet-v3": Model(
        "Parakeet TDT 0.6B V3",
        "INT8",
        V3_ARCHIVE,
        488251891,
        "a2bc508667e1016024d4a335627c1f3d866a0b9e70a2279fed299b18e756e3d1",
        BASE + V3_ARCHIVE,
        language="25 languages incl. English · automatic",
    ),
}

DISTIL = "https://huggingface.co/distil-whisper/distil-large-v3.5-ggml/resolve/960ecb5c2ecfba3ebb9ebe485c1032ec266cf436/"
TURBO = (
    "https://huggingface.co/ggerganov/whisper.cpp/resolve/5359861c739e955e79d9a303bcbc70fb988958b1/"
)
for family, title, base, variants in [
    (
        "distil",
        "Distil-Whisper Large V3.5",
        DISTIL,
        [
            (
                "ggml-model.bin",
                1519521155,
                "ec2498919b498c5f6b00041adb45650124b3cd9f26f545fffa8f5d11c28dcf26",
            ),
            (
                "ggml-model-q8_0.bin",
                818305955,
                "7e570abdf13b681354a2ecc93802e25bf204dd6f8c0dd9f6ecb9478b71b231d7",
            ),
            (
                "ggml-model-q5_0.bin",
                537819875,
                "e1cd9d36ee8628206fe0c8f9e067ee2679409b5845b4c4a14a7e2dd906fb9a19",
            ),
        ],
    ),
    (
        "turbo",
        "Whisper Large V3 Turbo",
        TURBO,
        [
            (
                "ggml-large-v3-turbo.bin",
                1624555275,
                "1fc70f774d38eb169993ac391eea357ef47c88757ef72ee5943879b7e8e2bc69",
            ),
            (
                "ggml-large-v3-turbo-q8_0.bin",
                874188075,
                "317eb69c11673c9de1e1f0d459b253999804ec71ac4c23c17ecf5fbe24e259a1",
            ),
            (
                "ggml-large-v3-turbo-q5_0.bin",
                574041195,
                "394221709cd5ad1f40c46e6031ca61bce88931e6e088c188294c6d5a55ffa7e2",
            ),
        ],
    ),
]:
    for precision, (filename, size, digest) in zip(("F16", "Q8_0", "Q5_0"), variants, strict=True):
        url = "" if base == DISTIL and precision != "F16" else base + filename
        CATALOG[family + "-" + precision.lower()] = Model(
            title,
            precision,
            filename,
            size,
            digest,
            url,
            "whisper.cpp",
            "1.9.6",
            "MIT",
            "English · forced",
            timeout_ms=300000,
        )


# Both exports use the same byte-level BPE assets. Keep verified bundles flat.
TOKENIZER = {
    "merges.txt": (1671853, "8831e4f1a044471340f7c0a83d7bd71306a5b867e95fd870f74d0c5308a904d5"),
    "tokenizer_config.json": (
        12487,
        "4942d005604266809309cabc9f4e9cb89ce855d59b14681fdc0e1cc62ea26c4c",
    ),
    "vocab.json": (2776833, "ca10d7e9fb3ed18575dd1e277a2579c16d108e32f27439684afa0e10b1440910"),
}
QWEN_FILES = {
    "qwen-06": {
        **TOKENIZER,
        **{
            "conv_frontend.onnx": (
                44148281,
                "d22dc4423e0940e49884e903d2ea2f7e5567c14fc1aed97e4e26d6b8f208ef9e",
            ),
            "decoder.int8.onnx": (
                755914231,
                "4f6885be5959ae26af3089d38ee7972c5fafbeeb1cf8d5e76eab6d8b61ca5771",
            ),
            "encoder.int8.onnx": (
                182491662,
                "60748d3e6744a57c9c91e1b17424a6c2990567e8adceb0783940c03ed98fa9d9",
            ),
        },
    },
    "qwen-17": {
        **TOKENIZER,
        **{
            "conv_frontend.onnx": (
                48080441,
                "3cb27a9fe94d95c938e476f2012b21aba2ec0bfceef33b0e58acd208946bafdd",
            ),
            "decoder.int8.onnx": (
                2037458645,
                "c43c853fa6e97d08365cb8a5502b360b595cd43c00dc60e4d8ca7cc18cad460b",
            ),
            "encoder.int8.onnx": (
                314222162,
                "a5deedae034ece715de8ed204378d8c77f889af3a60c2566581135e84cced7cd",
            ),
        },
    },
}
QWEN_ARCHIVE = "sherpa-onnx-qwen3-asr-0.6B-int8-2026-03-25.tar.bz2"
QWEN_LARGE = "https://huggingface.co/thieunv-asilla/sherpa-onnx-qwen3-asr-1.7B-int8/resolve/69eb686fd94a4a865bb5340a3d6ac0d7f1fec0d5/"
CATALOG["qwen-06"] = Model(
    "Qwen3-ASR 0.6B",
    "INT8",
    QWEN_ARCHIVE,
    878702423,
    "393f8a14e2f5fb96746aaab342997a40641001fbd5bf9592a080a8329178ee96",
    BASE + QWEN_ARCHIVE,
    license="Apache-2.0",
    language="English · forced",
    contextual=True,
)
CATALOG["qwen-17"] = Model(
    "Qwen3-ASR 1.7B",
    "INT8",
    "",
    sum(size for size, _ in QWEN_FILES["qwen-17"].values()),
    # SHA-256 of json.dumps(payload, sort_keys=True), excluding shared VAD.
    "66681f3b4100be32046b0fa1f4a7c2a0c8560755318b004fd105784cc2677ae7",
    QWEN_LARGE,
    license="Apache-2.0",
    language="English · forced",
    contextual=True,
)


def bridge():
    return data_dir() / "runtime" / "whisper-1.9.6.so"


def runtime_issue(key):
    if CATALOG[key].provider == "whisper.cpp":
        if not bridge().is_file():
            return "Build whisper.cpp 1.9.6 with native/build.sh"
        flags = set(
            next(
                (
                    line.split(":", 1)[1]
                    for line in Path("/proc/cpuinfo").read_text().splitlines()
                    if line.startswith("flags")
                ),
                "",
            ).split()
        )
        if not {"avx2", "fma", "f16c", "bmi2", "sse4_2"} <= flags:
            return "Requires AVX2, FMA, F16C, BMI2 and SSE4.2"
    return ""


def owned_bundle(dest, root, key):
    if dest.parent != root.resolve() or len(dest.name) != 39 or not dest.name.startswith("bundle-"):
        return False
    try:
        manifest = json.loads((dest / "sha256.json").read_text())
        return manifest == {name: digest for name, (_, digest) in files(key).items()}
    except (OSError, ValueError):
        return False


def remove(key):
    link = path_for(key)
    root = link.parent
    with (root / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if not link.is_symlink():
            raise ValueError("Only managed installations can be removed")
        dest = link.resolve(strict=True)
        if not owned_bundle(dest, root, key):
            raise ValueError("Unrecognized bundle")
        link.unlink()
        shutil.rmtree(dest)


def files(key):
    if key in QWEN_FILES:
        return {**QWEN_FILES[key], VAD: FILES[VAD]}
    if key == DEFAULT:
        return FILES
    if key == "parakeet-v3":
        return V3_FILES
    spec = CATALOG[key]
    return {spec.filename: (spec.size, spec.digest), VAD: FILES[VAD]}


def path_for(key):
    if key not in CATALOG:
        raise ValueError("Unknown recognition model")
    return location() if key == DEFAULT else location().parent / key


def status(path, key=DEFAULT):
    try:
        for name, (size, _) in files(key).items():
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


def validate(path, progress=ignore, key=DEFAULT):
    if issue := status(path, key):
        raise ValueError(issue)
    hashes = {}
    for name, (size, digest) in files(key).items():
        with (path / name).open("rb") as src:
            hashes[name] = transfer(src, name, size, digest, progress)
    return hashes


def download(folder, progress, key):
    spec = CATALOG[key]
    if not spec.url:
        raise ValueError("Import this local quantization from a folder.")
    from urllib.request import urlopen

    assets = [(spec.filename, spec.size, spec.digest, spec.url)]
    if key == "qwen-17":
        assets = [
            (name, *meta, spec.url + ("tokenizer/" if name in TOKENIZER else "") + name)
            for name, meta in QWEN_FILES[key].items()
        ]
    assets.append((VAD, *FILES[VAD], BASE + VAD))
    for name, size, digest, url in assets:
        progress(name, 0)
        with urlopen(url, timeout=15) as src, (folder / name).open("wb") as out:
            transfer(src, name, size, digest, progress, out)
    return folder / spec.filename


def populate(source, target, progress, key):
    spec = CATALOG[key]
    payload = files(key)
    if source.is_dir():
        for name, meta in files(key).items():
            file = source / name
            if spec.contextual and name in TOKENIZER and not file.exists():
                file = source / "tokenizer" / name
            if not file.is_file() or file.is_symlink():
                raise ValueError(f"Missing regular file {name}")
            with file.open("rb") as src, (target / name).open("xb") as out:
                transfer(src, name, *meta, progress, out)
        return
    if spec.provider == "whisper.cpp":
        with source.open("rb") as src, (target / spec.filename).open("xb") as out:
            transfer(src, spec.filename, spec.size, spec.digest, progress, out)
    else:
        unpack(source, target, progress, spec, payload)
    with (source.parent / VAD).open("rb") as src, (target / VAD).open("xb") as out:
        transfer(src, VAD, *FILES[VAD], progress, out)


def unpack(source, target, progress, spec, payload):
    package = spec.filename.removesuffix(".tar.bz2")
    with source.open("rb") as archive:
        transfer(archive, spec.filename, spec.size, spec.digest, progress)
        archive.seek(0)
        # No archive paths are used for filesystem writes.
        with tarfile.open(fileobj=archive, mode="r|bz2") as tar:
            for member in tar:
                name = Path(member.name).name
                subdir = "tokenizer/" if spec.contextual and name in TOKENIZER else ""
                if (
                    name in payload
                    and member.name == f"{package}/{subdir}{name}"
                    and member.isfile()
                ):
                    with tar.extractfile(member) as src, (target / name).open("xb") as out:
                        transfer(src, name, *payload[name], progress, out)


def install(source=None, progress=ignore, key=DEFAULT):
    current = path_for(key)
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
            populate(
                Path(source) if source else download(stage, progress, key), target, progress, key
            )
            hashes = validate(target, progress, key)
            (target / "sha256.json").write_text(json.dumps(hashes, indent=2))
            progress("Activating verified models", 100)
            old = current.resolve() if current.is_symlink() else None
            dest = root / ("bundle-" + uuid4().hex)
            target.rename(dest)
            link = stage / "current"
            link.symlink_to(dest.name)
            os.replace(link, current)
            if old and owned_bundle(old, root, key):
                shutil.rmtree(old, ignore_errors=True)
