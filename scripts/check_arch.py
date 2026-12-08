#!/usr/bin/env python3
"""Architecture boundary checker + semi-automatic evolution detector for jay-architecture plugin.

Modes:
1. CLI mode: `python3 check_arch.py --root /path/to/project [--changed-only]`
2. PostInvocation hook mode: reads Antigravity hook JSON on stdin, runs incremental checks,
   returns `force_continue` on real violations, and emits structured evolution proposals when:
   - The exact same violation repeats across consecutive retries (possible false positive / project convention)
   - New `// arch-ignore:` escape hatches are added
   - A project-native checker (atlas / check:arch) is detected but not wired in `.arch-check.json`
"""

from __future__ import annotations

import argparse
import collections
import hashlib
import json
import os
import re
import subprocess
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

EXEMPT_ROOT_DIRS = {
    "resources", "res", "assets", "assets.xcassets", "preview content",
    "tests", "test", "__tests__", "scripts", "docs", "node_modules", ".git", ".agents", ".build", "dist", "build",
}
DEFAULT_ENTRY_PATTERNS = ("entry", "factory", "assembly", "component", "create", "make", "wiring", "di")
SOURCE_EXTS = {".ts", ".tsx", ".js", ".jsx", ".swift", ".kt", ".py"}

TS_IMPORT_RE = re.compile(
    r"""(?:import|export)\s+(?:type\s+)?(?:[^"']+?\s+from\s+)?["']([^"']+)["']"""
)
KT_IMPORT_RE = re.compile(r"^\s*import\s+([A-Za-z0-9_.]+)", re.M)
PY_IMPORT_RE = re.compile(r"^\s*(?:from\s+([A-Za-z0-9_.]+)\s+import|import\s+([A-Za-z0-9_.]+))", re.M)

DTO_BOILERPLATE_RE = re.compile(
    r"^(?:"
    r"(?:public|private|internal|fileprivate|open|readonly|val|var|let|final|static)\s+"
    r"(?:(?:let|var|val|readonly)\s+)?[A-Za-z_][A-Za-z0-9_]*\s*:\s*[^=]+;?"
    r"|(?:self|this)\.[A-Za-z_][A-Za-z0-9_]*\s*=\s*[A-Za-z_][A-Za-z0-9_]*;?"
    r"|(?:public|internal|private)?\s*init\s*\([^)]*\)?\s*\{?"
    r"|[A-Za-z_][A-Za-z0-9_]*\s*:\s*[^=(),]+,?"
    r"|\)\s*\{?"
    r")$"
)
EMPTY_CATCH_RE = re.compile(r"catch\s*(?:\([^)]*\))?\s*\{\s*\}")
SWIFT_TRY_OPT_RE = re.compile(r"\btry\?")

SWIFT_TOP_DECL_RE = re.compile(
    r"^(?!private\b|fileprivate\b)(?:(?:public|internal|open|final|indirect|nonisolated|@MainActor)\s+)*"
    r"(?:class|struct|enum|protocol|actor|typealias|func|let|var)\s+([A-Za-z_][A-Za-z0-9_]*)\b"
)
SWIFT_EXT_RE = re.compile(
    r"^(?!\s*(?:private|fileprivate)\b)\s*(?:(?:public|internal|@MainActor)\s+)*extension\s+([A-Za-z_][A-Za-z0-9_]*)\s*([^{]*)\{",
    re.M,
)
PLATFORM_EXT_TYPES = {
    "String", "Int", "Double", "Float", "Bool", "Date", "Data", "URL", "Array",
    "Dictionary", "Set", "View", "Color", "Font", "Image", "UIView", "UIViewController",
}


def strip_comments_and_strings(text: str) -> str:
    text = re.sub(r"/\*[\s\S]*?\*/", " ", text)
    text = re.sub(r"//.*", " ", text)
    text = re.sub(r'"(?:\\.|[^"\\])*"', '""', text)
    text = re.sub(r"'(?:\\.|[^'\\])*'", "''", text)
    return text


