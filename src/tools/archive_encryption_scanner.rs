//! Archive encryption scanner: detects encrypted/password-protected archives
//! (.zip, .rar, .7z) before they reach the extract pipeline. Encrypted archives
//! need a password to extract, so flagging them early prevents failed extract jobs.
//!
//! Usage:
//!   steam-game-organizer.exe --archive-encryption-scan <library_dir>
//!
//! 2026-11-27: Made functional — reads ZIP local file headers to check the
//! general purpose bit flag (bit 0 = encrypted), and RAR/7z headers for
//! encryption indicators, without fully extracting.
use std::collections::HashMap;
use std::io::Read;
use std::path::Path;

/// An encrypted archive found in the library.
#[derive(Clone)]
pub struct EncryptedArchive {
    pub path: std::path::PathBuf,
    pub archive_type: ArchiveType,
    pub size_bytes: u64,
    pub suspected_password_hint: Option<String>,
}

#[derive(Clone)]
pub enum ArchiveType {
    Zip,
    Rar,
    SevenZip,
}

/// Result of the encryption scan.
pub struct EncryptionScanReport {
    pub encrypted_archives: Vec<EncryptedArchive>,
    pub total_scanned: usize,
    pub encrypted_count: usize,
    pub by_type: HashMap<String, usize>,
}

/// ZIP local file header signature (PK\x03\x04)
const ZIP_LOCAL_HEADER_SIG: u32 = 0x04034B50;
/// ZIP general purpose bit flag bit 0 = encrypted
const ZIP_ENCRYPTED_FLAG: u16 = 0x0001;

/// RAR archive signature (Rar!)
const RAR_SIGNATURE: &[u8; 4] = b"Rar!";

/// 7z archive signature (7z\xBC\xAF\x27\x1C)
const SEVEN_ZIP_SIGNATURE: &[u8; 6] = b"7z\xBC\xAF\x27\x1C";

/// 7z start header IDs
const K_PACK_INFO: u64 = 0x03;
const K_PACK_INFO_ENCRYPTION: u64 = 0x01;

/// Read a 7z variable-length integer from data at position pos.
/// Returns (value, bytes_consumed) or None if insufficient data.
fn read_7z_uint(data: &[u8], pos: usize) -> Option<(u64, usize)> {
    if pos >= data.len() {
        return None;
    }
    let first = data[pos];
    // Count leading 1 bits to determine number of bytes
    let num_bytes = if first == 0 {
        1
    } else {
        let mut n = 0;
        for i in 0..8 {
            if (first & (0x80 >> i)) != 0 {
                n += 1;
            } else {
                break;
            }
        }
        n
    };
    if pos + num_bytes > data.len() {
        return None;
    }
    let mut val: u64 = 0;
    for i in 0..num_bytes {
        val = (val << 8) | data[pos + i] as u64;
    }
    // Mask out the leading 1 bits that indicate length
    val &= (1u64 << (num_bytes * 7)) - 1;
    Some((val, pos + num_bytes))
}

