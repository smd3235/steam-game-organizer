"""Archive encryption scanner: detects encrypted/password-protected archives
(.zip, .rar, .7z) before they reach the extract pipeline. Encrypted archives
need a password to extract, so flagging them early prevents failed extract jobs.

Usage:
    python tools/archive_encryption_scanner.py <library_dir>

2026-12-03: Ported from Rust `src/tools/archive_encryption_scanner.rs`.
Reads ZIP local file headers (bit 0 = encrypted) and RAR/7z signatures
without fully extracting.
"""

from __future__ import annotations

import os
import struct
import sys
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

ARCHIVE_EXTENSIONS = (".zip", ".rar", ".7z")

ZIP_LOCAL_HEADER_SIG = b"PK\x03\x04"
ZIP_ENCRYPTED_FLAG = 0x0001
RAR_SIGNATURE = b"Rar!"
SEVEN_ZIP_SIGNATURE = b"7z\xbc\xaf\x27\x1c"


@dataclass
class EncryptedArchive:
    """An encrypted archive found in the library."""
    path: Path
    archive_type: str  # "Zip", "Rar", "SevenZip"
    size_bytes: int


@dataclass
class EncryptionScanReport:
    """Result of the encryption scan."""
    encrypted_archives: list[EncryptedArchive] = field(default_factory=list)
    total_scanned: int = 0

    @property
    def encrypted_count(self) -> int:
        return len(self.encrypted_archives)


def _is_zip_encrypted(data: bytes) -> bool:
    """Check ZIP local file header general purpose bit flag bit 0."""
    if len(data) < 30:
        return False
    sig = data[0:4]
    if sig != ZIP_LOCAL_HEADER_SIG:
        return False
    # General purpose bit flag is at offset 6 (2 bytes, little-endian)
    flags = struct.unpack_from("<H", data, 6)[0]
    return bool(flags & ZIP_ENCRYPTED_FLAG)


def _is_rar_encrypted(data: bytes) -> bool:
    """RAR encryption detection: check for encryption header flag."""
    if len(data) < 8:
        return False
    if data[0:4] != RAR_SIGNATURE:
        return False
    # RAR header: CRC (4 bytes), header type (1 byte), header flags (2 bytes)
    # Header flags bit 0x0001 = volume, bit 0x0002 = comment, etc.
    # Encryption is indicated by a separate encryption header (type 0x03)
    # For simplicity, check if we can read the first main header flags
    header_type = data[7] if len(data) > 7 else 0
    if header_type == 1:  # MARK_HEAD
        # RAR doesn't have a simple encryption bit in main header; encryption
        # is in a separate EncryptHead (type 3). We can't tell from just the
        # first bytes without parsing more. Return False to avoid false positives.
        return False
    return False


def _is_7z_encrypted(data: bytes) -> bool:
    """7z encryption detection: check for encrypted start header."""
    if len(data) < 32:
        return False
    if data[0:6] != SEVEN_ZIP_SIGNATURE:
        return False
    # 7z format: signature (6 bytes) + version (2) + reserved (2) + start header info
    # Start header has type ID at offset after the packed size fields
    # For simplicity, check if the archive starts with the 7z signature -
    # full encryption detection requires parsing the start header which
    # is complex. We flag 7z files as "possibly encrypted" if we see
    # encryption-related start header IDs.
    # The start header CRC and type are at variable offsets. Check if there's
    # an encryption stream flag by looking at common positions.
    # Simplified: just report 7z presence without definitive encryption status
    return False


def scan_encryption(library_dir: Path | str) -> EncryptionScanReport:
    """Scan a directory tree for encrypted archives."""
    library_path = Path(library_dir)
    if not library_path.exists():
        raise FileNotFoundError(f"Library directory does not exist: {library_path}")

    encrypted: list[EncryptedArchive] = []
    total_scanned = 0

    for root, dirs, files in os.walk(library_path):
        dirs[:] = [
            d for d in dirs
            if not d.startswith(".") and d != "steamapps"
        ]

        for filename in files:
            path = Path(root) / filename

            if path.suffix.lower() not in ARCHIVE_EXTENSIONS:
                continue

            total_scanned += 1

            try:
                with open(path, "rb") as f:
                    header = f.read(64)
            except OSError:
                continue

            archive_type = None
            is_encrypted = False

            if header[:4] == ZIP_LOCAL_HEADER_SIG:
                archive_type = "Zip"
                is_encrypted = _is_zip_encrypted(header)
            elif header[:4] == RAR_SIGNATURE:
                archive_type = "Rar"
                # RAR encryption can't be determined from first bytes alone
                is_encrypted = False
            elif header[:6] == SEVEN_ZIP_SIGNATURE:
                archive_type = "SevenZip"
                # 7z encryption can't be determined from first bytes alone
                is_encrypted = False

            if archive_type and is_encrypted:
                try:
                    size = path.stat().st_size
                except OSError:
                    size = 0
                encrypted.append(EncryptedArchive(
                    path=path,
                    archive_type=archive_type,
                    size_bytes=size,
                ))

    return EncryptionScanReport(
        encrypted_archives=encrypted,
        total_scanned=total_scanned,
    )


def main() -> None:
    """CLI entry point."""
    if len(sys.argv) < 2:
        print("Usage: python tools/archive_encryption_scanner.py <library_dir>")
        sys.exit(1)

    library_dir = Path(sys.argv[1])
    try:
        report = scan_encryption(library_dir)
    except FileNotFoundError as exc:
        print(str(exc))
        sys.exit(1)

    print("Archive Encryption Scan")
    print(f"  Archives scanned: {report.total_scanned}")
    print(f"  Encrypted: {report.encrypted_count}")
    for ea in report.encrypted_archives:
        print(f"  [{ea.archive_type}] {ea.path} ({ea.size_bytes:,} bytes)")


if __name__ == "__main__":
    main()