def extract_swift_top_level_symbols(text: str) -> list[str]:
    """Extract non-private top-level declarations at brace depth 0."""
    symbols: list[str] = []
    cleaned = strip_comments_and_strings(text)
    depth = 0
    for line in cleaned.splitlines():
        if depth == 0 and not line[:1].isspace():
            m = SWIFT_TOP_DECL_RE.match(line.strip())
            if m:
                symbols.append(m.group(1))
        depth += line.count("{") - line.count("}")
        if depth < 0:
            depth = 0
    return symbols


def find_source_roots(project_root: Path, cfg: dict) -> list[Path]:
    if isinstance(cfg.get("roots"), list) and cfg["roots"]:
        out = []
        for r in cfg["roots"]:
            p = (project_root / r).resolve()
            if p.is_dir():
                out.append(p)
        return out

    found: list[Path] = []
    # Check root and common 1-4 level source roots (src/, Sources/<App>/, app/src/main/kotlin/...)
    queue: list[tuple[Path, int]] = [(project_root, 0)]
    seen: set[Path] = set()
    while queue:
        cur, depth = queue.pop(0)
        if cur in seen or depth > 8:
            continue
        seen.add(cur)
        hits = sum((cur / name).is_dir() for name in ("app", "features", "core"))
        if hits >= 2:
            found.append(cur)
            continue
        try:
            for child in sorted(cur.iterdir()):
                if child.is_dir() and child.name.lower() not in EXEMPT_ROOT_DIRS and not child.name.startswith("."):
                    queue.append((child, depth + 1))
        except OSError:
            continue
    return found


def get_git_changed_files(project_root: Path) -> set[Path] | None:
    """Return absolute paths of modified/untracked files if inside a git repo, else None."""
    try:
        inside = subprocess.run(
            ["git", "-C", str(project_root), "rev-parse", "--is-inside-work-tree"],
            text=True, capture_output=True, timeout=3,
        )
        if inside.returncode != 0:
            return None
        status = subprocess.run(
            ["git", "-C", str(project_root), "status", "--porcelain"],
            text=True, capture_output=True, timeout=3,
        )
        if status.returncode != 0:
            return None
        changed: set[Path] = set()
        for line in status.stdout.splitlines():
            if len(line) < 4:
                continue
            raw = line[3:].strip()
            if " -> " in raw:
                raw = raw.split(" -> ", 1)[1]
            p = (project_root / raw).resolve()
            if p.is_file():
                changed.add(p)
        return changed
    except Exception:
        return None


def classify(rel: Path, entry_patterns: tuple[str, ...]) -> tuple[str, str, str]:
    parts = [p.lower() for p in rel.parts]
    if not parts:
        return ("other", "", "")
    if parts[0] == "app":
        return ("app", "", "app")
    if parts[0] == "core":
        sub = parts[1] if len(parts) >= 3 else "misc"
        return ("core", sub, sub)
    if parts[0] == "features" and len(parts) >= 3:
        feat = parts[1]
        layer = parts[2]
        if layer == "api":
            fname = rel.name.lower()
            if any(tok in fname for tok in entry_patterns):
                return ("feature", feat, "api_entry")
            return ("feature", feat, "api_contract")
        return ("feature", feat, layer)
    return ("other", "", "")


def classify_dotted_path(dotted: str, entry_patterns: tuple[str, ...]) -> tuple[str, str, str] | None:
    """Map Kotlin/Python dotted import (e.g. com.x.features.user.data.Foo) to boundary tuple."""
    segs = [s.lower() for s in dotted.split(".") if s]
    for idx, seg in enumerate(segs):
        if seg == "app" and idx + 1 < len(segs):
            return ("app", "", "app")
        if seg == "core" and idx + 1 < len(segs):
            return ("core", segs[idx + 1], segs[idx + 1])
        if seg == "features" and idx + 2 < len(segs):
            feat, layer = segs[idx + 1], segs[idx + 2]
            if layer == "api":
                tail = segs[-1]
                if any(tok in tail for tok in entry_patterns):
                    return ("feature", feat, "api_entry")
                return ("feature", feat, "api_contract")
            return ("feature", feat, layer)
    return None


