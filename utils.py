"""Small helpers: sizes, names, Drive IDs, /mirror argument parsing."""
import os
import re
import shlex


def human_size(num):
    num = float(num or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(num) < 1024 or unit == "TB":
            return f"{num:.2f} {unit}" if unit != "B" else f"{int(num)} B"
        num /= 1024
    return f"{num:.2f} TB"


def human_time(seconds):
    seconds = int(max(0, seconds or 0))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}h {m}m {s}s"
    if m:
        return f"{m}m {s}s"
    return f"{s}s"


def progress_bar(percent, width=14):
    filled = int(width * max(0.0, min(100.0, percent)) / 100)
    return "█" * filled + "░" * (width - filled)


def safe_filename(name, fallback="file"):
    name = (name or "").strip()
    # Keep only the final path component and strip characters Drive/OS dislike.
    name = os.path.basename(name.replace("\\", "/"))
    name = re.sub(r'[\x00-\x1f<>:"|?*]', "_", name).strip(" .")
    return name or fallback


def extract_drive_id(value):
    """Accept a raw ID, 'root', or a Drive folder/file link."""
    value = (value or "").strip()
    if not value or value == "root":
        return value or "root"
    match = re.search(r"/folders/([A-Za-z0-9_-]+)", value)
    if match:
        return match.group(1)
    match = re.search(r"[?&]id=([A-Za-z0-9_-]+)", value)
    if match:
        return match.group(1)
    match = re.search(r"/d/([A-Za-z0-9_-]+)", value)
    if match:
        return match.group(1)
    return value


def parse_mirror_args(text):
    """
    Parse: /mirror [-n new name.ext] [-id folder_id_or_link]
    Returns (new_name, drive_id). Both may be empty strings.
    """
    text = (text or "").strip()
    # Drop the command itself (/mirror, /m, /mirror@BotName ...)
    text = re.sub(r"^/\S+\s*", "", text)
    new_name = ""
    drive_id = ""
    if not text:
        return new_name, drive_id
    try:
        parts = shlex.split(text)
    except ValueError:
        parts = text.split()
    i = 0
    while i < len(parts):
        part = parts[i]
        if part in ("-n", "-name") and i + 1 < len(parts):
            # Name may contain spaces until the next flag.
            name_parts = []
            i += 1
            while i < len(parts) and parts[i] not in ("-id", "-n", "-name"):
                name_parts.append(parts[i])
                i += 1
            new_name = " ".join(name_parts)
            continue
        if part == "-id" and i + 1 < len(parts):
            drive_id = extract_drive_id(parts[i + 1])
            i += 2
            continue
        i += 1
    return safe_filename(new_name) if new_name else "", drive_id
