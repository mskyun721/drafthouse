import re

from domyeon.findings import Finding

NAME = "보안"

# 값은 출력하지 않고 종류만 보고
_SECRETS = (
    ("개인 키", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("AWS 접근 키", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("GitHub 토큰", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b")),
    ("API 키", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}")),
    ("Slack 토큰", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}")),
)
_ASSIGNED = re.compile(
    r"(?i)\b(?:password|passwd|secret|token|api[_-]?key)\s*[:=]\s*[^\s\"',;|]{6,}"
)
_IPV4 = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])")
_URL = re.compile(r"\b[a-z][a-z0-9+.-]*://[^\s\"'<>|\])]+")
_INTERNAL_HOST = re.compile(r"\b[\w-]+(?:\.[\w-]+)*\.(?:internal|local|corp|lan|intra)\b")


def mask(text: str) -> str:
    """비밀 형태 문자열을 종류 이름으로 가린다."""
    for label, pattern in _SECRETS:
        text = pattern.sub(f"<{label} 가림>", text)
    return _ASSIGNED.sub("<비밀값 가림>", text)


def _addresses(text: str) -> list[str]:
    found = [m for m in _IPV4.findall(text) if all(int(part) <= 255 for part in m.split("."))]
    found += _URL.findall(text)
    found += [m.group(0) for m in _INTERNAL_HOST.finditer(text)]
    return list(dict.fromkeys(found))


def scan(secret_texts: list[str], address_texts: list[str]) -> list[Finding]:
    findings = []
    joined = "\n".join(secret_texts)
    kinds = [label for label, pattern in _SECRETS if pattern.search(joined)]
    if kinds:
        findings.append(Finding("error", NAME, f"비밀 형태 문자열: {', '.join(kinds)}"))
    if _ASSIGNED.search(joined):
        findings.append(Finding("warn", NAME, "비밀값 대입 형태 문자열 (password=, token= 등)"))
    addresses = _addresses("\n".join(address_texts))
    if addresses:
        shown = ", ".join(addresses[:3])
        more = f" 외 {len(addresses) - 3}개" if len(addresses) > 3 else ""
        findings.append(Finding("warn", NAME, f"주소 형태 문자열: {shown}{more} (공개 범위 확인)"))
    return findings
