"""Unit and new-output contracts shared by the spectrum entry points."""
import re
import unicodedata
from pathlib import Path


def scan_worksheet(book, name=None):
    """A workbook's tab order and active view are not specimen identifiers."""
    if name is None:
        if len(book.sheetnames) != 1:
            raise ValueError("多工作表不能默认选择当前或首个工作表；请指定精确工作表，或提供只含目标扫描的单表副本。")
        name = book.sheetnames[0]
    if not isinstance(name, str) or not name or name not in book.sheetnames:
        raise ValueError(f"Unknown worksheet {name!r}")
    sheet = book[name]
    if not hasattr(sheet, "iter_rows"):
        raise ValueError(f"{name!r} is not a numeric worksheet")
    return sheet


def _axis_key(header):
    return re.sub(r"[\s_()\[\]/-]", "", unicodedata.normalize("NFKC", str(header)).casefold())


def energy_scale(header):
    """Return the factor to eV for explicit energy axes; X/energy are conventional eV."""
    key = _axis_key(header)
    if key in {"x", "e", "energy", "photonenergy", "energyaxis", "能量", "光子能量"}:
        return 1.0
    match = re.fullmatch(r"(?:energy|photonenergy|incidentenergy|bindingenergy|e|能量|光子能量|结合能)?(kev|ev)", key)
    if not match:
        raise ValueError(f"Expected an energy axis in eV or keV, not {header!r}; declare the column unit")
    return 1000.0 if match[1] == "kev" else 1.0


def check_twotheta(header):
    """Q, d-spacing, theta and radian data are not 2theta in degrees."""
    key = _axis_key(header)
    if re.fullmatch(r"(?:2theta|twotheta|2θ|tth|angle|diffractionangle|衍射角|两倍衍射角|x)(?:degree[s]?|deg|°|度)?", key):
        return
    raise ValueError(f"Expected 2θ (2theta in degrees); got {header!r}. Convert Q, d-spacing or other axes explicitly.")


def new_output(path, *inputs):
    target = Path(path)
    if any(source is not None and target.resolve() == Path(source).resolve() for source in inputs):
        raise ValueError(f"Output aliases an input or another destination: {target}")
    if target.exists() or target.is_symlink():
        raise FileExistsError(f"Use a new output path: {target}")
    return target