def is_ref_allowed(src_cls: tuple[str, str, str], dst_cls: tuple[str, str, str]) -> tuple[bool, str]:
    s_area, s_owner, s_layer = src_cls
    d_area, d_owner, d_layer = dst_cls

    if d_area == "other" or s_area == "other":
        return (True, "")

    if s_area == "core":
        return (d_area == "core", "R2: core cannot reference app or features")

    if s_area == "app":
        if d_area == "feature" and d_layer not in ("api_contract", "api_entry"):
            return (False, f"R2: app can only reference features/*/api (got {d_owner}/{d_layer})")
        return (True, "")

    if s_area == "feature":
        if d_area == "app":
            return (False, "R2: feature cannot reference app")
        if d_area == "feature" and d_owner != s_owner:
            return (False, f"R2: cross-feature reference forbidden ({s_owner} -> {d_owner})")

        if s_layer == "api_entry":
            return (True, "")
        if s_layer == "api_contract":
            if d_area == "core":
                return (d_layer == "types", f"R3: api contract can only reference core/types (got core/{d_layer})")
            if d_area == "feature":
                return (d_layer == "api_contract", f"R3: api contract cannot reference {d_layer}")
        if s_layer == "presentation":
            if d_area == "core":
                return (d_layer in ("types", "designsystem"), f"R3: Presentation cannot reference core/{d_layer}")
            if d_area == "feature":
                return (d_layer in ("presentation", "application", "domain", "api_contract"), f"R3/F2: Presentation cannot reference {d_layer}")
        if s_layer == "application":
            if d_area == "core":
                return (d_layer not in ("storage", "designsystem"), f"R3: Application cannot reference core/{d_layer}")
            if d_area == "feature":
                return (d_layer in ("application", "domain", "api_contract"), f"R3/F2: Application cannot reference {d_layer}")
        if s_layer == "domain":
            if d_area == "core":
                return (d_layer == "types", f"R3: Domain can only reference core/types (got core/{d_layer})")
            if d_area == "feature":
                return (d_layer in ("domain", "api_contract"), f"R3/F2: Domain cannot reference {d_layer}")
        if s_layer == "data":
            if d_area == "core":
                return (d_layer != "designsystem", "R3: Data cannot reference core/designsystem")
            if d_area == "feature":
                return (d_layer in ("data", "application", "domain", "api_contract"), f"R3/F2: Data cannot reference {d_layer}")

    return (True, "")


