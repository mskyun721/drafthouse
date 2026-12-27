import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from domyeon.errors import DomyeonError

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10
    tomllib = None

CONFIG_NAME = "domyeon.toml"

_TABLE = re.compile(r"^\[([\w.-]+)\]$")
_PAIR = re.compile(r"^([\w-]+)\s*=\s*(.+)$")


def _strip_comment(line: str) -> str:
    quoted = False
    for index, char in enumerate(line):
        if char == '"':
            quoted = not quoted
        elif char == "#" and not quoted:
            return line[:index]
    return line


def parse_toml_subset(text: str) -> dict:
    """tomllib 이 없는 3.10 용. 한 단계 테이블과 문자열·정수·불리언 값만 해석한다."""
    data: dict = {}
    table = data
    for raw in text.splitlines():
        line = _strip_comment(raw).strip()
        if not line:
            continue
        header = _TABLE.match(line)
        if header:
            if header.group(1) in data:
                raise ValueError(line)
            table = data.setdefault(header.group(1), {})
            continue
        pair = _PAIR.match(line)
        if not pair:
            raise ValueError(line)
        key, value = pair.group(1), pair.group(2).strip()
        if len(value) >= 2 and value[0] == value[-1] == '"' and '"' not in value[1:-1]:
            table[key] = value[1:-1]
        elif value in ("true", "false"):
            table[key] = value == "true"
        elif re.fullmatch(r"[+-]?\d+", value):
            table[key] = int(value)
        else:
            raise ValueError(line)
    return data


def parse_toml(text: str) -> dict:
    return parse_toml_subset(text) if tomllib is None else tomllib.loads(text)


@dataclass(frozen=True)
class Config:
    figures_dir: str = "figures"
    max_elements: int = 15
    body_width_px: int = 720
    min_font_px: int = 9
    max_lanes: int = 6


def _positive_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 1


def _relative_dir(value: object) -> bool:
    if not isinstance(value, str) or not value.strip():
        return False
    pure = PurePosixPath(value)
    return not pure.is_absolute() and not Path(value).is_absolute() and ".." not in pure.parts


def load_config(root: Path) -> Config:
    path = root / CONFIG_NAME
    if not path.is_file():
        raise DomyeonError(f"{CONFIG_NAME} 없음")
    broken = DomyeonError(f"{CONFIG_NAME} 을 읽을 수 없음")
    try:
        raw = parse_toml(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise broken from exc
    figures = raw.get("figures", {})
    if not isinstance(figures, dict):
        raise broken
    default = Config()
    config = Config(
        figures_dir=figures.get("dir", default.figures_dir),
        max_elements=figures.get("max_elements", default.max_elements),
        body_width_px=figures.get("body_width_px", default.body_width_px),
        min_font_px=figures.get("min_font_px", default.min_font_px),
        max_lanes=figures.get("max_lanes", default.max_lanes),
    )
    if not (
        _relative_dir(config.figures_dir)
        and _positive_int(config.max_elements)
        and _positive_int(config.body_width_px)
        and _positive_int(config.min_font_px)
        and _positive_int(config.max_lanes)
    ):
        raise broken
    return config


def find_config(folder: Path) -> Config:
    """폴더에서 위로 올라가며 처음 만나는 설정을 읽는다. 없으면 기본값."""
    start = folder.resolve()
    for candidate in (start, *start.parents):
        if (candidate / CONFIG_NAME).is_file():
            return load_config(candidate)
    return Config()
