"""NIPA·SMTECH·IRIS 수집기: 실제 페이지 구조를 줄여 만든 예시로 확인합니다."""
import json
from datetime import datetime

from job_scout import filters
from job_scout.sources import iris, nipa, smtech

NIPA_HTML = """<table><tbody>
<tr><td>346</td><td><div class="point d-day"><b>D-10</b></div></td>
<td class="tl"><div class="co"><div><a href="/home/2-2/17000">
<!-- <span class="fc_blue mgr5 cate3">[사업화]</span> -->
2027년 AI 바우처 공급기업 모집 공고</a></div>
<div><span class="box bluebox">AI바우처</span><span class="bco">신청기간 : 2026-12-10 10:00 ~ 2026-12-24 15:00</span></div></div></td>
<td><span class="bco">홍길동</span></td><td><span class="bco">2026-12-10</span></td></tr>
<tr><td>345</td><td><div class="point d-day"><b>종료</b></div></td>
<td class="tl"><div class="co"><div><a href="/home/2-2/16982">끝난 공고</a></div>
<div><span class="box bluebox">사업</span><span class="bco">신청기간 : 2026-10-30 12:00 ~ 2026-11-30 15:00</span></div></div></td></tr>
<tr><td>300</td><td><div class="point d-day"><b>상시 모집</b></div></td>
<td class="tl"><div class="co"><div><a href="/home/2-2/16000">상시 수요기업 모집</a></div>
<div><span class="box bluebox">클라우드</span><span class="bco">신청기간 : 2026-01-01 00:00 ~ 2026-04-30 18:00</span></div></div></td></tr>
</tbody></table>"""

SMTECH_HTML = """<table class="tbl_base"><tbody>
<tr><td class="ac">1</td><td class="ac">SMTECH</td><td class="ac">신안보 분야</td>
<td><a href="/front/ifg/no/notice02_detail.do;jsessionid=ABC.x?buclYy=&amp;ancmId=S02885&amp;buclCd=S9J01&amp;searchCondition=&amp;searchKeyword=&amp;pageIndex=1" class="board">2027년 신성장 분야 &#034;신안보 분야&#034; 참여기업 모집공고</a></td>
<td class="ac">2026. 12. 07 ~ 2026. 12. 30</td><td class="ac">2026-12-07</td>
<td class="ac ll"><img src="/i.gif" alt="접수중" class="va_t"/></td></tr>
<tr><td class="ac">2</td><td class="ac">SMTECH</td><td class="ac">옛 사업</td>
<td><a href="/front/ifg/no/notice02_detail.do?ancmId=S1" class="board">끝난 R&amp;D 공고</a></td>
<td class="ac">2026. 10. 01 ~ 2026. 10. 30</td><td class="ac">2026-10-01</td>
<td class="ac ll"><img src="/i.gif" alt="접수완료" class="va_t"/></td></tr>
</tbody></table>"""


def test_nipa_parse():
    notices, rows = nipa.parse(NIPA_HTML)
    assert rows == 3
    assert [n.title for n in notices] == ["2027년 AI 바우처 공급기업 모집 공고", "상시 수요기업 모집"]
    a, always = notices
    assert a.url == "https://www.nipa.kr/home/2-2/17000"
    assert a.deadline == datetime(2026, 12, 24, 15, 0)
    assert a.summary == "사업: AI바우처"
    assert always.deadline is None  # 상시 모집은 마감일 없음


def test_nipa_collect_scans_pages_until_empty():
    pages = {1: NIPA_HTML, 2: NIPA_HTML.replace("17000", "17001").replace("16000", "16001"), 3: "<tbody></tbody>"}
    seen = []

    def fake(url, params):
        seen.append(params["curPage"])
        return pages[params["curPage"]]

    assert len(nipa.collect(fetch=fake)) == 4
    assert seen == [1, 2, 3]


def test_smtech_parse():
    notices, rows = smtech.parse(SMTECH_HTML)
    assert rows == 2
    [n] = notices
    assert n.title == '2027년 신성장 분야 "신안보 분야" 참여기업 모집공고'
    assert n.url == "https://www.smtech.go.kr/front/ifg/no/notice02_detail.do?buclYy=&ancmId=S02885&buclCd=S9J01"
    assert n.deadline == datetime(2026, 12, 30, 23, 59)
    assert filters.classify(n) == "R&D 분야"


def test_iris_collect():
    def fake(url, data):
        items = {"ancmIng": [{"ancmId": "025217", "ancmTl": "범부처 신속대응R&D 지정 과제", "sorgnNm": "한국산업기술기획평가원",
                              "blngGovdSeNm": "과학기술정보통신부", "rcveStrDe": "2026.12.08", "rcveEndDe": "2026.12.16",
                              "ancmNo": "KT_2026_010", "rcveSttSeNmLst": "공고접수중", "pbofrTpSeNmLst": "자유공모"}],
                 "ancmPre": [{"ancmId": "025157", "ancmTl": "2027년 AX실증밸리조성(R&D) 통합 공고",
                              "sorgnNm": "정보통신산업진흥원", "blngGovdSeNm": "다부처", "rcveEndDe": "2027.01.06"}]}
        return json.dumps({"paginationInfo": {"totalPageCount": 1}, "listBsnsAncmBtinSitu": items[data["ancmPrg"]]})

    a, b = iris.collect(fetch=fake)
    assert a.org == "과학기술정보통신부 > 한국산업기술기획평가원"
    assert a.deadline == datetime(2026, 12, 16, 23, 59)
    assert a.url.endswith("ancmId=025217&ancmPrg=ancmIng")
    assert filters.classify(a) == "R&D 분야" and filters.classify(b) == "AX 분야"


def test_test_notice_excluded():
    from job_scout.models import Notice
    assert filters.exclusion_reason(Notice(source="iris", title="test", url=""), datetime(2026, 12, 15)) == "시험용 공고"
