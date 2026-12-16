"""나라장터·K-스타트업·기업마당의 '키 없이' 수집: 실제 응답 구조를 줄인 예시로 확인합니다."""
from datetime import datetime

from job_scout.sources import bizinfo, g2b, kstartup

NOW = datetime(2026, 12, 15, 9, 0)


def g2b_row(**kw):
    row = {
        "prcmBsneSeCdNm": "일반용역", "untyBidPbancNo": "R26BM01109252", "untyBidPbancOrd": "000",
        "bidPbancNm": "AI 전환&#40;AX&#41; 추진을 위한 ISP 수립 용역", "oderInstUntyGrpNm": "인천도시공사",
        "dmstNm": "인천도시공사", "pbancPstgDt": "2026/12/15 16:00&lt;br/&gt;&#40;2027/01/14 12:00&#41;",
        "scsbdMthdNm": "협상에의한계약", "linkInstPbancLnkUrl": None, "alotBgtAmt": None, "prspPrce": None,
    }
    row.update(kw)
    return row


def test_g2b_web_to_notice():
    n = g2b.web_to_notice(g2b_row())
    assert n.title == "AI 전환(AX) 추진을 위한 ISP 수립 용역"
    assert n.org == "인천도시공사"
    assert n.deadline == datetime(2027, 1, 14, 12, 0)
    assert n.url == "https://www.g2b.go.kr/link/PNPE027_01/single/?bidPbancNo=R26BM01109252&bidPbancOrd=000"
    assert n.summary == "일반용역 / 협상에의한계약"
    assert n.budget is None


def test_g2b_web_no_deadline_and_external_link():
    n = g2b.web_to_notice(g2b_row(pbancPstgDt="2026/12/15 11:33<br/>(-)", linkInstPbancLnkUrl="https://ebid.x/1",
                                  alotBgtAmt="80000000"))
    assert n.deadline is None and n.url == "https://ebid.x/1" and n.budget == 80_000_000


class FakeSession:
    def __init__(self):
        self.posts = []

    def get(self, url):
        self.warm = url

    def post_json(self, url, payload, headers=None):
        m = payload["dlBidPbancLstM"]
        self.posts.append((m["bidPbancNm"], m["startIndex"], m["fromBidDt"], m["toBidDt"]))
        return {"ErrorCode": 0, "result": [
            g2b_row(untyBidPbancNo=f"R{m['bidPbancNm']}1", bidPbancNm=f"{m['bidPbancNm']} 교육 용역"),
            g2b_row(untyBidPbancNo=f"R{m['bidPbancNm']}2", prcmBsneSeCdNm="물품"),
        ]}


def test_g2b_collect_web_keeps_only_services():
    s = FakeSession()
    out = g2b.collect_web(days=30, now=NOW, session=s)
    assert s.warm == "https://www.g2b.go.kr/"  # 쿠키 받기
    assert s.posts == [("AI", 1, "20261115", "20261215"), ("AX", 1, "20261115", "20261215")]
    assert sorted(n.title for n in out) == ["AI 교육 용역", "AX 교육 용역"]  # 물품 제외


def test_g2b_collect_uses_web_without_key(monkeypatch):
    monkeypatch.delenv("DATA_GO_KR_API_KEY", raising=False)
    called = {}
    monkeypatch.setattr(g2b, "collect_web", lambda **kw: called.setdefault("web", True) and [])
    g2b.collect(days=7, now=NOW)
    assert called == {"web": True}


KSTARTUP_HTML = """
<ul><li><!-- 메뉴 --><a href="#"><p class="tit">중소벤처24 통합로그인 사이트</p></a></li></ul>
<ul class="list">
<li class="notice"><!--공지글--><div class="inner"><div class="right">
 <div class="top"><span class="flag agency"> 공공</span><span class="flag type05">행사ㆍ네트워크</span><span class="flag day">D-23</span></div>
 <div class="middle"><a href='javascript:go_view(179999);'><div class="tit_wrap"><p class="tit">2027년 AI 바우처 공급기업 모집 공고</p></div></a></div>
 <div class="bottom"><span class="list"><i class="xi-info-o pr5"></i>AI바우처</span><span class="list"><i class="xi-info-o pr5"></i>창업진흥원</span>
 <span class="list"><i></i>등록일자 2026-12-14</span><span class="list"><i></i>시작일자 2026-12-21</span><span class="list"><i></i>마감일자 2027-01-07</span><span class="list"><i></i>조회 1,298</span></div>
</div></div></li>
</ul>"""


def test_kstartup_parse_web():
    [n] = kstartup.parse_web(KSTARTUP_HTML)
    assert n.title == "2027년 AI 바우처 공급기업 모집 공고"  # 메뉴 글자를 잡지 않음
    assert n.org == "창업진흥원"
    assert n.deadline == datetime(2027, 1, 7, 23, 59)
    assert n.summary == "행사ㆍ네트워크 / AI바우처"
    assert n.url.endswith("bizpbanc-ongoing.do?schM=view&pbancSn=179999")


