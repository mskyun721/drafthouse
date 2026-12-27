import json

from test_content import elements, make

from domyeon.cli import main
from domyeon.figure.views import check_views, find_bundles

CONTEXT = "flowchart LR\n  user[사용자] -->|요청 HTTPS| shop[주문 시스템]\n"
CONTAINER = (
    "flowchart LR\n  user[사용자] -->|요청 HTTPS| api\n"
    "  subgraph shop [주문 시스템]\n    api[API] -->|조회 SQL| db[(DB)]\n  end\n"
)


def named(**names):
    return [{"id": key, "name": value} for key, value in names.items()]


def two_views(root, detail_elements):
    (root / "context").mkdir(parents=True)
    (root / "container").mkdir()
    make(root / "context", CONTEXT, "system-architecture", level="context", subject="shop",
         elements=named(user="사용자", shop="주문 시스템"))  # fmt: skip
    make(root / "container", CONTAINER, "system-architecture", level="container", subject="shop",
         elements=detail_elements)  # fmt: skip
    return find_bundles(root)


def messages(findings):
    return [(f.level, f.message) for f in findings]


def test_same_identifiers_across_levels(tmp_path, capsys):
    detail = named(user="사용자", shop="주문 시스템", api="API", db="DB")
    bundles = two_views(tmp_path, detail)
    assert [b.name for b in bundles] == ["container", "context"]
    assert messages(check_views(tmp_path, bundles)) == [
        ("ok", "대상 shop: 그림 2개, 공통 식별자 2개")
    ]
    assert main(["check", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "# container\n" in out and "# context\n" in out and "# 뷰 대조\n" in out


def test_mismatched_identifiers_fail(tmp_path):
    detail = named(customer="사용자", shop="주문", api="API", db="DB")
    path = tmp_path / "x"
    bundles = two_views(path, detail)
    found = messages(check_views(path, bundles))
    assert ("error", "대상 shop: 식별자 shop 의 이름이 그림마다 다름: "
            "주문 (container), 주문 시스템 (context)") in found  # fmt: skip
    assert ("error", "대상 shop: 같은 이름 사용자 에 다른 식별자: "
            "customer (container), user (context)") in found  # fmt: skip
    assert main(["check", str(path)]) == 1


def test_no_shared_identifiers_and_no_subject(tmp_path):
    bundles = two_views(tmp_path, named(api="API", db="DB", user2="고객", shop2="상점"))
    assert messages(check_views(tmp_path, bundles)) == [
        ("warn", "대상 shop: 그림 2개에 공통 식별자 없음")
    ]
    for folder in bundles:
        path = folder / "figure.json"
        data = json.loads(path.read_text())
        del data["subject"]
        path.write_text(json.dumps(data))
    assert check_views(tmp_path, bundles) == []


def test_single_bundle_folder_is_not_a_tree(tmp_path):
    make(
        tmp_path, CONTEXT, "system-architecture", level="context", elements=elements("user", "shop")
    )
    assert find_bundles(tmp_path) == [tmp_path]
    assert main(["check", str(tmp_path)]) == 0
