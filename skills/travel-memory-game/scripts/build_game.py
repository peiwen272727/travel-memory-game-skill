#!/usr/bin/env python3
"""Scan a local photo folder or build a single-file, offline travel memory game."""

from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import math
import os
from pathlib import Path, PureWindowsPath
import re
import stat
import sys
import tempfile
import warnings
from datetime import datetime

try:
    from PIL import Image, ImageOps
except ImportError:
    sys.exit("Pillow is required. Install it with: python -m pip install Pillow")

ASSETS = Path(__file__).resolve().parent.parent / "assets"
SUPPORTED = {".jpg", ".jpeg", ".png", ".webp"}
FORMATS = ("JPEG", "PNG", "WEBP")
TOKENS = ("__GAME_STYLE__", "__GAME_CODE__", "__TRIP_JSON__")
HTML_STAMP = b"<!-- travel-memory-game:sha256="
MAX_EDGE = 2048


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def stable_id(prefix: str, value: dict) -> str:
    canonical = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return prefix + "-" + digest(canonical.encode("ascii"))[:24]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def linked(path: Path) -> bool:
    """Treat Windows directory junctions and reparse points as links, too."""
    info = path.lstat()
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def photo_path(base: Path, src: str) -> Path:
    # Validate before resolving. Even a path that eventually resolves inside the
    # trip folder must not traverse a symlink, network share or parent segment.
    parts = src.split("/")
    valid = bool(src) and not re.search(r"[:\\\x00-\x1f\x7f]", src)
    valid = valid and all(
        part not in ("", ".", "..")
        and not part.endswith((" ", "."))
        and not PureWindowsPath(part).is_reserved()
        for part in parts
    )
    require(valid, f"Unsafe photo path {src!r}. Use a relative path like photos/view.jpg.")
    path = base
    for part in parts:
        path = path / part
        require(not linked(path), f"Linked photo or folder is not allowed: {src!r}")
    require(path.resolve(strict=True).is_relative_to(base), f"Photo escapes trip folder: {src!r}")
    require(path.is_file(), f"Expected a photo file: {src!r}")
    require(path.suffix.lower() in SUPPORTED, f"Use JPEG, PNG or WebP: {src!r}")
    return path


def gps_value(parts, ref, axes: str, maximum: int) -> float:
    if isinstance(ref, bytes):
        ref = ref.decode("ascii")
    ref = str(ref).strip("\x00 ").upper()
    require(ref in tuple(axes), "Missing GPS direction")
    degrees, minutes, seconds = (float(part) for part in parts)
    require(0 <= degrees <= maximum and 0 <= minutes < 60 and 0 <= seconds < 60, "Invalid GPS")
    decimal = degrees + minutes / 60 + seconds / 3600
    require(decimal <= maximum, "GPS out of range")
    return round(decimal if ref == axes[0] else -decimal, 7)


def read_metadata(img):
    """Malformed optional EXIF tags never make an otherwise valid photo unusable."""
    captured = None
    coords = None
    try:
        exif = img.getexif()
    except Exception:
        return None, None
    try:
        camera = exif.get_ifd(34665)
    except Exception:
        camera = {}
    for tags, key in ((camera, 36867), (exif, 36867), (camera, 36868), (exif, 306)):
        try:
            raw = tags.get(key)
            if isinstance(raw, bytes):
                raw = raw.decode("ascii")
            captured = datetime.strptime(raw.strip(" \x00"), "%Y:%m:%d %H:%M:%S")
            break
        except (AttributeError, ValueError, TypeError, UnicodeError):
            continue
    try:
        gps = exif.get_ifd(34853)
        lat = gps_value(gps[2], gps[1], "NS", 90)
        lon = gps_value(gps[4], gps[3], "EW", 180)
        coords = (lat, lon)
    except Exception:
        pass
    return captured, coords


def scan(folder: Path, base: Path) -> tuple[bytes, list[Path]]:
    require(folder.is_dir() and not linked(folder), "PHOTO_DIR must be a local, non-linked folder.")
    folder = folder.resolve(strict=True)
    require(folder.is_relative_to(base),
            "PHOTO_DIR must be in or below the draft's directory. "
            "For example: scan trip/photos --out trip/draft.json")
    items = []
    skipped = 0
    for root, dirs, files in os.walk(folder, followlinks=False):
        dirs[:] = sorted(d for d in dirs if not linked(Path(root) / d))
        for filename in files:
            entry = Path(root) / filename
            if entry.suffix.lower() not in SUPPORTED:
                continue
            src = entry.relative_to(base).as_posix()
            try:
                path = photo_path(base, src)
                with Image.open(path, formats=FORMATS) as img:
                    img.load()
                    captured, coords = read_metadata(img)
                items.append((src, captured, coords, path))
            except (OSError, ValueError, SyntaxError, Image.DecompressionBombError,
                    Image.DecompressionBombWarning) as exc:
                skipped += 1
                print(f"Skipping {src!r}: {exc}", file=sys.stderr)
    items.sort(key=lambda item: (item[1] is None, item[1], Path(item[0]).name.casefold(), item[0]))
    stops = []
    for i, (src, captured, coords, _) in enumerate(items, 1):
        stop = {"name": f"Stop {i}", "photos": [{"src": src, "kind": "memory"}]}
        if captured is not None:
            stop["day"] = captured.date().isoformat()
        if coords is not None:
            stop.update(lat=coords[0], lon=coords[1], confidence="approximate")
        else:
            stop["confidence"] = "unknown"
        stops.append(stop)
    draft = {"title": "My trip", "stops": stops}
    draft["id"] = stable_id("draft", draft)
    print(f"Scanned {len(items)} photos, skipped {skipped}. Review dates and locations before sharing.")
    return (json.dumps(draft, ensure_ascii=False, indent=2) + "\n").encode("utf-8"), [r[3] for r in items]


