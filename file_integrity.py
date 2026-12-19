#!/usr/bin/env python3
"""openvps-file-integrity: keep a checksum manifest and detect file drift.

  --init     hash the files under the given paths and write the manifest
  (default)  re-hash them and report changed, missing and new files

Useful for spotting a config file that someone edited on the box, a dropped
webshell, or a deploy that quietly changed a file. Exit code 1 on drift.
"""

import argparse
import fnmatch
import hashlib
import json
import os
import sys
from datetime import datetime, timezone

CHUNK = 65536


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            block = handle.read(CHUNK)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def matches_any(relative, patterns):
    for pattern in patterns:
        if fnmatch.fnmatch(relative, pattern) or fnmatch.fnmatch(os.path.basename(relative), pattern):
            return True
    return False


def walk_paths(paths, excludes, follow_links=False):
    """Yield (absolute path, relative-to-root key) for every regular file."""
    files = []
    seen = set()
    for entry in paths:
        absolute = os.path.abspath(entry)
        if os.path.isfile(absolute):
            candidates = [(absolute, os.path.basename(absolute), os.path.dirname(absolute))]
        elif os.path.isdir(absolute):
            candidates = []
            for directory, dirnames, filenames in os.walk(absolute, followlinks=follow_links):
                dirnames.sort()
                for name in sorted(filenames):
                    full = os.path.join(directory, name)
                    if os.path.islink(full) and not follow_links:
                        continue
                    rel = os.path.relpath(full, absolute)
                    candidates.append((full, rel, absolute))
        else:
            sys.stderr.write("openvps-file-integrity: %s does not exist, skipped\n" % entry)
            continue
        for full, rel, root in candidates:
            key = rel.replace(os.sep, "/")
            if matches_any(key, excludes):
                continue
            if key in seen:
                continue
            seen.add(key)
            files.append((full, key))
    return files


def build_manifest(paths, excludes):
    entries = []
    for full, key in walk_paths(paths, excludes):
        try:
            size = os.path.getsize(full)
            digest = sha256_file(full)
        except OSError as exc:
            sys.stderr.write("openvps-file-integrity: cannot read %s: %s\n"
                             % (full, exc.strerror))
            continue
        entries.append({"path": key, "sha256": digest, "size": size})
    entries.sort(key=lambda item: item["path"])
    return {
        "version": 1,
        "created": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "files": entries,
    }


def load_manifest(path):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except OSError as exc:
        sys.stderr.write("openvps-file-integrity: cannot read %s: %s\n"
                         % (path, exc.strerror))
        raise SystemExit(2)
    except ValueError as exc:
        sys.stderr.write("openvps-file-integrity: %s is not valid JSON: %s\n"
                         % (path, exc))
        raise SystemExit(2)
    files = data.get("files") if isinstance(data, dict) else None
    if not isinstance(files, list):
        sys.stderr.write("openvps-file-integrity: %s has no files list\n" % path)
        raise SystemExit(2)
    return data


def verify(manifest, paths, excludes):
    recorded = {}
    for item in manifest["files"]:
        if isinstance(item, dict) and "path" in item and "sha256" in item:
            recorded[str(item["path"])] = item
    by_key = {key: full for full, key in walk_paths(paths, excludes)}

    results = {"ok": [], "changed": [], "missing": [], "new": []}
    for key in sorted(recorded):
        item = recorded[key]
        if key not in by_key:
            results["missing"].append({"path": key, "expected": item["sha256"]})
            continue
        try:
            digest = sha256_file(by_key[key])
        except OSError as exc:
            results["changed"].append({"path": key, "reason": "unreadable: %s" % exc.strerror})
            continue
        if digest == item["sha256"]:
            results["ok"].append({"path": key})
        else:
            results["changed"].append({
                "path": key,
                "expected": item["sha256"],
                "actual": digest,
            })
    for key in sorted(by_key):
        if key not in recorded:
            results["new"].append({"path": key})
    return results


def render_text(results, manifest_path, strict_new):
    out = ["openvps-file-integrity", "  manifest: %s" % manifest_path, ""]
    counts = {name: len(results[name]) for name in ("ok", "changed", "missing", "new")}
    for item in results["changed"]:
        if "reason" in item:
            out.append("CHANGED  %s (%s)" % (item["path"], item["reason"]))
        else:
            out.append("CHANGED  %s" % item["path"])
            out.append("         expected %s" % item["expected"][:16])
            out.append("         actual   %s" % item["actual"][:16])
    for item in results["missing"]:
        out.append("MISSING  %s" % item["path"])
    for item in results["new"]:
        out.append("NEW      %s" % item["path"])
    if out[-1] != "":
        out.append("")
    out.append("summary: %d ok, %d changed, %d missing, %d new"
               % (counts["ok"], counts["changed"], counts["missing"], counts["new"]))
    drift = counts["changed"] + counts["missing"] + (counts["new"] if strict_new else 0)
    if drift:
        out.append("DRIFT: %d file%s differ from the manifest"
                   % (drift, "" if drift == 1 else "s"))
    else:
        out.append("OK: every recorded file matches")
    return "\n".join(out)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="openvps-file-integrity",
        description="Record and verify checksums of files.",
    )
    parser.add_argument("--init", action="store_true",
                        help="write the manifest from the current files")
    parser.add_argument("--manifest", default="integrity.json",
                        help="manifest file (default: integrity.json)")
    parser.add_argument("--exclude", action="append", metavar="GLOB", default=[],
                        help="skip paths matching this glob (repeatable)")
    parser.add_argument("--strict-new", action="store_true",
                        help="treat new files as drift")
    parser.add_argument("--json", action="store_true", help="JSON output")
    parser.add_argument("paths", nargs="+", help="files or directories to cover")
    opts = parser.parse_args(argv)

    if opts.init:
        manifest = build_manifest(opts.paths, opts.exclude)
        directory = os.path.dirname(os.path.abspath(opts.manifest))
        if directory and not os.path.isdir(directory):
            os.makedirs(directory, exist_ok=True)
        with open(opts.manifest, "w", encoding="utf-8") as handle:
            json.dump(manifest, handle, indent=2, sort_keys=True)
            handle.write("\n")
        if opts.json:
            print(json.dumps({"manifest": opts.manifest, "files": len(manifest["files"]),
                              "created": manifest["created"]}, indent=2))
        else:
            print("wrote %s with %d file%s"
                  % (opts.manifest, len(manifest["files"]),
                     "" if len(manifest["files"]) == 1 else "s"))
        return 0

    manifest = load_manifest(opts.manifest)
    results = verify(manifest, opts.paths, opts.exclude)
    drift = (len(results["changed"]) + len(results["missing"])
             + (len(results["new"]) if opts.strict_new else 0))

    if opts.json:
        print(json.dumps({
            "manifest": opts.manifest,
            "created": manifest.get("created"),
            "ok": drift == 0,
            "drift": drift,
            "counts": {name: len(results[name]) for name in results},
            "changed": results["changed"],
            "missing": results["missing"],
            "new": results["new"],
        }, indent=2))
    else:
        print(render_text(results, opts.manifest, opts.strict_new))

    return 1 if drift else 0


if __name__ == "__main__":
    sys.exit(main())
