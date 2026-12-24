# SPDX-License-Identifier: MIT
"""Rebuild selected public studies with the normal CLI and no network downloads."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

GALLERY = Path(__file__).resolve().parent
CLI = GALLERY.parents[1] / "scientific-ppt-illustration/scripts/origin_figures.py"
SCENES = ("flow-cell", "interface", "furfural")
EXAMPLES = CLI.parents[1] / "examples"
ORGANIC = {
    "organic-mechanism": GALLERY / "organic-mechanism.json",
    "organic-pressure": GALLERY / "organic-pressure.json",
    "organic-plate": GALLERY / "organic-plate.json",
    "organic-electrons": EXAMPLES / "electrons.json",
    "organic-events": EXAMPLES / "organic-events.json",
    "organic-complex": EXAMPLES / "complex-structures.json",
    "organic-bio": EXAMPLES / "biomolecules.json",
    "organic-coordination": EXAMPLES / "coordination-bridges.json",
    "organic-route": EXAMPLES / "literature-route.json",
    "organic-rapamycin": EXAMPLES / "organic-rapamycin.json",
}
STUDIES = (*SCENES, "electro", "xas", "micro", "df", "ml", *ORGANIC)


def run(script, *args, python=sys.executable):
    # This byline applies to these new gallery examples only.
    env = dict(os.environ, SPI_AUTHOR="Scientific PPT Illustration contributors")
    subprocess.run([python, "-B", "-X", "utf8", script, *args], env=env, check=True)


def rebuild(name, args):
    print(f"Building {name}", flush=True)
    out = args.output / name
    if out.exists():
        raise FileExistsError(out)
    study = GALLERY / f"{name}-study"
    prepared = args.output / f"prepared-{name}"
    if name in ORGANIC:
        deck = out / "figure.pptx"
        config = ORGANIC[name]
        if name == "organic-plate":
            # Use the same structures, SI identifiers and reported values as the
            # original two series. Emit a portable, complete CLI recipe.
            recipe = json.loads(config.read_text(encoding="utf-8"))
            study = json.loads(ORGANIC["organic-pressure"].read_text(encoding="utf-8"))
            for group in recipe["pages"][0]["groups"]:
                prefix = group.pop("series")
                (group["entries"],) = [
                    page["entries"]
                    for page in study["pages"]
                    if page.get("entries")
                    and all(
                        row["id"].startswith(prefix) and "yield_text" in row
                        for row in page["entries"]
                    )
                ]
            prepared.mkdir(parents=True, exist_ok=False)
            config = prepared / "plate.json"
            config.write_text(json.dumps(recipe, ensure_ascii=False), encoding="utf-8")
        run(CLI, "organic", config, deck)
    elif name in SCENES:
        run(CLI, "scenes", GALLERY / f"{name}.json", out)
        deck = out / "scenes.pptx"
    else:
        deck = out / "figures.pptx"
        if name == "micro":
            run(CLI, "micro", study / "study.json", prepared, "--build", out)
        else:
            if name in ("df", "ml"):
                python = args.fields_python if name == "df" else sys.executable
                run(study / "prepare.py", prepared, python=python)
                request = prepared / "request.json"
            else:
                request = study / (
                    "figure.json" if name == "electro" else "request.json"
                )
            run(CLI, "build", request, out)
        if args.recover:
            run(CLI, "recover", out, args.output / f"recovered-{name}")
    if args.preview or args.roundtrip:
        extra = ["--roundtrip"] if args.roundtrip else []
        run(
            CLI,
            "preview",
            deck,
            out / "preview",
            "--width-px",
            str(args.width_px),
            *extra,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "output", type=Path, help="New working directory outside the gallery"
    )
    parser.add_argument("--only", choices=STUDIES, nargs="+", default=STUDIES)
    parser.add_argument(
        "--fields-python", default=sys.executable, help="Python with PyVista for Fe31"
    )
    parser.add_argument(
        "--preview", action="store_true", help="Export each page via PowerPoint"
    )
    parser.add_argument("--width-px", type=int, default=2400)
    parser.add_argument(
        "--roundtrip", action="store_true", help="Also save a separate PowerPoint copy"
    )
    parser.add_argument(
        "--recover", action="store_true", help="Read back the embedded Origin datasets"
    )
    args = parser.parse_args()
    args.output = args.output.resolve()
    if args.output.is_relative_to(GALLERY):
        parser.error("Keep the gallery inputs and generated work separate")
    for name in dict.fromkeys(args.only):
        rebuild(name, args)


if __name__ == "__main__":
    main()
