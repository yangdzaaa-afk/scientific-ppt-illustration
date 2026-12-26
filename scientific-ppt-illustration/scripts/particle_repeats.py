# SPDX-License-Identifier: MIT
"""Bounded, source-grounded comparison of particle-diameter replicate tables."""
import csv
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import re
import unicodedata


def particle_repeat_intent(request):
    """True only for separate frequencies on shared bins; False for unbound extra statistics."""
    t = "".join(unicodedata.normalize("NFKC", request).split()).strip("。.!")
    header = (r"(?:请)?(?:(?:根据|按照|按|使用)(?:这份|提供的)?(?:显微图)?配置[,;]?)?"
              r"(?:比较|对比|统计|汇总)(?:多次|多个|多组|不同|各次|各组)?(?:独立)?重复"
              r"(?:实验|测量)?的?粒径(?:分布|频率)")
    hit = re.match(header, t)
    if not hit or "分箱" not in t or not re.search("频率|百分比", t):
        return None
    each = r"(?:各次重复|各个重复|各重复|每个重复|各组|每组|各自)"
    scope = (r"[,;]?(?:按|用|采用|使用)(?:相同|同一|共同|统一)的?分箱[,;]?"
             rf"(?:(?:分别|逐组)(?:计算|统计|输出|列出)(?:{each})?|(?:计算|统计|输出|列出){each})"
             r"的?(?:粒径|分箱)?(?:频率|百分比)(?:[,;]?(?:不合并|不混合)(?:样本|各组|重复)?)?")
    return re.fullmatch(scope, t[hit.end():]) is not None


def repeat_declaration(cfg, *, check_pair=True):
    """Only declare the existing per-run count-frequency comparison, not an uncertainty analysis."""
    if not isinstance(cfg, dict) or cfg.get("mode") != "repeats":
        raise ValueError("Supply one microscopy configuration with mode=repeats and its referenced particle tables")
    if cfg.keys() - {"mode", "replicates", "diameter_unit", "bins"}:
        raise ValueError("Unsupported repeats option: this comparison computes separate bin frequencies only")
    unit_name = cfg.get("diameter_unit")
    rows = cfg.get("replicates")
    if not isinstance(unit_name, str) or not unit_name.strip() or "bins" not in cfg:
        raise ValueError("Declare a common diameter unit and common bins")
    if not isinstance(rows, list) or not rows or (check_pair and len(rows) < 2):
        raise ValueError("Supply two or more independent particle measurements")
    names = []
    for r in rows:
        if (not isinstance(r, dict) or not {"name", "source"} <= r.keys() <= {"name", "source", "unit"}
                or not isinstance(r["source"], str) or not r["source"].strip()):
            raise ValueError("Each replicate needs a name, an explicit particle table, and optionally its unit")
        name = r["name"]
        if not isinstance(name, str) or not name.strip() or name != name.strip() or name in ["Diameter", *names]:
            raise ValueError("Use distinct nonempty replicate names, separate from Diameter")
        names.append(name)
    return {"replicates": names, "diameter_unit": unit_name,
            "statistic": "percent of each repeat's own particle count; no pooling or uncertainty estimate"}


def read_tables(cfg, base, info):
    """Bind each diameter vector to one source; never pool or convert repetitions."""
    import numpy as np

    def unit(value):
        if not isinstance(value, str) or not value.strip():
            raise ValueError("Specify a nonempty diameter unit")
        # Equivalent Unicode spellings, not a scale conversion.
        return value.strip().replace("µ", "μ")

    declared = repeat_declaration(cfg, check_pair=False)
    wanted = unit(declared["diameter_unit"])
    names, values, seen_files, seen_tables, seen_images = [], [], set(), {}, set()
    info["repeat_sources"] = []
    for row in cfg["replicates"]:
        name, src = row["name"], row["source"]
        if "unit" in row and unit(row["unit"]) != wanted:
            raise ValueError("Replicate unit differs from requested diameter unit; no conversion is implicit")
        path = (base / src).resolve(strict=True)
        raw = path.read_bytes()
        pin = sha256(raw).hexdigest()
        if path in seen_files:
            raise ValueError("The same particle table cannot supply two independent replicates")
        seen_files.add(path)
        bound_image = None
        info["sources"][src] = pin
        evidence = {"name": name, "source": src, "table_sha256": pin, "unit": cfg["diameter_unit"],
                    "unit_basis": "replicate_declaration" if "unit" in row else "common_unit_declaration"}
        # Look beside the actual table (also for an alias/renamed export); a
        # filename is neither a calibration nor an acquisition identity.
        meta = path.with_name("measurements.json")
        if meta.is_symlink():
            raise ValueError("Review required: particle measurement report is a symbolic link")
        if meta.is_file():
            blob = meta.read_bytes()
            report = json.loads(blob.decode("utf-8-sig"))
            inp = report.get("input") if isinstance(report, dict) else None
            if not isinstance(inp, dict) or inp.get("mode") != "particles":
                raise ValueError("Adjacent measurements.json does not describe particle measurements; verify the source")
            recorded = unit(inp.get("unit", "px"))
            if unit(report.get("length_unit", recorded)) != recorded or recorded != wanted:
                raise ValueError("Repeat diameter unit differs from source calibration")
            expected = report.get("particle_table_sha256")
            if "particle_table_sha256" in report and expected != pin:
                raise ValueError("Particle table differs from its measurement report; verify the matched source")
            if expected is None and path.name != "particles.csv":
                raise ValueError("Cannot bind a renamed table to a legacy unpinned particle report")
            sources = report.get("sources", {})
            if not isinstance(sources, dict):
                raise ValueError("Invalid source digests in particle measurement report")
            img = sources.get(inp.get("source"))
            if img is not None and (not isinstance(img, str) or len(img) != 64
                                    or any(c not in "0123456789abcdef" for c in img)):
                raise ValueError("Invalid source-image digest in particle measurement report")
            if expected == pin:
                bound_image = img
            if img and img in seen_images:
                raise ValueError("Two particle tables refer to the same source image, not independent replicates")
            if img:
                seen_images.add(img)
            key = str(Path(src).with_name("measurements.json"))
            if (base / key).resolve() != meta:
                raise ValueError("Supply the actual table and its adjacent measurement report, not an ambiguous alias")
            info["sources"][key] = sha256(blob).hexdigest()
            evidence.update(unit_basis="matched_particle_report" if expected else "legacy_adjacent_report",
                            measurement_report=key, report_sha256=info["sources"][key], recorded_image_sha256=img)
        # Distinct acquisitions can have exactly equal measured geometry. Accept
        # equal table bytes only with distinct, table-bound image provenance.
        if pin in seen_tables and (not bound_image or not seen_tables[pin]):
            raise ValueError("Identical particle tables lack distinct acquisition evidence")
        seen_tables[pin] = bound_image
        reader = csv.reader(StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
        header = next(reader, [])
        if header[4:5] != ["diameter"] or header.count("diameter") != 1:
            raise ValueError("Expected one calibrated diameter column at position five")
        diameters = []
        for record in reader:
            if len(record) != len(header):
                raise ValueError("Particle records must match their table header")
            diameters.append(float(record[4]))
        a = np.array(diameters, dtype=float)
        if not len(a) or not np.isfinite(a).all() or np.any(a <= 0):
            raise ValueError("Expected positive particle diameters")
        names.append(name)
        values.append(a)
        info["repeat_sources"].append(dict(evidence, count=len(a)))
    if len(names) < 2:
        raise ValueError("Supply two or more independent particle measurements")
    info["statistic"] = declared["statistic"]
    return names, values