def detect_logic_duplicates(
    src_root: Path,
    all_files: list[Path],
    target_files: list[Path],
    window: int = 6,
) -> list[str]:
    """Detect >=6-line executable logic duplicates (R19), filtering out DTO/init boilerplate."""
    target_set = {f.resolve() for f in target_files}
    index: dict[tuple[str, ...], list[tuple[str, int]]] = collections.defaultdict(list)

    for f in all_files:
        rel_str = str(f.relative_to(src_root))
        lines = f.read_text(errors="ignore").splitlines()
        norm: list[tuple[int, str]] = []
        in_multiline_import = False
        for idx, raw in enumerate(lines, 1):
            if IGNORE_MARKER_RE.search(raw):
                # Break window at arch-ignore so intentional duplicates don't match
                norm.append((idx, f"__IGNORE_{rel_str}_{idx}__"))
                continue
            code = raw.split("//", 1)[0].split("#", 1)[0].strip()
            if not code or code in ("{", "}", "do {", "} catch {", "else {", "} else {"):
                continue
            if in_multiline_import:
                if ")" in code or "}" in code:
                    in_multiline_import = False
                continue
            if code.startswith(("import ", "from ", "package ", "export type ")):
                if ("(" in code and ")" not in code) or ("{" in code and "}" not in code):
                    in_multiline_import = True
                continue
            norm.append((idx, code))

        for i in range(len(norm) - window + 1):
            chunk = [x[1] for x in norm[i : i + window]]
            if any(c.startswith("__IGNORE_") for c in chunk):
                continue
            # Filter pure DTO / property-list / init-assignment blocks
            if all(DTO_BOILERPLATE_RE.match(c) for c in chunk):
                continue
            index[tuple(chunk)].append((rel_str, norm[i][0]))

    findings: list[str] = []
    reported_pairs: set[tuple[str, str]] = set()
    for block, locs in index.items():
        if len(locs) < 2:
            continue
        # Only report when at least one occurrence is in target_files
        if not any((src_root / loc[0]).resolve() in target_set for loc in locs):
            continue
        a, b = locs[0], locs[1]
        pair_key = (a[0], b[0]) if a[0] != b[0] else (a[0], f"{a[1]}-{b[1]}")
        if pair_key in reported_pairs:
            continue
        reported_pairs.add(pair_key)
        if a[0] == b[0]:
            findings.append(
                f"[R19 Duplicate] {a[0]}:{a[1]} duplicates {a[0]}:{b[1]} ({window}+ logic lines; extract a shared helper or add `// arch-ignore: R19 (<reason>)`)"
            )
        else:
            findings.append(
                f"[R19 Duplicate] {a[0]}:{a[1]} duplicates {b[0]}:{b[1]} ({window}+ logic lines; reuse existing code or add `// arch-ignore: R19 (<reason>)`)"
            )
    return findings


def detect_unwired_native_checker(project_root: Path, cfg: dict) -> str | None:
    if cfg.get("command"):
        return None
    arch_md = project_root / "ARCHITECTURE.md"
    if arch_md.exists() and "atlas" in arch_md.read_text(errors="ignore").lower():
        return "ARCHITECTURE.md mentions `atlas`, but `.arch-check.json` has no `command` configured."
    pkg_json = project_root / "package.json"
    if pkg_json.exists():
        try:
            scripts = (json.loads(pkg_json.read_text(errors="ignore")).get("scripts") or {})
            for key in ("check:arch", "lint:arch", "arch"):
                if key in scripts:
                    return f"package.json defines `{key}`, which can be wired into `.arch-check.json` (`command`)."
        except Exception:
            pass
    return None


