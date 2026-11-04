import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

from .osd.registry import BUILT_IN_TYPES, ElementRegistry, OsdElementType, PlacedElement


CONFIG_DIR = Path.home() / ".piosd"
CONFIG_FILE = CONFIG_DIR / "config.json"

DEFAULT_LAYOUT_NAME = "Default"
SCHEMA_VERSION = 3   # V3: flat self-contained placements (no type_id/style nesting)

# Bundled Default.layout seeds the Default layout on first launch (no config
# file yet). Same .layout format the user can import/export.
BUNDLED_DEFAULT_LAYOUT = Path(__file__).resolve().parent / "Default.layout"

DEFAULT_ASPECT_RATIO = "16:9"
SUPPORTED_ASPECT_RATIOS = ("16:9", "4:3")

# Single-layout export format (for sharing one layout between machines).
LAYOUT_FILE_EXT = ".layout"
LAYOUT_FILE_VERSION = 2   # V2 .layout: flat placements, no custom_types
LAYOUT_FILE_FILTER = "PiOSD layout (*.layout)"


@dataclass
class LayoutStore:
    layouts: Dict[str, List[PlacedElement]] = field(default_factory=dict)
    active: str = DEFAULT_LAYOUT_NAME
    # Video aspect ratio is a global app setting, not per-layout. Persisted
    # at the top level of the config file.
    aspect_ratio: str = DEFAULT_ASPECT_RATIO
    # When true, the app starts directly into Screen B (fullscreen OSD) and
    # only reveals Screen A (configurator) after the overlay is closed.
    launch_osd_on_startup: bool = False

    def ensure_active(self) -> None:
        if not self.layouts:
            self.layouts[DEFAULT_LAYOUT_NAME] = []
            self.active = DEFAULT_LAYOUT_NAME
        elif self.active not in self.layouts:
            self.active = next(iter(self.layouts))
        if self.aspect_ratio not in SUPPORTED_ASPECT_RATIOS:
            self.aspect_ratio = DEFAULT_ASPECT_RATIO

    def names(self) -> List[str]:
        return list(self.layouts.keys())

    def active_placed(self) -> List[PlacedElement]:
        return self.layouts.get(self.active, [])


# ----- serialisation ------------------------------------------------
_PLACED_FIELDS = (
    "instance_id", "name", "field", "fmt", "unit", "width", "height",
    "color", "scale", "alignment", "icon", "x", "y", "script",
)


def _placed_to_dict(p: PlacedElement) -> dict:
    return {k: getattr(p, k) for k in _PLACED_FIELDS}


def _placed_from_dict_v3(d: dict) -> Optional[PlacedElement]:
    """Build a PlacedElement from a V3 entry. Returns None on malformed input."""
    try:
        script_val = d.get("script")
        return PlacedElement(
            instance_id=str(d["instance_id"]),
            name=str(d.get("name", "Custom")),
            field=str(d.get("field", "altitude")),
            fmt=str(d.get("fmt", "{value:.2f}")),
            unit=str(d.get("unit", "")),
            width=int(d.get("width", 4)),
            height=int(d.get("height", 3)),
            color=d.get("color"),
            scale=float(d.get("scale", 1.0)),
            alignment=str(d.get("alignment", "center")),
            icon=d.get("icon"),
            x=int(d.get("x", 0)),
            y=int(d.get("y", 0)),
            script=str(script_val) if script_val else None,
        )
    except Exception:
        return None


# ----- legacy (V1 / V2) reading ------------------------------------
def _legacy_type_lookup(data: dict) -> Dict[str, OsdElementType]:
    """Build a type_id → OsdElementType lookup from built-ins + V2 custom_types."""
    out: Dict[str, OsdElementType] = {t.type_id: t for t in BUILT_IN_TYPES}
    for t_data in data.get("custom_types", []) or []:
        try:
            t = OsdElementType(
                type_id=str(t_data["type_id"]),
                name=str(t_data.get("name", "Custom")),
                field=str(t_data.get("field", "altitude")),
                unit=str(t_data.get("unit", "")),
                fmt=str(t_data.get("fmt", "{value}")),
                width=int(t_data.get("width", 6)),
                height=int(t_data.get("height", 4)),
            )
        except Exception:
            continue
        out[t.type_id] = t
    return out


def _placed_from_legacy(p_data: dict, types: Dict[str, OsdElementType]) -> Optional[PlacedElement]:
    """V1/V2 placed entries had type_id + nested style. Resolve into the flat
    V3 PlacedElement using the type lookup. Drops placements whose type has
    gone missing."""
    try:
        t = types.get(str(p_data.get("type_id")))
        if t is None:
            return None
        style = p_data.get("style") or {}
        if not isinstance(style, dict):
            style = {}
        return PlacedElement(
            instance_id=str(p_data["instance_id"]),
            name=t.name,
            field=t.field,
            fmt=t.fmt,
            unit=t.unit,
            width=t.width,
            height=t.height,
            color=style.get("color"),
            scale=float(style.get("scale", 1.0)),
            alignment=str(style.get("alignment", "center")),
            icon=t.icon,
            x=int(p_data.get("x", 0)),
            y=int(p_data.get("y", 0)),
        )
    except Exception:
        return None