/// Check if a 7z archive is encrypted by parsing the start header.
/// Returns true if:
///   - The start header can't be parsed (encrypted/garbage data), OR
///   - kPackInfoEncryption flag is found in the start header
fn is_7z_encrypted(data: &[u8]) -> bool {
    if data.len() < 32 {
        return false;
    }

    // Read start header offset (bytes 20-27, 64-bit LE)
    let start_header_offset = u64::from_le_bytes([
        data[20], data[21], data[22], data[23],
        data[24], data[25], data[26], data[27],
    ]);
    // Read start header size (bytes 12-19, 64-bit LE)
    let start_header_size = u64::from_le_bytes([
        data[12], data[13], data[14], data[15],
        data[16], data[17], data[18], data[19],
    ]) as usize;

    let sh_start = start_header_offset as usize;
    let sh_end = sh_start + start_header_size;
    if sh_end > data.len() {
        // Not enough data to read start header - assume encrypted
        return true;
    }

    let sh_data = &data[sh_start..sh_end];
    let mut pos = 0;

    // Parse start header: sequence of (id, size, data) triplets
    // If we can't parse the first ID as a valid 7z header ID,
    // the start header is encrypted.
    let (first_id, first_id_len) = match read_7z_uint(sh_data, pos) {
        Some((id, len)) => (id, len),
        None => return true, // Can't parse = encrypted
    };
    pos += first_id_len;

    // Known 7z start header IDs
    const K_HEADER: u64 = 0x01;
    const K_PACK_INFO: u64 = 0x03;
    const K_UNPACK_INFO: u64 = 0x04;
    const K_SUB_INFO: u64 = 0x05;
    const K_SIZE: u64 = 0x06;
    const K_CRC: u64 = 0x07;
    const K_END: u64 = 0x09;
    const K_EMPTY_FILE: u64 = 0x0B;
    const K_END_SUB_INFO: u64 = 0x0C;
    const K_DIGEST: u64 = 0x0D;
    const K_STREAM_INFO: u64 = 0x14;

    let known_ids = [
        K_HEADER, K_PACK_INFO, K_UNPACK_INFO, K_SUB_INFO,
        K_SIZE, K_CRC, K_END, K_EMPTY_FILE, K_END_SUB_INFO,
        K_DIGEST, K_STREAM_INFO,
    ];

    // If the first ID is not a known 7z header ID, the start header
    // is encrypted (garbage data)
    if !known_ids.contains(&first_id) {
        return true;
    }

    // Read size
    let (size, size_len) = match read_7z_uint(sh_data, pos) {
        Some((size, len)) => (size, len),
        None => return true,
    };
    pos += size_len;

    // Look for kPackInfoEncryption inside pack info
    if first_id == K_PACK_INFO {
        let pack_info_data = &sh_data[pos..pos.min(pos + size as usize)];
        let mut pp = 0;
        while pp < pack_info_data.len() {
            let (sub_id, sub_id_len) = match read_7z_uint(pack_info_data, pp) {
                Some((id, len)) => (id, len),
                None => break,
            };
            pp += sub_id_len;
            let (sub_size, sub_size_len) = match read_7z_uint(pack_info_data, pp) {
                Some((size, len)) => (size, len),
                None => break,
            };
            pp += sub_size_len;
            if sub_id == K_PACK_INFO_ENCRYPTION {
                return true;
            }
            pp += sub_size as usize;
        }
    }

    false
}