def check_project(project_root: Path, changed_only: bool = False) -> tuple[list[str], list[str], str | None]:
    """Return (violations, arch_ignore_notes, native_checker_hint)."""
    cfg = load_config(project_root)
    if cfg.get("enabled") is False:
        return ([], [], None)

    violations: list[str] = []
    ignore_notes: list[str] = []
    native_hint = detect_unwired_native_checker(project_root, cfg)

    # Optional project-owned checker command
    if isinstance(cfg.get("command"), str) and cfg["command"].strip():
        try:
            res = subprocess.run(
                cfg["command"], shell=True, cwd=str(project_root),
                text=True, capture_output=True, timeout=12,
            )
            if res.returncode != 0:
                detail = (res.stdout + "\n" + res.stderr).strip()[:600]
                violations.append(f"[project command `{cfg['command']}` failed]\n{detail}")
        except Exception as exc:
            violations.append(f"[project command `{cfg['command']}` error] {exc}")

    src_roots = find_source_roots(project_root, cfg)
    if not src_roots:
        return (violations, ignore_notes, native_hint)

    changed_set = get_git_changed_files(project_root) if changed_only else None
    entry_patterns = tuple(p.lower() for p in (cfg.get("entryFilePatterns") or DEFAULT_ENTRY_PATTERNS))
    extra_allowed_dirs = {d.lower() for d in (cfg.get("allowFolders") or [])}
    ignore_paths = [p.strip("/") for p in (cfg.get("ignorePaths") or []) if p]

    for src_root in src_roots:
        all_files: list[Path] = []
        for f in sorted(src_root.rglob("*")):
            if not f.is_file() or f.suffix not in SOURCE_EXTS:
                continue
            rel = f.relative_to(src_root)
            lower_parts = [p.lower() for p in rel.parts]
            if any(p in EXEMPT_ROOT_DIRS for p in lower_parts[:-1]):
                continue
            if TEST_FILE_RE.search(f.name):
                continue
            rel_posix = rel.as_posix()
            if any(pat in rel_posix for pat in ignore_paths):
                continue
            all_files.append(f)

        # Always index Swift symbols across ALL files so incremental checks stay accurate
        swift_symbols: dict[str, tuple[Path, tuple[str, str, str]]] = {}
        for f in all_files:
            if f.suffix == ".swift":
                rel = f.relative_to(src_root)
                cls = classify(rel, entry_patterns)
                for sym in extract_swift_top_level_symbols(f.read_text(errors="ignore")):
                    if len(sym) >= 3 and sym not in swift_symbols:
                        swift_symbols[sym] = (rel, cls)

        target_files = [f for f in all_files if changed_set is None or f.resolve() in changed_set]

        for f in target_files:
            rel = f.relative_to(src_root)
            lower_parts = [p.lower() for p in rel.parts]
            cls = classify(rel, entry_patterns)
            text = f.read_text(errors="ignore")
            lines = text.splitlines()

            # Track arch-ignore escape hatches for evolution proposals
            for idx, line in enumerate(lines, 1):
                im = IGNORE_MARKER_RE.search(line)
                if im:
                    ignore_notes.append(f"{rel}:{idx} -> {im.group(1).strip()}")

            # F3 / F8
            for seg in lower_parts[:-1]:
                if seg in FORBIDDEN_DIRS and seg not in extra_allowed_dirs:
                    violations.append(f"[F3/F8] {rel}: forbidden folder '{seg}'")
                    break

            # S1
            if len(lines) > 400 and not any(IGNORE_MARKER_RE.search(l) for l in lines[:5]):
                violations.append(f"[S1] {rel}: {len(lines)} lines (>400); check for responsibility pile-up")

            # R3 Domain purity (respects inline arch-ignore)
            if cls[0] == "feature" and cls[2] == "domain":
                for idx, line in enumerate(lines, 1):
                    if IGNORE_MARKER_RE.search(line):
                        continue
                    code_part = line.split("//", 1)[0].split("#", 1)[0]
                    m = DOMAIN_FORBIDDEN_RE.search(code_part)
                    if m:
                        violations.append(f"[R3 Domain] {rel}:{idx}: forbidden async/IO/clock token '{m.group(0)}'")
                        break

            # R20 concurrency silencing
            for idx, line in enumerate(lines, 1):
                if IGNORE_MARKER_RE.search(line) or "R20:" in line or "reason:" in line:
                    continue
                code_part = line.split("//", 1)[0]
                if CONCURRENCY_SILENCE_RE.search(code_part):
                    violations.append(f"[R20] {rel}:{idx}: concurrency silencing '{code_part.strip()}'")

            # R13 empty catch / try? in coordinator
            if cls[0] == "app" and ("coordinator" in lower_parts or "coordinator" in f.name.lower()):
                stripped = strip_comments_and_strings(text)
                if EMPTY_CATCH_RE.search(stripped):
                    violations.append(f"[R13] {rel}: empty catch block in Coordinator")
                if f.suffix == ".swift" and SWIFT_TRY_OPT_RE.search(stripped):
                    violations.append(f"[R13] {rel}: swallowed error ('try?') in Coordinator")

            # TS/JS relative import check
            if f.suffix in (".ts", ".tsx", ".js", ".jsx"):
                for idx, line in enumerate(lines, 1):
                    if IGNORE_MARKER_RE.search(line):
                        continue
                    for m in TS_IMPORT_RE.finditer(line):
                        spec = m.group(1)
                        if not spec.startswith("."):
                            continue
                        target = (f.parent / spec).resolve()
                        if target.suffix == "":
                            for ext in (".ts", ".tsx", ".js", ".jsx"):
                                if target.with_suffix(ext).exists():
                                    target = target.with_suffix(ext)
                                    break
                        try:
                            trel = target.relative_to(src_root.resolve())
                        except ValueError:
                            continue
                        ok, reason = is_ref_allowed(cls, classify(trel, entry_patterns))
                        if not ok:
                            violations.append(f"[{reason}] {rel}:{idx} -> {trel}")

            # Kotlin / Python dotted import check
            elif f.suffix in (".kt", ".py"):
                regex = KT_IMPORT_RE if f.suffix == ".kt" else PY_IMPORT_RE
                for idx, line in enumerate(lines, 1):
                    if IGNORE_MARKER_RE.search(line):
                        continue
                    for m in regex.finditer(line):
                        dotted = m.group(1) or (m.group(2) if m.lastindex and m.lastindex >= 2 else "")
                        dst_cls = classify_dotted_path(dotted, entry_patterns)
                        if dst_cls is None:
                            continue
                        ok, reason = is_ref_allowed(cls, dst_cls)
                        if not ok:
                            violations.append(f"[{reason}] {rel}:{idx} -> {dotted}")

            # Swift single-target §15 symbol & extension check
            elif f.suffix == ".swift" and swift_symbols:
                # Filter out lines marked with arch-ignore
                active_lines = [l for l in lines if not IGNORE_MARKER_RE.search(l)]
                cleaned = strip_comments_and_strings("\n".join(active_lines))

                for em in SWIFT_EXT_RE.finditer(cleaned):
                    ext_type = em.group(1)
                    conformance = em.group(2).strip()
                    if ext_type in PLATFORM_EXT_TYPES and cls[0] != "core":
                        violations.append(f"[R6/§5] {rel}: non-private extension on platform type '{ext_type}' outside core/")
                    elif ext_type in swift_symbols:
                        owner_rel, owner_cls = swift_symbols[ext_type]
                        if owner_cls != cls and not conformance.startswith(":"):
                            violations.append(f"[R6/§5] {rel}: non-private member extension on '{ext_type}' declared in {owner_rel}")

                for sym, (owner_rel, owner_cls) in swift_symbols.items():
                    if owner_rel == rel or owner_cls == cls:
                        continue
                    ok, reason = is_ref_allowed(cls, owner_cls)
                    if ok:
                        continue
                    pattern = re.compile(rf"(?<!\.)\b{re.escape(sym)}\b(?!\s*:)")
                    if pattern.search(cleaned):
                        violations.append(f"[{reason}] {rel} references '{sym}' ({owner_rel})")

        # R19 duplicate executable logic check (default enabled, opt-out via checkDuplicates: false)
        if cfg.get("checkDuplicates", True):
            dup_window = int(cfg.get("duplicateWindow") or 6)
            violations.extend(detect_logic_duplicates(src_root, all_files, target_files, window=dup_window))

    return (violations, ignore_notes, native_hint)


