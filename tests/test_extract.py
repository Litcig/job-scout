import zipfile

from tools import extract_text  # noqa: F401  (경로 확인용)


def test_hwpx_text_unescapes(tmp_path):
    from tools.extract_text import hwpx_text
    path = tmp_path / "a.hwpx"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("Contents/section0.xml",
                   '<hp:p id="1"><hp:run><hp:t>예산 &lt;1억&gt; 원</hp:t></hp:run></hp:p>')
    assert hwpx_text(path) == "예산 <1억> 원"