# ----- single-layout import / export --------------------------------
def export_layout_dict(name: str, placed: List[PlacedElement]) -> dict:
    """Build a self-contained, portable layout dict. Each placement is fully
    inline (V3 schema) — no separate type catalog needed at the receiving
    end."""
    return {
        "version": LAYOUT_FILE_VERSION,
        "name": name,
        "placed": [_placed_to_dict(p) for p in placed],
    }


def save_layout_file(path: Path, name: str, placed: List[PlacedElement]) -> None:
    """Atomically write a layout to ``path`` (caller should ensure the
    ``.layout`` suffix)."""
    data = export_layout_dict(name, placed)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2))
    tmp.replace(path)


def load_layout_file(path: Path) -> tuple:
    """Parse a .layout file. Returns ``(name, placed)``. Accepts V2 (flat
    placements) and V1 (type_id + custom_types) on the way in.

    Raises ``ValueError`` on malformed input.
    """
    try:
        data = json.loads(path.read_text())
    except Exception as exc:
        raise ValueError(f"could not read layout file: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("layout file root must be a JSON object")
    name = str(data.get("name") or path.stem or "Imported")
    items = data.get("placed", [])
    if not isinstance(items, list):
        raise ValueError("layout file is missing a 'placed' array")
    version = int(data.get("version", 1))
    placed: List[PlacedElement] = []
    if version >= 2:
        for d in items:
            p = _placed_from_dict_v3(d)
            if p is not None:
                placed.append(p)
    else:
        # Legacy V1 .layout had type_id + nested style + a custom_types section.
        types = _legacy_type_lookup(data)
        for d in items:
            p = _placed_from_legacy(d, types)
            if p is not None:
                placed.append(p)
    return name, placed


# ----- public API ---------------------------------------------------
def _seed_default_layout() -> List[PlacedElement]:
    """Read the bundled Default.layout so a first-launch user gets a curated
    layout instead of an empty grid. Falls back to [] on any error."""
    if not BUNDLED_DEFAULT_LAYOUT.exists():
        return []
    try:
        _name, placed = load_layout_file(BUNDLED_DEFAULT_LAYOUT)
        return placed
    except Exception:
        return []


def load_store() -> LayoutStore:
    if not CONFIG_FILE.exists():
        store = LayoutStore()
        seed = _seed_default_layout()
        if seed:
            store.layouts[DEFAULT_LAYOUT_NAME] = seed
        store.ensure_active()
        return store
    try:
        data = json.loads(CONFIG_FILE.read_text())
    except Exception:
        store = LayoutStore()
        store.ensure_active()
        return store

    version = int(data.get("version", 1))
    layouts: Dict[str, List[PlacedElement]] = {}

    if version >= 3:
        # Native V3
        for name, items in (data.get("layouts") or {}).items():
            if not isinstance(items, list):
                continue
            parsed = []
            for d in items:
                p = _placed_from_dict_v3(d)
                if p is not None:
                    parsed.append(p)
            layouts[str(name)] = parsed
        active = str(data.get("active") or next(iter(layouts), DEFAULT_LAYOUT_NAME))
    else:
        # V1 / V2 → V3 migration via type_id lookup.
        types = _legacy_type_lookup(data)
        if "layouts" in data and isinstance(data["layouts"], dict):
            for name, items in data["layouts"].items():
                if not isinstance(items, list):
                    continue
                parsed = []
                for d in items:
                    p = _placed_from_legacy(d, types)
                    if p is not None:
                        parsed.append(p)
                layouts[str(name)] = parsed
            active = str(data.get("active") or next(iter(layouts), DEFAULT_LAYOUT_NAME))
        else:
            # V1: flat "placed" list at the root → single Default layout.
            parsed = []
            for d in data.get("placed", []) or []:
                p = _placed_from_legacy(d, types)
                if p is not None:
                    parsed.append(p)
            layouts[DEFAULT_LAYOUT_NAME] = parsed
            active = DEFAULT_LAYOUT_NAME

    aspect = str(data.get("aspect_ratio") or DEFAULT_ASPECT_RATIO)
    launch_on_start = bool(data.get("launch_osd_on_startup", False))
    store = LayoutStore(
        layouts=layouts, active=active, aspect_ratio=aspect,
        launch_osd_on_startup=launch_on_start,
    )
    store.ensure_active()
    return store


def save_store(store: LayoutStore, registry: ElementRegistry) -> None:
    # ``registry`` is accepted for backward-compat with callers but no longer
    # needed — custom types are inlined on each placement.
    del registry
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    data = {
        "version": SCHEMA_VERSION,
        "active": store.active,
        "aspect_ratio": store.aspect_ratio,
        "launch_osd_on_startup": store.launch_osd_on_startup,
        "layouts": {
            name: [_placed_to_dict(p) for p in items]
            for name, items in store.layouts.items()
        },
    }
    tmp = CONFIG_FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2))
    tmp.replace(CONFIG_FILE)
