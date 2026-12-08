#!/usr/bin/env python3
"""PreToolUse hook: guards write_file / edit_file against immediate architecture violations."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from arch_common import (
    CONCURRENCY_SILENCE_RE,
    DOMAIN_FORBIDDEN_RE,
    FORBIDDEN_DIRS,
    IGNORE_MARKER_RE,
    TEST_FILE_RE,
    load_config,
)


def find_arch_root(path: Path, workspace_paths: list[str]) -> Path | None:
    candidates = [path.parent] + list(path.parents)
    ws_set = {Path(w).resolve() for w in workspace_paths}
    for d in candidates:
        if (d / ".arch-check.json").exists() or (d / "ARCHITECTURE.md").exists():
            return d
        for base in (d, d / "src"):
            hits = sum((base / name).is_dir() for name in ("app", "features", "core"))
            if hits >= 2:
                return d
        if d.resolve() in ws_set:
            break
    return None


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except Exception:
        print(json.dumps({"decision": "allow"}))
        return 0

    tool_call = payload.get("toolCall") or {}
    args = tool_call.get("args") or {}
    raw_path = args.get("Path") or args.get("path") or ""
    if not raw_path:
        print(json.dumps({"decision": "allow"}))
        return 0

    file_path = Path(raw_path)
    if not file_path.is_absolute():
        cwd = payload.get("cwd") or "."
        file_path = (Path(cwd) / file_path).resolve()

    arch_root = find_arch_root(file_path, payload.get("workspacePaths") or [])
    if arch_root is None:
        print(json.dumps({"decision": "allow"}))
        return 0

    cfg = load_config(arch_root)
    if cfg.get("enabled") is False:
        print(json.dumps({"decision": "allow"}))
        return 0

    try:
        rel = file_path.relative_to(arch_root)
    except ValueError:
        print(json.dumps({"decision": "allow"}))
        return 0

    rel_posix = rel.as_posix()
    for pat in cfg.get("ignorePaths") or []:
        if pat and pat.strip("/") in rel_posix:
            print(json.dumps({"decision": "allow"}))
            return 0

    parts = [p.lower() for p in rel.parts]
    is_test = bool(TEST_FILE_RE.search(file_path.name)) or any(
        p in ("tests", "test", "__tests__", "preview content") for p in parts[:-1]
    )

    reasons: list[str] = []

    # 1. F3 / F8: Forbidden grab-bag or kind folders in production source
    extra_allowed = {d.lower() for d in (cfg.get("allowFolders") or [])}
    if not is_test:
        for seg in parts[:-1]:
            if seg in FORBIDDEN_DIRS and seg not in extra_allowed:
                reasons.append(
                    f"[F3/F8] Forbidden folder '{seg}' in '{rel}'. "
                    "Use core/<technology> for shared tech, or place I/O contracts in Application / api/ contract files. "
                    "(If truly required by project convention, propose adding to .arch-check.json allowFolders.)"
                )
                break

    chunks: list[str] = []
    if isinstance(args.get("Content"), str):
        chunks.append(args["Content"])
    if isinstance(args.get("Replacement"), str):
        chunks.append(args["Replacement"])
    for edit in args.get("Edits") or []:
        if isinstance(edit, dict) and isinstance(edit.get("Replacement"), str):
            chunks.append(edit["Replacement"])
    written_text = "\n".join(chunks)

    if written_text and not is_test:
        # 2. R3: Domain purity
        if "features" in parts and "domain" in parts[:-1]:
            for line in written_text.splitlines():
                if IGNORE_MARKER_RE.search(line):
                    continue
                code_part = line.split("//", 1)[0].split("#", 1)[0]
                m = DOMAIN_FORBIDDEN_RE.search(code_part)
                if m:
                    reasons.append(
                        f"[R3 Domain] Forbidden async/IO/clock API '{m.group(0)}' in Domain file '{rel}'. "
                        "Domain must be synchronous pure calculation; pass time, settings, and data as values "
                        "(or add `// arch-ignore: R3 (<reason>)` if a verified exception)."
                    )
                    break

        # 3. R20: Concurrency checker silencing forms
        for line in written_text.splitlines():
            if IGNORE_MARKER_RE.search(line) or "R20:" in line or "reason:" in line:
                continue
            code_part = line.split("//", 1)[0]
            if CONCURRENCY_SILENCE_RE.search(code_part):
                reasons.append(
                    f"[R20 Concurrency] Silencing form detected in '{rel}': '{code_part.strip()}'. "
                    "Fix isolation at the owner, or document a verified exception with `// arch-ignore: R20 (<reason>)`."
                )
                break

    if reasons:
        print(json.dumps({"decision": "deny", "reason": "\n".join(reasons)}))
    else:
        print(json.dumps({"decision": "allow"}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
