"""Fetch the exact public inputs. Training only unless --evaluate is given."""

import argparse
import shutil
import subprocess
from hashlib import sha1, sha256
from pathlib import Path
from urllib.parse import quote
from urllib.request import urlopen

REV = "6c1067e5a57161249b17289a565178dc7a3fb3ca"
BASE = f"https://raw.githubusercontent.com/Mcompetitions/M4-methods/{REV}/"
TRAIN = {
    "Dataset/M4-info.csv": "d0986ff35cf03e736efdd6bf1ed46b74d9e52280",
    "Dataset/Train/Quarterly-train.csv": "94ce474ab74463e3db3edb616b5948be6af5079c",
}
TEST = {
    "Dataset/Test/Quarterly-test.csv": "841cd91e32a95756e1d8a639997eafa448de9150",
    "Point Forecasts/submission-Naive2.rar": "959c91094c71f1991651fa34ebd5ade2f1c1063e",
    "Point Forecasts/submission-Theta.rar": "250476282fd604cf12ab37c8ad20579100d79e31",
    "Point Forecasts/submission-Com.rar": "887d4794967f705b03890fb365161927c571c621",
    "Point Forecasts/submission-ETS.rar": "5dc4989dad1243ba0ee242fb0c33bd8e32cba792",
    "Point Forecasts/submission-MLP.rar": "a03b896f98e309e0a27f931bb7cb0e397cffb1a7",
    "Point Forecasts/submission-RNN.rar": "cedb4fd639a03e247ff604cd0294eddee23eb44c",
    "Point Forecasts/submission-118.rar": "6dd646d81ada6a3fc04a9469429eee1009422c63",
}


def verify_blob(content, oid):
    prefix = f"blob {len(content)}\0".encode()
    if sha1(prefix + content, usedforsecurity=False).hexdigest() != oid:
        raise ValueError(f"Content differs from Git blob {oid}")


def keep(path, data):
    if path.exists():
        if path.read_bytes() != data:
            raise ValueError(f"Existing {path.name} differs from the pinned input")
    else:
        with path.open("xb") as out:
            out.write(data)
    print(path.name, sha256(data).hexdigest(), flush=True)


def fetch(folder, evaluate=False):
    folder.mkdir(parents=True, exist_ok=True)
    for name, blob in (TRAIN | TEST if evaluate else TRAIN).items():
        path = folder / Path(name).name
        if path.exists():
            data = path.read_bytes()
        else:
            with urlopen(BASE + quote(name), timeout=120) as response:
                data = response.read()
        verify_blob(data, blob)
        keep(path, data)
        if path.suffix == ".rar":
            target = path.with_suffix(".csv")
            binary = shutil.which("bsdtar")
            if not binary:
                raise RuntimeError("Install bsdtar (libarchive-tools on Ubuntu)")
            content = subprocess.check_output(
                [binary, "-xOf", str(path.resolve()), target.name]
            )
            if not content:
                raise ValueError(f"No data for {target.name}")
            keep(target, content)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--evaluate", action="store_true")
    args = parser.parse_args()
    fetch(args.directory, args.evaluate)
