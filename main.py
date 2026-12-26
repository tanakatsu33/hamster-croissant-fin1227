#!/usr/bin/env python3
"""Copy entry.png byte-for-byte to the make.fun output directory.

Output directory: $MAKEFUN_OUTPUT_DIR if set, otherwise /output.
Uses only the Python standard library. The source bytes are never modified;
they are only validated, written atomically, and verified after writing.
"""
from __future__ import annotations

import hashlib
import os
import struct
import sys
import tempfile
import zlib
from pathlib import Path

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
OUTPUT_NAME = "entry.png"


class EntryError(Exception):
    """A failure that should stop the program with a clear message."""


def read_source(src: Path) -> bytes:
    if not src.exists():
        raise EntryError(f"source image not found: {src}")
    if not src.is_file():
        raise EntryError(f"source image is not a regular file: {src}")
    try:
        data = src.read_bytes()
    except OSError as e:
        raise EntryError(f"cannot read source image {src}: {e}") from e
    if not data:
        raise EntryError(f"source image is empty: {src}")
    return data


def validate_png(data: bytes, src: Path) -> tuple[int, int]:
    """Check PNG signature and IHDR chunk; return (width, height)."""
    if not data.startswith(PNG_SIGNATURE):
        raise EntryError(f"source image is not a PNG (bad signature): {src}")
    # Signature (8) + IHDR length (4) + type (4) + data (13) + CRC (4) = 33
    if len(data) < 33:
        raise EntryError(f"source PNG is truncated: {src}")
    length, ctype = struct.unpack(">I4s", data[8:16])
    if ctype != b"IHDR" or length != 13:
        raise EntryError(f"source PNG has no valid IHDR chunk: {src}")
    ihdr = data[16:29]
    (crc,) = struct.unpack(">I", data[29:33])
    if zlib.crc32(ctype + ihdr) & 0xFFFFFFFF != crc:
        raise EntryError(f"source PNG header is corrupted (IHDR CRC mismatch): {src}")
    width, height = struct.unpack(">II", ihdr[:8])
    if width == 0 or height == 0:
        raise EntryError(f"source PNG has invalid dimensions {width}x{height}: {src}")
    if not data.endswith(b"\x00\x00\x00\x00IEND\xaeB`\x82"):
        raise EntryError(f"source PNG is truncated (no IEND chunk): {src}")
    return width, height


def write_atomic(dst: Path, data: bytes) -> None:
    """Write via a temp file + rename so a failure never leaves a partial file."""
    fd, tmp = tempfile.mkstemp(prefix=".entry-", suffix=".tmp", dir=dst.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, 0o644)
        os.replace(tmp, dst)
    except BaseException:
        try:
            os.unlink(tmp)
        except FileNotFoundError:
            pass
        raise


def run() -> str:
    src = Path(__file__).resolve().parent / OUTPUT_NAME
    data = read_source(src)
    width, height = validate_png(data, src)

    out_dir = Path(os.environ.get("MAKEFUN_OUTPUT_DIR") or "/output")
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
    except FileExistsError as e:
        raise EntryError(f"output path exists but is not a directory: {out_dir}") from e
    except OSError as e:
        raise EntryError(f"cannot create output directory {out_dir}: {e}") from e
    dst = out_dir / OUTPUT_NAME

    try:
        write_atomic(dst, data)
        written = dst.read_bytes()
    except OSError as e:
        raise EntryError(f"cannot write {dst}: {e}") from e

    if written != data:
        raise EntryError(f"verification failed: {dst} does not match {src}")

    digest = hashlib.sha256(written).hexdigest()
    return (
        f"Wrote {dst} ({len(written)} bytes, {width}x{height} PNG, "
        f"identical to {src.name}, sha256={digest})"
    )


def main() -> int:
    try:
        print(run())
    except EntryError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