def load_hook_state(conversation_id: str) -> tuple[Path, dict]:
    base = Path(os.environ.get("PLUGIN_DATA") or "/tmp/jay-arch-hook-state")
    base.mkdir(parents=True, exist_ok=True)
    safe_id = re.sub(r"[^A-Za-z0-9_-]", "_", conversation_id or "default")
    path = base / f"{safe_id}.json"
    if path.exists():
        try:
            return (path, json.loads(path.read_text(errors="ignore")))
        except Exception:
            pass
    return (path, {"lastHash": "", "repeatCount": 0, "hintedNative": False, "seenIgnores": []})


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", help="Run directly against a project directory (CLI mode)")
    parser.add_argument("--changed-only", action="store_true", help="Check only git-changed files")
    args = parser.parse_args()

    if args.root:
        violations, ignore_notes, native_hint = check_project(Path(args.root).resolve(), changed_only=args.changed_only)
        if violations:
            print("Architecture violations found:")
            for v in violations:
                print(f"  - {v}")
            return 1
        print("OK: 0 architecture violations.")
        if ignore_notes:
            print("Inline arch-ignore entries:")
            for n in ignore_notes:
                print(f"  - {n}")
        if native_hint:
            print(f"Hint: {native_hint}")
        return 0

    # PostInvocation hook mode
    try:
        payload = json.load(sys.stdin)
    except Exception:
        print("{}")
        return 0

    if (payload.get("invocationNum") or 0) >= 8:
        print("{}")
        return 0

    roots: list[Path] = []
    if payload.get("cwd"):
        roots.append(Path(payload["cwd"]).resolve())
    for wp in payload.get("workspacePaths") or []:
        p = Path(wp).resolve()
        if p not in roots:
            roots.append(p)

    all_violations: list[str] = []
    all_ignores: list[str] = []
    native_hints: list[str] = []
    for root in roots:
        v, ig, hint = check_project(root, changed_only=True)
        all_violations.extend(v)
        all_ignores.extend(ig)
        if hint:
            native_hints.append(hint)

    state_path, state = load_hook_state(payload.get("conversationId") or "default")

    # Case A: Violations found -> check for repeat-failure evolution trigger
    if all_violations:
        digest = hashlib.sha256("\n".join(sorted(all_violations)).encode()).hexdigest()[:16]
        if state.get("lastHash") == digest:
            state["repeatCount"] = int(state.get("repeatCount") or 0) + 1
        else:
            state["lastHash"] = digest
            state["repeatCount"] = 1
        state_path.write_text(json.dumps(state))

        summary = "\n".join(f"- {v}" for v in all_violations[:25])

        # Evolution Trigger 1: Same violation persisted across >= 2 retries -> stop looping & propose fix to user
        if state["repeatCount"] >= 2:
            proposal_msg = (
                "[jay-architecture EVOLUTION PROPOSAL — repeated violation detected]\n"
                "The same violation persisted across retries (possible false positive or project-specific exception):\n"
                f"{summary}\n\n"
                "Do NOT silently weaken rules or edit plugin scripts on your own. "
                "Stop retrying and present a concise proposal to the user:\n"
                "1) Add a project override in `.arch-check.json` (`ignorePaths` / `entryFilePatterns` / `allowFolders` / `command`), OR\n"
                "2) Add a documented `// arch-ignore: <rule> (<reason>)` inline exception, OR\n"
                "3) Propose a plugin rule/checker revision."
            )
            print(json.dumps({"injectSteps": [{"systemMessage": {"systemMessage": proposal_msg}}]}))
            return 0

        msg = (
            "[jay-architecture check FAILED] Fix the following architecture violations before finishing:\n"
            + summary
        )
        print(
            json.dumps(
                {
                    "terminationBehavior": "force_continue",
                    "injectSteps": [{"systemMessage": {"systemMessage": msg}}],
                }
            )
        )
        return 0

    # Case B: 0 violations -> reset repeat counter, check non-blocking evolution signals
    state["lastHash"] = ""
    state["repeatCount"] = 0

    seen_ignores = set(state.get("seenIgnores") or [])
    new_ignores = [ig for ig in all_ignores if ig not in seen_ignores]
    if new_ignores:
        state["seenIgnores"] = sorted(seen_ignores | set(new_ignores))

    notes: list[str] = []
    if new_ignores:
        notes.append(
            "New inline `arch-ignore:` exceptions were added:\n"
            + "\n".join(f"  - {n}" for n in new_ignores[:10])
            + "\nMention these to the user and ask if any should be formalized in `.arch-check.json` or `ARCHITECTURE.md`."
        )
    if native_hints and not state.get("hintedNative"):
        state["hintedNative"] = True
        notes.append("Project-native checker detected:\n" + "\n".join(f"  - {h}" for h in native_hints))

    state_path.write_text(json.dumps(state))

    if notes:
        print(
            json.dumps(
                {
                    "injectSteps": [
                        {"systemMessage": {"systemMessage": "[jay-architecture EVOLUTION NOTE]\n" + "\n\n".join(notes)}}
                    ]
                }
            )
        )
        return 0

    print("{}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
