#!/usr/bin/env python3
"""fig-diagram 스킬의 명령: doctor, render, check. 표준 라이브러리만 사용."""

import sys
from pathlib import Path

if sys.version_info < (3, 10):  # noqa: UP036 - 낮은 버전에서 알아볼 수 있는 오류로 끝냄
    sys.exit("오류: Python 3.10 이상 필요")

# 이 파일과 이름이 같은 패키지를 먼저 찾도록 lib 를 맨 앞에 둠
sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))

from domyeon.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