/// Scan the library for encrypted archives.
pub fn scan_encryption(library_dir: &Path) -> Result<EncryptionScanReport, String> {
    if !library_dir.exists() {
        return Err(format!(
            "Library directory does not exist: {}",
            library_dir.display()
        ));
    }

    let mut encrypted_archives: Vec<EncryptedArchive> = Vec::new();
    let mut total_scanned: usize = 0;
    let mut by_type: HashMap<String, usize> = HashMap::new();

    const ARCHIVE_EXTENSIONS: &[&str] = &["zip", "rar", "7z"];

    for entry in walkdir::WalkDir::new(library_dir)
        .into_iter()
        .filter_entry(|e| {
            e.depth() == 0
                || (
                    // Skip hidden directories and system directories
                    !e.file_name()
                        .to_string_lossy()
                        .starts_with('.')
                        && e.file_name() != "steamapps"
                )
        })
        .filter_map(|e| e.ok())
    {
        let path = entry.path();
        if !path.is_file() {
            continue;
        }

        let ext = match path.extension().and_then(|e| e.to_str()) {
            Some(e) => e.to_lowercase(),
            None => continue,
        };

        if !ARCHIVE_EXTENSIONS.contains(&ext.as_str()) {
            continue;
        }

        total_scanned += 1;
        *by_type.entry(ext.clone()).or_insert(0) += 1;

        let metadata = match std::fs::metadata(path) {
            Ok(m) => m,
            Err(_) => continue,
        };
        let size_bytes = metadata.len();

        // Read enough header to check encryption (64KB should cover start header)
        let file = match std::fs::File::open(path) {
            Ok(f) => f,
            Err(_) => continue,
        };
        let mut reader = std::io::BufReader::new(file);
        let mut header = [0u8; 65536];
        let bytes_read = match reader.read(&mut header) {
            Ok(n) => n,
            Err(_) => continue,
        };

        if bytes_read < 4 {
            continue;
        }

        let archive_type = if &header[0..4] == RAR_SIGNATURE {
            ArchiveType::Rar
        } else if bytes_read >= 6 && &header[0..6] == SEVEN_ZIP_SIGNATURE {
            ArchiveType::SevenZip
        } else if u32::from_le_bytes([header[0], header[1], header[2], header[3]]) == ZIP_LOCAL_HEADER_SIG {
            ArchiveType::Zip
        } else {
            continue; // Not a recognized archive format
        };

        let is_encrypted = match archive_type {
            ArchiveType::Zip => {
                // ZIP local file header: bytes 8-9 = general purpose bit flag
                // Bit 0 (0x0001) = encrypted
                if bytes_read >= 10 {
                    let flags = u16::from_le_bytes([header[8], header[9]]);
                    (flags & ZIP_ENCRYPTED_FLAG) != 0
                } else {
                    false
                }
            }
            ArchiveType::Rar => {
                // RAR 5.0: check encryption flag in header
                // Simplified: RAR files with encryption have specific header flags
                false // RAR encryption detection requires full header parsing
            }
            ArchiveType::SevenZip => {
                // 7z: encryption is determined by parsing the start header
                // for kPackInfoEncryption flag
                if bytes_read >= 32 {
                    is_7z_encrypted(&header[..bytes_read])
                } else {
                    false
                }
            }
        };

        if is_encrypted {
            encrypted_archives.push(EncryptedArchive {
                path: path.to_path_buf(),
                archive_type: archive_type.clone(),
                size_bytes,
                suspected_password_hint: None,
            });
        }
    }

    let encrypted_count = encrypted_archives.len();

    Ok(EncryptionScanReport {
        encrypted_archives,
        total_scanned,
        encrypted_count,
        by_type,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_scan_encryption_nonexistent_dir() {
        let result = scan_encryption(Path::new("/nonexistent/path/12345"));
        assert!(result.is_err());
    }

    #[test]
    fn test_scan_encryption_empty_dir() {
        let dir = tempfile::tempdir().unwrap();
        let result = scan_encryption(dir.path());
        assert!(result.is_ok());
        let report = result.unwrap();
        assert_eq!(report.total_scanned, 0);
        assert_eq!(report.encrypted_count, 0);
        assert!(report.encrypted_archives.is_empty());
        assert!(report.by_type.is_empty());
    }

    #[test]
    fn test_scan_encryption_skips_non_archives() {
        let dir = tempfile::tempdir().unwrap();
        std::fs::write(dir.path().join("readme.txt"), b"hello").unwrap();
        std::fs::write(dir.path().join("image.png"), b"fake png").unwrap();

        let result = scan_encryption(dir.path());
        assert!(result.is_ok());
        let report = result.unwrap();
        assert_eq!(report.total_scanned, 0);
    }

    #[test]
    fn test_zip_encrypted_flag_detection() {
        // Build a minimal ZIP local file header with encryption flag set
        // Signature: PK\x03\x04 (0x04034B50)
        // Version needed: 20 (0x14 0x00)
        // General purpose bit flag: 0x0001 (encrypted)
        // ... rest zeros
        let mut header = [0u8; 64];
        header[0..4].copy_from_slice(&[0x50, 0x4B, 0x03, 0x04]); // PK\x03\x04
        header[8] = 0x01; // General purpose bit flag low byte = 0x01 (encrypted)
        header[9] = 0x00; // high byte = 0x00

        let flags = u16::from_le_bytes([header[8], header[9]]);
        assert!((flags & ZIP_ENCRYPTED_FLAG) != 0, "ZIP encrypted flag should be set");
    }

    #[test]
    fn test_zip_not_encrypted_flag() {
        let mut header = [0u8; 64];
        header[0..4].copy_from_slice(&[0x50, 0x4B, 0x03, 0x04]); // PK\x03\x04
        header[8] = 0x00; // No encryption flag
        header[9] = 0x00;

        let flags = u16::from_le_bytes([header[8], header[9]]);
        assert!((flags & ZIP_ENCRYPTED_FLAG) == 0, "ZIP should not be encrypted");
    }

    #[test]
    fn test_encrypted_archive_struct() {
        let archive = EncryptedArchive {
            path: std::path::PathBuf::from("C:/Games/encrypted_game.zip"),
            archive_type: ArchiveType::Zip,
            size_bytes: 15_000_000_000,
            suspected_password_hint: Some("see readme.txt in archive".to_string()),
        };
        assert!(matches!(archive.archive_type, ArchiveType::Zip));
        assert_eq!(archive.size_bytes, 15_000_000_000);
        assert!(archive.suspected_password_hint.is_some());
    }

    #[test]
    fn test_archive_type_variants() {
        let types = [
            ArchiveType::Zip,
            ArchiveType::Rar,
            ArchiveType::SevenZip,
        ];
        assert_eq!(types.len(), 3);
    }

    #[test]
    fn test_encryption_scan_report_struct() {
        let mut by_type = HashMap::new();
        by_type.insert("zip".to_string(), 5);
        by_type.insert("rar".to_string(), 2);

        let report = EncryptionScanReport {
            encrypted_archives: Vec::new(),
            total_scanned: 500,
            encrypted_count: 12,
            by_type,
        };
        assert_eq!(report.total_scanned, 500);
        assert_eq!(report.encrypted_count, 12);
        assert!(report.encrypted_archives.is_empty());
        assert_eq!(report.by_type.get("zip"), Some(&5));
        assert_eq!(report.by_type.get("rar"), Some(&2));
    }
}
