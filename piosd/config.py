import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

from .osd.registry import ElementRegistry, ElementStyle, OsdElementType, PlacedElement


CONFIG_DIR = Path.home() / ".piosd"
CONFIG_FILE = CONFIG_DIR / "config.json"

DEFAULT_LAYOUT_NAME = "Default"
SCHEMA_VERSION = 2


@dataclass
class LayoutStore:
    layouts: Dict[str, List[PlacedElement]] = field(default_factory=dict)
    active: str = DEFAULT_LAYOUT_NAME
    custom_types: List[OsdElementType] = field(default_factory=list)

    def ensure_active(self) -> None:
        if not self.layouts:
            self.layouts[DEFAULT_LAYOUT_NAME] = []
            self.active = DEFAULT_LAYOUT_NAME
        elif self.active not in self.layouts:
            self.active = next(iter(self.layouts))

    def names(self) -> List[str]:
        return list(self.layouts.keys())

    def active_placed(self) -> List[PlacedElement]:
        return self.layouts.get(self.active, [])


# ----- serialisation ------------------------------------------------
def _placed_to_dict(p: PlacedElement) -> dict:
    return {
        "instance_id": p.instance_id,
        "type_id": p.type_id,
        "x": p.x,
        "y": p.y,
        "style": asdict(p.style) if p.style is not None else None,
    }


def _placed_from_dict(d: dict) -> PlacedElement:
    style_data = d.get("style")
    style: Optional[ElementStyle] = None
    if isinstance(style_data, dict):
        try:
            style = ElementStyle(**{
                k: style_data[k] for k in ("color", "scale", "alignment") if k in style_data
            })
        except Exception:
            style = None
    return PlacedElement(
        instance_id=d["instance_id"],
        type_id=d["type_id"],
        x=int(d["x"]),
        y=int(d["y"]),
        style=style,
    )


def _custom_type_from_dict(d: dict) -> Optional[OsdElementType]:
    try:
        return OsdElementType(
            type_id=d["type_id"],
            name=d.get("name", "Custom"),
            field=d.get("field", "altitude"),
            unit=d.get("unit", ""),
            fmt=d.get("fmt", "{value}"),
            width=int(d.get("width", 6)),
            height=int(d.get("height", 4)),
            custom=True,
        )
    except Exception:
        return None


# ----- public API ---------------------------------------------------
def load_store() -> LayoutStore:
    if not CONFIG_FILE.exists():
        store = LayoutStore()
        store.ensure_active()
        return store
    try:
        data = json.loads(CONFIG_FILE.read_text())
    except Exception:
        store = LayoutStore()
        store.ensure_active()
        return store

    custom_types: List[OsdElementType] = []
    for t_data in data.get("custom_types", []):
        t = _custom_type_from_dict(t_data)
        if t is not None:
            custom_types.append(t)

    layouts: Dict[str, List[PlacedElement]] = {}
    if "layouts" in data and isinstance(data["layouts"], dict):
        for name, items in data["layouts"].items():
            if not isinstance(items, list):
                continue
            layouts[str(name)] = [_placed_from_dict(p) for p in items]
        active = str(data.get("active") or next(iter(layouts), DEFAULT_LAYOUT_NAME))
    else:
        # V1 migration: flat "placed" list becomes the Default layout.
        placed_data = data.get("placed", [])
        layouts[DEFAULT_LAYOUT_NAME] = [_placed_from_dict(p) for p in placed_data]
        active = DEFAULT_LAYOUT_NAME

    store = LayoutStore(layouts=layouts, active=active, custom_types=custom_types)
    store.ensure_active()
    return store


def save_store(store: LayoutStore, registry: ElementRegistry) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    data = {
        "version": SCHEMA_VERSION,
        "active": store.active,
        "layouts": {
            name: [_placed_to_dict(p) for p in items]
            for name, items in store.layouts.items()
        },
        "custom_types": [asdict(t) for t in registry.all() if t.custom],
    }
    tmp = CONFIG_FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2))
    tmp.replace(CONFIG_FILE)


# ----- legacy shim --------------------------------------------------
# Kept so external callers that hardcoded V1 names keep working.
def load_config():
    store = load_store()
    return store.active_placed(), store.custom_types


def save_config(placed: List[PlacedElement], registry: ElementRegistry) -> None:
    store = load_store()
    store.layouts[store.active] = list(placed)
    save_store(store, registry)
