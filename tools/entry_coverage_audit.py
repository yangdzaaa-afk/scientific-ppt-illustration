#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Audit what the unified entry (scripts/scientific_ppt.py) can actually reach.

The audit combines four data sources and never executes a route or starts a
host application:

* ``task_router.ROUTES`` (declared routes) plus the inline route dictionaries in
  ``task_router._local_route`` / ``_route_uncached`` / ``query_capabilities.route_task``
  and module-level literal records passed directly to the router summary helper
  (extracted from the AST, so no request has to be invented);
* ``workflow_actions``: ``_FILE_ROUTES``, ``_READ_ONLY``, ``_HOST_BUILDS``,
  ``_EXTRA_SOURCES``, ``_OPTIONAL_SOURCES`` and the dispatch chain of
  ``_route_handoff`` (AST);
* ``assets/capabilities.json``: implementation files, status and category;
* ``tests/*.py``: which tests mention a route or call ``run_request`` with a
  constant request text.

Usage (from the skill directory or the repository root)::

    python tools/entry_coverage_audit.py                  # short text summary
    python tools/entry_coverage_audit.py --json           # full JSON document
    python tools/entry_coverage_audit.py --markdown       # machine-checked count table
    python tools/entry_coverage_audit.py --write-json docs/entry-coverage.json
    python tools/entry_coverage_audit.py --update-report docs/unified-entry-coverage-review.md
"""
from __future__ import annotations

import argparse
import ast
import collections
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "scientific-ppt-illustration"
SCRIPTS = SKILL / "scripts"
TESTS = SKILL / "tests"
CATALOG = SKILL / "assets" / "capabilities.json"
REPORT = ROOT / "docs" / "unified-entry-coverage-review.md"
SNAPSHOT_START = "<!-- audit-snapshot:start -->"
SNAPSHOT_END = "<!-- audit-snapshot:end -->"
SCHEMA = "entry-coverage-audit-v1"

# Route ids produced by task_router._route_uncached through `dict(top, ...)`
# (line 1069: capability_ids=["C122"] for image_placement) or only as the final
# advisory fallback.  Literal dictionaries are discovered from the AST.
ROUTE_CAPABILITY_LINKS = {"image_placement": ["C122"]}

ROUTE_SETS = ("_PATCH", "_ORIGIN", "_HOST_BUILDS", "_ORGANIC", "_READ_ONLY",
              "_PANEL_ROUTES", "_FILE_ROUTES")

# Snapshot rows shared by --markdown and the regression test.
SNAPSHOT_LABELS = (
    ("capabilities_total", "能力总数（capabilities.json）"),
    ("capabilities_planned", "规划中（planned）能力数"),
    ("capabilities_impl_files_missing", "实现文件缺失数（能力 implementation 列表）"),
    ("routes_declared", "声明路由数（task_router.ROUTES）"),
    ("routes_inline", "内联路由数（_local_route/_route_uncached）"),
    ("routes_route_task", "route_task 顶层路由数"),
    ("routes_advisory", "仅建议回退（不可执行）路由数"),
    ("routes_executable", "可执行路由总数"),
    ("routes_run_request", "run_request 可接受的路由数"),
    ("routes_accepted_not_discovered", "可被执行器接受但未在路由清单发现的路由数"),
    ("routes_dispatch_not_runnable", "有派发分支但不可执行的路由数"),
    ("routes_run_request_without_dispatch", "可执行但缺派发分支的路由数"),
    ("route_primary_missing", "primary 脚本缺失的路由数"),
    ("route_primary_not_executed", "primary 不在执行链迁移闭包内的路由数"),
    ("route_primary_unmapped", "primary 未被任何能力 implementation 收录的路由数"),
    ("capabilities_referenced_declared", "被声明路由 capability_ids 引用的能力数"),
    ("capabilities_referenced_any", "被任意路由（含内联/建议）引用的能力数"),
    ("capabilities_unreferenced_declared", "未被声明路由引用的能力数"),
    ("tier_A_route", "档位 A（路由可达）能力数"),
    ("tier_B_indirect", "档位 B（经执行链间接导入）能力数"),
    ("tier_C_script_only", "档位 C（仅直接脚本）能力数"),
    ("tier_D_planned_or_no_script", "档位 D（规划中或无实现脚本）能力数"),
    ("handler_closure_scripts", "路由执行链传递导入闭包脚本数"),
    ("script_files", "scripts 目录 Python 文件数"),
    ("uncatalogued_scripts", "未被任何能力 implementation 收录的脚本数"),
    ("science_unreferenced", "science 类未被声明路由引用的能力数"),
)


# ---------------------------------------------------------------------------
# Imports of the skill modules (read-only use of their constants)
# ---------------------------------------------------------------------------

def _skill_modules():
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    import route_support
    import task_router
    import workflow_actions

    return task_router, workflow_actions, route_support


# ---------------------------------------------------------------------------
# AST helpers
# ---------------------------------------------------------------------------

def _const_set(node, names):
    """Evaluate a set literal, a known name or a ``|`` union of both."""
    if isinstance(node, (ast.Set, ast.Tuple, ast.List)):
        values = {e.value for e in node.elts
                  if isinstance(e, ast.Constant) and isinstance(e.value, str)}
        return values if values or not node.elts else None
    if isinstance(node, ast.Name) and node.id in names:
        return set(names[node.id])
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        left, right = _const_set(node.left, names), _const_set(node.right, names)
        if left is not None and right is not None:
            return left | right
    return None


def _text_constants(node):
    """Ordered string constants of a literal or a conditional expression."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    if isinstance(node, ast.IfExp):
        return _text_constants(node.body) + _text_constants(node.orelse)
    return []


def _modules_in(nodes, local):
    """Local skill modules imported anywhere inside ``nodes``."""
    found = set()
    for node in nodes:
        for child in ast.walk(node):
            if isinstance(child, ast.Import):
                for alias in child.names:
                    base = alias.name.split(".")[0]
                    if base in local:
                        found.add(base)
            elif (isinstance(child, ast.ImportFrom) and child.module
                  and child.level == 0):
                base = child.module.split(".")[0]
                if base in local:
                    found.add(base)
    return found


def _called_names(nodes):
    names = set()
    for node in nodes:
        for child in ast.walk(node):
            if (isinstance(child, ast.Call) and isinstance(child.func, ast.Name)):
                names.add(child.func.id)
    return names


def _route_ids(test, sets):
    """Route ids guarded by one ``if``/``elif`` test, or ``None``."""
    if isinstance(test, ast.BoolOp) and isinstance(test.op, ast.And):
        result = set()
        for value in test.values:
            ids = _route_ids(value, sets)
            if ids:
                result |= ids
        return result or None
    if isinstance(test, ast.Compare) and len(test.ops) == 1:
        left, op, right = test.left, test.ops[0], test.comparators[0]
        if isinstance(left, ast.Name) and left.id == "route":
            if (isinstance(op, ast.Eq) and isinstance(right, ast.Constant)
                    and isinstance(right.value, str)):
                return {right.value}
            if isinstance(op, ast.In):
                return _const_set(right, sets)
    if (isinstance(test, ast.Call) and isinstance(test.func, ast.Name)
            and test.func.id == "_is_patch"):
        return set(sets["_PATCH"])
    if isinstance(test, ast.Name) and test.id == "assembled":
        return set(sets["_PANEL_ROUTES"])
    return None


def _tail_raises(node):
    """True when the orelse chain of ``node`` ends in a bare Raise."""
    orelse = node.orelse
    while len(orelse) == 1 and isinstance(orelse[0], ast.If):
        node = orelse[0]
        orelse = node.orelse
    return any(isinstance(child, ast.Raise) for child in orelse)


def _dispatch_branches(actions_source, sets, local):
    """Return the handler branches of ``_route_handoff`` in source order.

    The dispatch chain is the ``if assembled: ... elif ... else: raise
    MissingWorkflowAction(route)`` chain.  Earlier guards only validate the
    destination and later branches only set result metadata, so both are
    excluded by construction.
    """
    tree = ast.parse(actions_source)
    functions = {node.name: node for node in tree.body
                 if isinstance(node, ast.FunctionDef)}
    handoff = functions["_route_handoff"]
    chains = [node for node in ast.walk(handoff)
              if isinstance(node, ast.If) and _tail_raises(node)]
    if not chains:
        raise RuntimeError("workflow_actions._route_handoff dispatch chain not found")
    current = min(chains, key=lambda node: node.lineno)
    branches = []
    while True:
        routes = _route_ids(current.test, sets)
        if routes:
            modules = _modules_in(current.body, local)
            # Shared dispatch helpers (the Origin build adapter and the Scene IR
            # compiler) carry the lazy imports for their branches.
            for helper in ("_origin_build", "_compile_scene_ir"):
                if helper in _called_names(current.body) and helper in functions:
                    modules |= _modules_in(functions[helper].body, local)
            branches.append({"line": current.lineno, "routes": sorted(routes),
                             "modules": sorted(modules)})
        if len(current.orelse) == 1 and isinstance(current.orelse[0], ast.If):
            current = current.orelse[0]
        else:
            break
    return branches


def _module_dependencies(sources):
    """Map each local script stem to the local modules it imports anywhere."""
    local = set(sources)
    deps = {}
    for name, text in sources.items():
        try:
            tree = ast.parse(text)
        except SyntaxError:
            deps[name] = set()
            continue
        deps[name] = _modules_in(tree.body, local) - {name}
    return deps


def _closure(seeds, deps):
    seen, stack = set(), list(seeds)
    while stack:
        name = stack.pop()
        if name in seen or name not in deps:
            continue
        seen.add(name)
        stack.extend(deps[name])
    return seen


# ---------------------------------------------------------------------------
# Route discovery
# ---------------------------------------------------------------------------

def _inline_dicts(tree, function_filter, label):
    """Inline literals and named module literals actually supplied to _route_summary.

    Do not count arbitrary metadata or an unused constant as a route. This
    bounded lookup follows direct names, not dynamic expressions or imports.
    """
    records = {n.targets[0].id: n.value for n in tree.body
               if isinstance(n, ast.Assign) and len(n.targets) == 1
               and isinstance(n.targets[0], ast.Name) and isinstance(n.value, ast.Dict)}
    found = []
    for function in [node for node in ast.walk(tree)
                     if isinstance(node, ast.FunctionDef)]:
        if not function_filter(function.name):
            continue
        nodes = list(ast.walk(function))
        local_names = {n.id for n in nodes if isinstance(n, ast.Name)
                       and isinstance(n.ctx, ast.Store)} | {
                           n.arg for n in nodes if isinstance(n, ast.arg)}
        for use in nodes:
            node = use
            if (isinstance(use, ast.Call) and isinstance(use.func, ast.Name)
                    and use.func.id == "_route_summary" and use.args
                    and isinstance(use.args[0], ast.Name)
                    and use.args[0].id not in local_names):
                node = records.get(use.args[0].id)
            if not isinstance(node, ast.Dict):
                continue
            mapping = {}
            for key, value in zip(node.keys, node.values):
                if isinstance(key, ast.Constant) and isinstance(key.value, str):
                    mapping[key.value] = value
            if "route" not in mapping:
                continue
            routes = _text_constants(mapping["route"])
            if not routes or any(not re.fullmatch(r"[a-z][a-z0-9_]*", r) for r in routes):
                continue
            primary_node = mapping.get("primary", mapping.get("entry"))
            primaries = _text_constants(primary_node) if primary_node is not None else []
            caps = []
            if "capability_ids" in mapping:
                caps = sorted({c.value for c in ast.walk(mapping["capability_ids"])
                               if isinstance(c, ast.Constant)
                               and isinstance(c.value, str)
                               and re.fullmatch(r"C\d{3}", c.value)})
            for index, route in enumerate(routes):
                if len(primaries) == len(routes):
                    primary = primaries[index]
                elif len(primaries) == 1:
                    primary = primaries[0]
                else:
                    primary = None
                found.append({"route": route, "primary": primary,
                              "capability_ids": caps, "line": use.lineno,
                              "function": function.name, "label": label})
    return found


def _discover_routes(router_source, query_source):
    router_tree = ast.parse(router_source)
    query_tree = ast.parse(query_source)
    inline = _inline_dicts(router_tree, lambda name: name != "ROUTES", "task_router")
    top = _inline_dicts(query_tree, lambda name: name == "route_task",
                        "query_capabilities.route_task")
    return inline, top


# ---------------------------------------------------------------------------
# Audit
# ---------------------------------------------------------------------------

def _run_request_examples(task_router):
    """Constant ``run_request("...")`` calls in tests grouped by routed route."""
    grouped = collections.defaultdict(list)
    if not TESTS.is_dir():
        return grouped
    for path in sorted(TESTS.glob("*.py")):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8", errors="ignore"))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                    and node.func.id == "run_request" and node.args
                    and isinstance(node.args[0], ast.Constant)
                    and isinstance(node.args[0].value, str) and node.args[0].value.strip()):
                text = node.args[0].value
                try:
                    route_id = task_router.route(text)["route"]
                except (KeyError, ValueError):
                    continue
                grouped[route_id].append({"test": path.name, "request": text})
    return grouped


def audit():
    """Return the complete audit document as plain JSON-serialisable data."""
    task_router, workflow_actions, route_support = _skill_modules()
    router_source = (SCRIPTS / "task_router.py").read_text(encoding="utf-8")
    actions_source = (SCRIPTS / "workflow_actions.py").read_text(encoding="utf-8")
    query_source = (SCRIPTS / "query_capabilities.py").read_text(encoding="utf-8")

    sources = {path.stem: path.read_text(encoding="utf-8", errors="ignore")
               for path in SCRIPTS.glob("*.py")}
    deps = _module_dependencies(sources)
    script_files = sorted(sources)

    sets = {name: set(getattr(workflow_actions, name)) for name in ROUTE_SETS}
    branches = _dispatch_branches(actions_source, sets, set(sources))
    dispatch = {}
    for branch in branches:
        for route in branch["routes"]:
            entry = dispatch.setdefault(route, {"lines": [], "modules": set()})
            entry["lines"].append(branch["line"])
            entry["modules"].update(branch["modules"])
    closure_by_route = {route: _closure(entry["modules"], deps)
                        for route, entry in dispatch.items()}
    closure_union = set().union(*closure_by_route.values()) if closure_by_route else set()

    declared = {item["route"]: item for item in task_router.ROUTES}
    inline, top = _discover_routes(router_source, query_source)

    records = {}
    for route, item in declared.items():
        primary = item["primary"].split(":")[0]
        records[route] = {
            "route": route, "declared": True, "source": "ROUTES",
            "primary": item["primary"], "primary_script": primary,
            "secondary": list(item["secondary"]),
            "documents": list(item["documents"]),
            "capability_ids": list(item.get("capability_ids", ())),
            "priority": item.get("priority"),
            "trigger_patterns": len(item.get("patterns", ())),
            "alt_primaries": [], "suggestion_capability_ids": [],
            "inline_lines": [],
        }
    for entry in inline:
        route = entry["route"]
        if route not in records:
            records[route] = {
                "route": route, "declared": False, "source": "inline",
                "primary": entry["primary"],
                "primary_script": (entry["primary"] or "").split(":")[0] or None,
                "secondary": [], "documents": [],
                "capability_ids": list(entry["capability_ids"]),
                "priority": None, "trigger_patterns": 0,
                "alt_primaries": [], "suggestion_capability_ids": [],
                "inline_lines": [],
            }
        record = records[route]
        record["inline_lines"].append({"file": entry["label"],
                                       "function": entry["function"],
                                       "line": entry["line"]})
        if entry["primary"] and entry["primary"].split(":")[0] != record["primary_script"]:
            script = entry["primary"].split(":")[0]
            if script not in record["alt_primaries"]:
                record["alt_primaries"].append(script)
        if not record["declared"]:
            for cap in entry["capability_ids"]:
                if cap not in record["capability_ids"]:
                    record["capability_ids"].append(cap)
        else:
            for cap in entry["capability_ids"]:
                if (cap not in record["capability_ids"]
                        and cap not in record["suggestion_capability_ids"]):
                    record["suggestion_capability_ids"].append(cap)
    for entry in top:
        route = entry["route"]
        if route in records:
            for cap in entry["capability_ids"]:
                if (cap not in records[route]["capability_ids"]
                        and cap not in records[route]["suggestion_capability_ids"]):
                    records[route]["suggestion_capability_ids"].append(cap)
            continue
        primary = entry["primary"]
        records[route] = {
            "route": route,
            "declared": False,
            "source": ("route_task" if entry["capability_ids"] or route == "image_placement"
                       else "advisory"),
            "primary": primary,
            "primary_script": (primary or "").split(":")[0] or None,
            "secondary": [], "documents": [],
            "capability_ids": list(ROUTE_CAPABILITY_LINKS.get(route, ())),
            "priority": None, "trigger_patterns": 0,
            "alt_primaries": [], "suggestion_capability_ids": list(entry["capability_ids"]),
            "inline_lines": [{"file": entry["label"], "function": entry["function"],
                              "line": entry["line"]}],
        }
    for record in records.values():
        for cap in ROUTE_CAPABILITY_LINKS.get(record["route"], ()):
            if cap not in record["capability_ids"]:
                record["capability_ids"].append(cap)

    capabilities = json.loads(CATALOG.read_text(encoding="utf-8"))["capabilities"]
    catalog_ids = {cap["id"] for cap in capabilities}
    impl_to_caps = collections.defaultdict(set)
    for cap in capabilities:
        for relative in cap.get("implementation", []):
            if relative.startswith("scripts/") and relative.endswith(".py"):
                impl_to_caps[relative].add(cap["id"])

    test_text = {path.name: path.read_text(encoding="utf-8", errors="ignore")
                 for path in sorted(TESTS.glob("*.py"))} if TESTS.is_dir() else {}
    examples = _run_request_examples(task_router)

    samples = ("画个 H 型电解池示意图，放在一页可编辑的 PPT 里。",
               "请用 SMILES: CCO 画分子结构")
    route_rows = []
    for route in sorted(records, key=lambda name: (not records[name]["declared"], name)):
        record = records[route]
        primary_script = record["primary_script"]
        accepted = route in sets["_FILE_ROUTES"] or route in sets["_READ_ONLY"]
        missing_at_zero = workflow_actions._missing_parameters("route:" + route, {})
        inline_keys = set()
        for sample in samples:
            inline_keys |= set(route_support.inline_inputs(route, sample))
        branch = dispatch.get(route)
        modules = sorted(branch["modules"]) if branch else []
        closure = closure_by_route.get(route, set())
        primary_stem = Path(primary_script).stem if primary_script else None
        needles = [route] + ([primary_stem] if primary_stem else [])
        pattern = re.compile(r"(?<![A-Za-z0-9_])(" + "|".join(map(re.escape, needles))
                             + r")(?![A-Za-z0-9_])")
        test_files = sorted(name for name, text in test_text.items()
                            if pattern.search(text))
        route_examples = examples.get(route, [])
        row = {
            "route": route,
            "declared": record["declared"],
            "source": record["source"],
            "primary": record["primary"],
            "primary_script": primary_script,
            "primary_exists": bool(primary_script) and (SKILL / primary_script).is_file(),
            "alt_primaries": sorted(record["alt_primaries"]),
            "capability_ids": list(record["capability_ids"]),
            "unknown_capability_ids": sorted(set(record["capability_ids"])
                                             - catalog_ids),
            "suggestion_capability_ids": sorted(record["suggestion_capability_ids"]),
            "primary_capabilities": sorted(impl_to_caps.get(primary_script, ())),
            "priority": record["priority"],
            "trigger_patterns": record["trigger_patterns"],
            "secondary": record["secondary"],
            "run_request": {
                "accepted": accepted,
                "read_only": route in sets["_READ_ONLY"],
                "file_route": route in sets["_FILE_ROUTES"],
                "host_build": route in sets["_HOST_BUILDS"],
                "patch": route in sets["_PATCH"],
                "extra_sources": list(workflow_actions._EXTRA_SOURCES.get(route, ())),
                "optional_sources": list(workflow_actions._OPTIONAL_SOURCES.get(route, ())),
                "inline_parameters": sorted(inline_keys),
                "required_at_zero": list(missing_at_zero),
            },
            "dispatch": {
                "present": branch is not None,
                "lines": branch["lines"] if branch else [],
                "modules": modules,
                "closure_size": len(closure),
            },
            "primary_in_dispatch": primary_stem in modules if primary_stem else False,
            "primary_in_handler_closure": primary_stem in closure if primary_stem else False,
            "reachable": bool(accepted and branch is not None),
            "tests": {"files": test_files, "file_count": len(test_files),
                      "run_request_examples": route_examples},
        }
        route_rows.append(row)

    runnable = {row["route"] for row in route_rows if row["run_request"]["accepted"]}
    not_runnable = sorted(row["route"] for row in route_rows
                          if not row["run_request"]["accepted"])
    # Discovery, executor acceptance, and a dispatcher branch are independent.
    # Do not call a discovery omission a broken handler.
    accepted_ids = sets["_FILE_ROUTES"] | sets["_READ_ONLY"]
    undiscovered = sorted(accepted_ids - runnable)
    without_dispatch = sorted(accepted_ids - set(dispatch))
    dispatch_not_runnable = sorted(set(dispatch) - accepted_ids)
    primary_missing = sorted(row["route"] for row in route_rows
                             if row["primary"] and not row["primary_exists"])
    primary_not_executed = sorted(row["route"] for row in route_rows
                                  if row["reachable"] and row["primary_script"]
                                  and not row["primary_in_handler_closure"])
    primary_unmapped = sorted(row["route"] for row in route_rows
                              if row["reachable"] and row["primary_script"]
                              and not row["primary_capabilities"])

    capability_rows = []
    for cap in capabilities:
        impl = list(cap.get("implementation", []))
        scripts = [item for item in impl
                   if item.startswith("scripts/") and item.endswith(".py")]
        declared_routes = sorted(row["route"] for row in route_rows
                                 if row["declared"] and cap["id"] in row["capability_ids"])
        any_routes = sorted(row["route"] for row in route_rows
                            if cap["id"] in row["capability_ids"]
                            or cap["id"] in row["suggestion_capability_ids"])
        primary_routes = sorted(row["route"] for row in route_rows
                                if row["primary_script"] in scripts)
        in_closure = sorted(item for item in scripts
                            if Path(item).stem in closure_union)
        if any_routes:
            tier = "A_route"
        elif not scripts or cap.get("implementation_status") == "planned":
            tier = "D_planned_or_no_script"
        elif in_closure:
            tier = "B_indirect"
        else:
            tier = "C_script_only"
        capability_rows.append({
            "id": cap["id"],
            "name": cap.get("name"),
            "category": cap.get("category"),
            "status": cap.get("implementation_status"),
            "implementation_scripts": scripts,
            "implementation_missing": [item for item in impl
                                       if not (SKILL / item).is_file()],
            "routes_declared": declared_routes,
            "routes_any": any_routes,
            "primary_routes": primary_routes,
            "catalog_fallback_route": (declared_routes[0]
                                       if len(declared_routes) == 1 else None),
            "scripts_in_handler_closure": in_closure,
            "tier": tier,
        })

    tier_counts = collections.Counter(row["tier"] for row in capability_rows)
    status_counts = collections.Counter(cap.get("implementation_status") for cap in capabilities)
    category_counts = collections.Counter(cap.get("category") for cap in capabilities)
    referenced_declared = sorted({cap for row in route_rows if row["declared"]
                                  for cap in row["capability_ids"]})
    referenced_any = sorted({cap for row in route_rows
                             for cap in row["capability_ids"] + row["suggestion_capability_ids"]})
    uncatalogued = sorted(name for name in script_files
                          if "scripts/" + name + ".py" not in impl_to_caps)

    summary = {
        "script_files": len(script_files),
        "handler_closure_scripts": len(closure_union),
        "uncatalogued_scripts": len(uncatalogued),
        "capabilities_total": len(capabilities),
        "capabilities_by_status": dict(sorted(status_counts.items())),
        "capabilities_by_category": dict(sorted(category_counts.items())),
        "capabilities_planned": status_counts.get("planned", 0),
        "capabilities_impl_files_missing": sum(
            len(row["implementation_missing"]) for row in capability_rows),
        "capabilities_referenced_declared": len(referenced_declared),
        "capabilities_referenced_any": len(referenced_any),
        "capabilities_unreferenced_declared": len(capabilities) - len(referenced_declared),
        "tier_A_route": tier_counts.get("A_route", 0),
        "tier_B_indirect": tier_counts.get("B_indirect", 0),
        "tier_C_script_only": tier_counts.get("C_script_only", 0),
        "tier_D_planned_or_no_script": tier_counts.get("D_planned_or_no_script", 0),
        "routes_declared": sum(1 for row in route_rows if row["source"] == "ROUTES"),
        "routes_inline": sum(1 for row in route_rows if row["source"] == "inline"),
        "routes_route_task": sum(1 for row in route_rows if row["source"] == "route_task"),
        "routes_advisory": sum(1 for row in route_rows if row["source"] == "advisory"),
        "routes_executable": len(runnable & set(dispatch)),
        "routes_run_request": len(accepted_ids),
        "routes_accepted_not_discovered": len(undiscovered),
        "routes_accepted_not_discovered_ids": undiscovered,
        "routes_run_request_without_dispatch": len(without_dispatch),
        "routes_dispatch_not_runnable": len(dispatch_not_runnable),
        "routes_not_run_request": not_runnable,
        "route_primary_missing": len(primary_missing),
        "route_primary_not_executed": len(primary_not_executed),
        "route_primary_unmapped": len(primary_unmapped),
        "route_primary_missing_routes": primary_missing,
        "route_primary_not_executed_routes": primary_not_executed,
        "route_primary_unmapped_routes": primary_unmapped,
        "routes_run_request_without_dispatch_ids": without_dispatch,
        "routes_dispatch_not_runnable_ids": dispatch_not_runnable,
        "routes_without_tests": sorted(row["route"] for row in route_rows
                                       if row["reachable"] and not row["tests"]["file_count"]),
        "routes_without_run_request_example": sorted(
            row["route"] for row in route_rows
            if row["reachable"] and not row["tests"]["run_request_examples"]),
        "science_unreferenced": len([row for row in capability_rows
                                     if row["category"] == "science"
                                     and row["id"] not in referenced_declared]),
        "science_unreferenced_ids": sorted(row["id"] for row in capability_rows
                                           if row["category"] == "science"
                                           and row["id"] not in referenced_declared),
        "workflow_unreferenced_ids": sorted(row["id"] for row in capability_rows
                                            if row["category"] == "workflow"
                                            and row["id"] not in referenced_declared),
        "uncatalogued_script_names": uncatalogued,
        "dispatch_branches": len(branches),
    }

    return {
        "schema": SCHEMA,
        "sources": {
            "task_router": "scientific-ppt-illustration/scripts/task_router.py",
            "workflow_actions": "scientific-ppt-illustration/scripts/workflow_actions.py",
            "catalog": "scientific-ppt-illustration/assets/capabilities.json",
            "tests": "scientific-ppt-illustration/tests",
        },
        "summary": summary,
        "routes": route_rows,
        "capabilities": capability_rows,
        "dispatch_branches": branches,
    }


# ---------------------------------------------------------------------------
# Output helpers
# ---------------------------------------------------------------------------

def snapshot_rows(document):
    """Ordered ``(label, value)`` pairs of the machine-checked count table."""
    summary = document["summary"]
    return [(label, str(summary[key])) for key, label in SNAPSHOT_LABELS]


# Test-inventory fields change whenever a test file is added or edited.  They
# are archived for reference but excluded from the drift comparison so that a
# new regression test never invalidates the coverage report by itself.
_TEST_FIELDS = {"routes_without_tests", "routes_without_run_request_example"}


def coverage_core(document):
    """Part of the audit that describes the entry itself, not the test inventory."""
    return {
        "schema": document["schema"],
        "sources": document["sources"],
        "summary": {key: value for key, value in document["summary"].items()
                    if key not in _TEST_FIELDS},
        "routes": [{key: value for key, value in row.items() if key != "tests"}
                   for row in document["routes"]],
        "capabilities": document["capabilities"],
        "dispatch_branches": document["dispatch_branches"],
    }


def snapshot_markdown(document):
    lines = [SNAPSHOT_START, "| 指标 | 数值 |", "| --- | --- |"]
    lines += [f"| {label} | {value} |" for label, value in snapshot_rows(document)]
    lines.append(SNAPSHOT_END)
    return "\n".join(lines)


def update_report(path, document):
    """Replace the block between the audit snapshot markers in ``path``."""
    path = Path(path)
    text = path.read_text(encoding="utf-8")
    start, end = text.find(SNAPSHOT_START), text.find(SNAPSHOT_END)
    if start < 0 or end < start:
        raise ValueError(f"{path} has no {SNAPSHOT_START} ... {SNAPSHOT_END} block")
    block = snapshot_markdown(document)
    path.write_text(text[:start] + block + text[end + len(SNAPSHOT_END):],
                    encoding="utf-8")


def summary_text(document):
    summary = document["summary"]
    lines = [f"schema: {document['schema']}"]
    for key, label in SNAPSHOT_LABELS:
        lines.append(f"{label}: {summary[key]}")
    lines.append("routes_not_run_request: " + ", ".join(
        row["route"] for row in document["routes"]
        if not row["run_request"]["accepted"]))
    lines.append("route_primary_not_executed: " + ", ".join(
        row["route"] for row in document["routes"]
        if row["reachable"] and row["primary_script"]
        and not row["primary_in_handler_closure"]))
    lines.append("tier_C_script_only ids: " + ", ".join(
        row["id"] for row in document["capabilities"]
        if row["tier"] == "C_script_only"))
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--json", action="store_true", help="print the full audit JSON")
    parser.add_argument("--markdown", action="store_true", help="print the count table")
    parser.add_argument("--write-json", type=Path, help="write the full audit JSON to this path")
    parser.add_argument("--update-report", type=Path,
                        help="replace the audit snapshot block in this Markdown report")
    args = parser.parse_args(argv)
    document = audit()
    if args.write_json:
        args.write_json.parent.mkdir(parents=True, exist_ok=True)
        args.write_json.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n",
                                   encoding="utf-8")
    if args.update_report:
        update_report(args.update_report, document)
    if args.json:
        print(json.dumps(document, ensure_ascii=False, indent=2))
    elif args.markdown:
        print(snapshot_markdown(document))
    elif not args.write_json and not args.update_report:
        print(summary_text(document))


if __name__ == "__main__":
    main()