def test_kstartup_collect_web_stops_when_no_new():
    pages = []

    def fake(url, params):
        pages.append(params["page"])
        return KSTARTUP_HTML  # 매 페이지 같은 공고(고정 공지)만 나옴
    assert len(kstartup.collect_web(fetch=fake)) == 1
    assert pages == [1, 2]


BIZINFO_HTML = """<table><tbody>
<tr>
  <td>1084</td>
  <td>
      기술
  </td>
  <td class="txt_l">
    <a href= "/sii/siia/selectSIIA200Detail.do?hashCode=&rowsSel=&rows=15&cpage=1&schEndAt=N&keyword=&pblancId=PBLN_000000000128408" title="페이지 이동">
      [서울] 2027년 AI 바우처 지원사업 공급기업 모집
    </a>
  </td>
  <td>
      2026-12-01 ~ 2027-01-15
  </td>
  <td>과학기술정보통신부</td>
  <td>정보통신산업진흥원</td>
  <td>2026-12-01</td>
  <td>1,234</td>
</tr>
<tr><td>2</td><td>창업</td><td class="txt_l"><a href="selectSIIA200Detail.do?pblancId=PBLN_2">상시 창업 패키지 바우처</a></td>
<td>상시 접수</td><td>중소벤처기업부</td><td>창업진흥원</td><td>2026-11-01</td><td>99</td></tr>
</tbody></table>"""


def test_bizinfo_parse_web():
    a, b = bizinfo.parse_web(BIZINFO_HTML)
    assert a.title == "[서울] 2027년 AI 바우처 지원사업 공급기업 모집"
    assert a.url.startswith("https://www.bizinfo.go.kr/sii/siia/selectSIIA200Detail.do?")
    assert a.extra["pblanc_id"] == "PBLN_000000000128408"
    assert a.org == "과학기술정보통신부 / 정보통신산업진흥원"
    assert a.deadline == datetime(2027, 1, 15, 23, 59)
    assert a.summary == "지원분야: 기술"
    assert b.deadline is None and b.url == "https://www.bizinfo.go.kr/sii/siia/selectSIIA200Detail.do?pblancId=PBLN_2"


def test_bizinfo_collect_web_errors_when_nothing_found():
    import pytest
    with pytest.raises(RuntimeError, match="찾지 못했습니다"):
        bizinfo.collect_web(fetch=lambda u, p: "<html></html>", pause=0)


def test_bizinfo_connection_error_is_friendly():
    import pytest

    def boom(url, params):
        raise ConnectionResetError(104, "Connection reset by peer")
    with pytest.raises(RuntimeError, match="국내 PC"):
        bizinfo.collect_web(fetch=boom, pause=0)


def test_bizinfo_collect_web_pages_until_no_new():
    asked = []

    def fake(url, params):
        asked.append(params["cpage"])
        if params["cpage"] == 1:
            return BIZINFO_HTML
        return BIZINFO_HTML.replace("PBLN_000000000128408", "PBLN_X").replace("PBLN_2", "PBLN_Y") if params["cpage"] == 2 else BIZINFO_HTML
    assert len(bizinfo.collect_web(fetch=fake, pause=0)) == 2
    assert asked == [1]  # 15건이 안 되는 페이지 = 마지막 페이지라 바로 멈춤
    assert url_ok(bizinfo.WEB_LIST_URL)


def url_ok(u):
    return u == "https://www.bizinfo.go.kr/sii/siia/selectSIIA200View.do"


def test_bizinfo_keeps_pages_before_disconnect(monkeypatch):
    monkeypatch.setattr(bizinfo, "WEB_PAGE_SIZE", 2)  # 첫 페이지가 꽉 찬 것으로 보게 함

    def fake(url, params):
        if params["cpage"] == 1:
            return BIZINFO_HTML
        raise ConnectionResetError(104, "reset")
    out = bizinfo.collect_web(fetch=fake, pause=0)
    assert len(out) == 2
    assert bizinfo.LAST_NOTE == "1페이지까지만 수집, 이후 접속 끊김"


def test_report_shows_note():
    from job_scout import report
    text = report.build([], {}, NOW, {"bizinfo": "1페이지까지만 수집, 이후 접속 끊김"})
    assert "2. 기업마당 - 없음 (1페이지까지만 수집, 이후 접속 끊김)" in text


def test_g2b_link_uses_bid_notice_number():
    from job_scout.sources import g2b as g
    n = g.web_to_notice(g2b_row(bidPbancUntyNo="R26BK01907531", bidPbancUntyOrd="000"))
    assert "bidPbancNo=R26BK01907531&bidPbancOrd=000" in n.url
