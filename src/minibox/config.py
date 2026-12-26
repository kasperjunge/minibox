"""The manifest is deliberately smaller than a Compose file."""

import re
from pathlib import Path
from typing import Annotated, Literal, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

NAME = r"^[a-z][a-z0-9-]{0,38}[a-z0-9]$|^[a-z]$"
LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
HOST = rf"^(?:{LABEL}\.)+[a-z]{{2,63}}$"
IMAGE = r"^[a-z0-9][a-z0-9._/-]*(?::[A-Za-z0-9_][A-Za-z0-9._-]{0,127}|@sha256:[a-f0-9]{64})$"
Port = Annotated[int, Field(ge=1024, le=65535)]


class App(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    name: str = Field(pattern=NAME)
    image: str | None = Field(default=None, pattern=IMAGE, max_length=300)
    port: Port = 8080
    data: bool = False
    memory_mb: int = Field(default=128, ge=32, le=4096)
    cpus: float = Field(default=0.5, gt=0, le=4, allow_inf_nan=False)
    access: Literal["local", "private", "protected", "public"] = "local"
    https_port: Port | None = None
    domain: str | None = Field(default=None, pattern=HOST, max_length=253)
    team: str | None = Field(default=None, pattern=rf"^{LABEL}$")
    audience: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if not self.image and (self.port != 8080 or self.data):
            raise ValueError("Static sites serve public/ on port 8080. Remove data and port.")
        if self.image and (".." in self.image or "//" in self.image):
            raise ValueError("Use a tagged image or digest.")
        if (self.access == "private") != (self.https_port is not None):
            raise ValueError("Only private apps require https_port, for example 8443.")
        if (self.access in {"public", "protected"}) != (self.domain is not None):
            raise ValueError("Set domain only for public or protected apps.")
        if self.access == "protected":
            if not self.team or not self.audience:
                raise ValueError("Protected apps require both team and audience from Access.")
        elif self.team or self.audience:
            raise ValueError("Only protected apps use team and audience.")
        return self

    @property
    def budget(self) -> int:
        return self.memory_mb + (128 if self.domain else 64)


MANIFEST = Path("minibox.yaml")
LEGACY_MANIFEST = Path("homedeploy.yaml")


def default_manifest() -> Path:
    if not MANIFEST.exists() and LEGACY_MANIFEST.exists():
        return LEGACY_MANIFEST
    return MANIFEST


def flat_yaml(raw: str) -> dict:
    if len(raw) > 16384:
        raise ValueError("YAML exceeds 16 KiB.")
    # All fields are scalars. Reject duplicates, nested objects and YAML merges.
    node = yaml.compose(raw, Loader=yaml.SafeLoader)
    if not isinstance(node, yaml.MappingNode):
        raise yaml.YAMLError("Expected a mapping in YAML.")
    seen = set()
    for k, v in node.value:
        if not isinstance(k, yaml.ScalarNode) or not isinstance(v, yaml.ScalarNode):
            raise yaml.YAMLError("Use flat key-value pairs in YAML.")
        if k.value in seen or k.value == "<<":
            raise ValueError(f"Duplicate or merged setting: {k.value}")
        seen.add(k.value)
    return yaml.safe_load(raw)


def load(path: Path) -> App:
    return App.model_validate(flat_yaml(path.read_text()))


def mount(app: App, manifest: Path, data: Path | None) -> Path | None:
    if app.data != (data is not None):
        raise ValueError("Use data: true together with --data PATH to mount /data read-only.")
    if not app.image:
        data = manifest.parent / "public"
        if data.is_symlink() or not (data / "index.html").is_file():
            raise ValueError("Create public/index.html in a dedicated public directory.")
        if any(p.is_symlink() or p.name.startswith(".") for p in data.rglob("*")):
            raise ValueError("Remove symlinks and hidden files from public/.")
    if data is None:
        return None
    data = data.expanduser().resolve(strict=True)
    if not data.is_dir() or data in (Path.home(), *Path.home().parents):
        raise ValueError("Pick a dedicated data directory.")
    if re.search(r"[\x00-\x1f$]", str(data)):
        raise ValueError("Unsupported character in data path.")
    return data