def jpeg_data(path: Path) -> str:
    try:
        with Image.open(path, formats=FORMATS) as src:
            src.load()
            photo = ImageOps.exif_transpose(src)
            photo.thumbnail((MAX_EDGE, MAX_EDGE), getattr(Image, "Resampling", Image).LANCZOS)
            # A fresh RGB surface strips metadata, including GPS, profiles and comments.
            rgb = Image.new("RGB", photo.size, "white")
            if "A" in photo.getbands() or "transparency" in photo.info:
                rgba = photo.convert("RGBA")
                rgb.paste(rgba, mask=rgba.getchannel("A"))
            else:
                rgb.paste(photo.convert("RGB"))
            output = io.BytesIO()
            rgb.save(output, "JPEG", quality=88, optimize=True)
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError,
            Image.DecompressionBombWarning) as exc:
        raise ValueError(f"Cannot process {path.name!r} as a photo: {exc}") from exc
    return "data:image/jpeg;base64," + base64.b64encode(output.getvalue()).decode("ascii")


def text_field(obj: dict, key: str, where: str, required=True) -> str:
    value = obj.get(key)
    require(isinstance(value, str) and (not required or value.strip()),
            f"{where}.{key} must be {'non-empty ' if required else ''}text.")
    return value


def optional_text(obj: dict, result: dict, where: str, *keys):
    for key in keys:
        if key in obj:
            result[key] = text_field(obj, key, where, required=False)


def point(lat, lon, where: str):
    for value, bound in ((lat, 90), (lon, 180)):
        require(type(value) in (float, int) and -bound <= value <= bound and math.isfinite(value),
                f"{where} needs a numeric latitude in [-90, 90] and longitude in [-180, 180].")
    return [lat, lon]


def validate(raw, base: Path):
    """Return a whitelist-only copy plus the local photos to embed in it."""
    require(isinstance(raw, dict), "trip.json must be a JSON object.")
    game = {"title": text_field(raw, "title", "trip"), "stops": []}
    optional_text(raw, game, "trip", "subtitle")
    require(isinstance(raw.get("stops"), list), "trip.stops must be an array. An empty array is valid.")
    ids = set()
    images = []
    for i, record in enumerate(raw["stops"]):
        where = f"stops[{i}]"
        require(isinstance(record, dict), f"{where} must be an object.")
        sid = text_field(record, "id", where) if "id" in record else f"stop-{i+1}"
        require(sid not in ids, f"Duplicate stop ID at {where}.")
        ids.add(sid)
        stop = {"id": sid, "name": text_field(record, "name", where), "photos": []}
        optional_text(record, stop, where, "day", "note")
        lat, lon = record.get("lat"), record.get("lon")
        positioned = lat is not None or lon is not None
        if positioned:
            stop["lat"], stop["lon"] = point(lat, lon, where)
        certainty = record.get("confidence", "approximate" if positioned else "unknown")
        require(certainty in ("confirmed", "approximate", "unknown"),
                f"{where}.confidence must be confirmed, approximate, or unknown.")
        require(positioned or certainty == "unknown", f"{where} needs coordinates for {certainty} confidence.")
        stop["confidence"] = certainty
        if "approach" in record:
            require(isinstance(record["approach"], list), f"{where}.approach must be an array.")
            stop["approach"] = []
            for j, pair in enumerate(record["approach"]):
                label = f"{where}.approach[{j}]"
                require(isinstance(pair, list) and len(pair) == 2, f"{label} must be [lat, lon].")
                stop["approach"].append(point(*pair, label))
        if "dialogue" in record:
            require(isinstance(record["dialogue"], list), f"{where}.dialogue must be an array.")
            stop["dialogue"] = []
            for j, line in enumerate(record["dialogue"]):
                label = f"{where}.dialogue[{j}]"
                require(isinstance(line, dict), f"{label} must be an object.")
                stop["dialogue"].append({key: text_field(line, key, label) for key in ("name", "text")})
        require(isinstance(record.get("photos"), list), f"{where}.photos must be an array.")
        for j, photo in enumerate(record["photos"]):
            label = f"{where}.photos[{j}]"
            require(isinstance(photo, dict), f"{label} must be an object.")
            src = text_field(photo, "src", label)
            local = photo_path(base, src)
            kind = photo.get("kind", "memory")
            require(kind in ("memory", "street", "inside"), f"{label}.kind must be memory, street, or inside.")
            data = {"src": src, "kind": kind}
            optional_text(photo, data, label, "caption")
            stop["photos"].append(data)
            images.append((data, local))
        game["stops"].append(stop)
    game["id"] = text_field(raw, "id", "trip") if "id" in raw else stable_id("trip", game)
    return game, images


