import codecs
import locale


def _cjk_count(text):
    return sum(1 for char in text if "\u4e00" <= char <= "\u9fff")


def _looks_like_gbk_decoded_as_utf8(text):
    non_ascii = [char for char in text if ord(char) > 127]
    if not non_ascii or _cjk_count(text):
        return False
    return any(
        char == "\ufffd"
        or 0x0080 <= ord(char) <= 0x06FF
        or 0x1E00 <= ord(char) <= 0x1EFF
        for char in non_ascii
    )


def decode_output(value):
    """Decode subprocess/SSH/WinRM output across UTF-8 and Chinese Windows code pages."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    raw = bytes(value)
    if not raw:
        return ""
    if raw.startswith(codecs.BOM_UTF8):
        return raw[len(codecs.BOM_UTF8):].decode("utf-8", errors="replace").strip()
    if raw.startswith(codecs.BOM_UTF16_LE):
        return raw[len(codecs.BOM_UTF16_LE):].decode("utf-16-le", errors="replace").strip()
    if raw.startswith(codecs.BOM_UTF16_BE):
        return raw[len(codecs.BOM_UTF16_BE):].decode("utf-16-be", errors="replace").strip()

    # UTF-16 redirected output contains many NUL bytes and would otherwise decode as UTF-8 with NULs.
    if len(raw) >= 4 and raw.count(b"\x00") >= len(raw) // 4:
        encoding = "utf-16-le" if raw[1:2] == b"\x00" else "utf-16-be"
        try:
            return raw.decode(encoding).strip()
        except UnicodeDecodeError:
            pass

    candidates = ["utf-8", "gb18030", "cp936"]
    preferred = locale.getpreferredencoding(False)
    if preferred:
        candidates.append(preferred)

    seen = set()
    first_utf8 = None
    for encoding in candidates:
        key = encoding.lower()
        if key in seen:
            continue
        seen.add(key)
        try:
            decoded = raw.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
        if encoding.lower() in ("utf-8", "utf8"):
            first_utf8 = decoded
            if not _looks_like_gbk_decoded_as_utf8(decoded):
                return decoded.strip()
            continue
        if first_utf8 is not None and _cjk_count(decoded) > _cjk_count(first_utf8):
            return decoded.strip()
        if first_utf8 is None:
            return decoded.strip()

    if first_utf8 is not None:
        return first_utf8.strip()
    return raw.decode("utf-8", errors="replace").strip()