def build(manifest: Path) -> tuple[bytes, list[Path]]:
    require(manifest.is_file() and not linked(manifest), "Choose a regular, non-linked JSON manifest.")
    base = manifest.resolve(strict=True).parent
    raw = json.loads(manifest.read_text(encoding="utf-8-sig"))
    game, images = validate(raw, base)
    assets = [ASSETS / filename for filename in ("template.html", "game.css", "game.js")]
    template, css, js = (asset.read_text(encoding="utf-8-sig") for asset in assets)
    for token in TOKENS:
        require(template.count(token) == 1, f"template.html needs exactly one {token} placeholder.")
    require("</script" not in js.lower() and "</style" not in css.lower(),
            "Inline assets cannot contain a literal closing script or style tag.")
    encoded = {}
    for photo, path in images:
        if path not in encoded:
            encoded[path] = jpeg_data(path)
        photo["src"] = encoded[path]
    # Treat JSON as data, even if a title includes a closing tag, U+2028 or a
    # template marker. One replacement pass also leaves JS backslashes intact.
    payload = json.dumps(game, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
    payload = payload.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    values = dict(zip(TOKENS, (css, js, payload)))
    text = re.sub("|".join(TOKENS), lambda match: values[match.group()], template)
    body = (text + "\n").encode("utf-8")
    stamp = HTML_STAMP + digest(body).encode("ascii") + b" -->\n"
    return body + stamp, [manifest, *assets, *encoded]


def is_generated(path: Path, scan_mode: bool) -> bool:
    """Protect manifests edited after scanning and unrelated preexisting files."""
    data = path.read_bytes()
    if scan_mode:
        try:
            raw = json.loads(data.decode("utf-8"))
            if not isinstance(raw, dict):
                return False
            marker = raw.pop("id", None)
            return marker == stable_id("draft", raw)
        except (UnicodeError, ValueError, RecursionError):
            return False
    body, marker, tail = data.rpartition(HTML_STAMP)
    return bool(marker) and tail == digest(body).encode("ascii") + b" -->\n"


def output_path(path: Path, force: bool, scan_mode: bool) -> Path:
    suffix = ".json" if scan_mode else ".html"
    require(path.suffix.lower() == suffix, f"Output filename must end with {suffix}.")
    require(":" not in path.name and not PureWindowsPath(path.name).is_reserved(), "Invalid output filename.")
    result = path.parent.resolve() / path.name
    if os.path.lexists(result):
        require(not linked(result) and result.is_file() and result.stat().st_nlink == 1,
                "Refusing to replace a link, directory or shared file.")
        require(force, f"Output exists: {result}. Choose another name or use --force for unchanged generated output.")
        require(is_generated(result, scan_mode), "Refusing to replace an edited or unrecognized file. Choose another name.")
    return result


def save(path: Path, data: bytes, inputs: list[Path], force: bool, scan_mode: bool):
    require(all(path != p.resolve() for p in inputs), "An output cannot replace an input.")
    path.parent.mkdir(parents=True, exist_ok=True)
    if not os.path.lexists(path):
        with path.open("xb") as output:
            try:
                output.write(data)
                output.flush()
            except OSError:
                output.close()
                path.unlink(missing_ok=True)
                raise
        return
    # Never truncate the previous generated file on a failed write.
    temporary = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    try:
        with temporary:
            temporary.write(data)
        output_path(path, force, scan_mode)
        os.replace(temporary.name, path)
    finally:
        Path(temporary.name).unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name, kind, description in (
        ("scan", "PHOTO_DIR", "Create a draft JSON manifest from local photos."),
        ("build", "TRIP_JSON", "Embed a manifest and local photos in one offline HTML file."),
    ):
        cmd = commands.add_parser(name, help=description, description=description)
        cmd.add_argument("source", type=Path, metavar=kind)
        cmd.add_argument("--out", type=Path, required=True, help="Destination file")
        cmd.add_argument("--force", action="store_true", help="Replace unchanged output generated by this command")
    args = parser.parse_args()
    scanning = args.command == "scan"
    try:
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        target = output_path(args.out, args.force, scanning)
        result, inputs = scan(args.source, target.parent) if scanning else build(args.source)
        save(target, result, inputs, args.force, scanning)
    except (OSError, ValueError, RuntimeError, OverflowError, UnicodeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(f"Wrote {target} ({len(result):,} bytes).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
