from datetime import datetime

import pytest

from job_scout import config, filters, report
from job_scout.models import Notice
from job_scout.sources import bizinfo, g2b, kstartup
from job_scout.util import parse_krw

NOW = datetime(2026, 12, 15, 9, 0)


def n(title, source="bizinfo", **kw):
    return Notice(source=source, title=title, url="http://x", **kw)


@pytest.fixture(autouse=True)
def keys(monkeypatch):
    monkeypatch.setenv("DATA_GO_KR_API_KEY", "test")
    monkeypatch.setenv("BIZINFO_API_KEY", "test")


# --- 금액 ---
@pytest.mark.parametrize("raw,expected", [
    ("50,000,000", 50_000_000), ("5천만원", 50_000_000), ("1억 2천만원", 120_000_000),
    (120000000, 120_000_000), ("", None), ("0", None), ("미정", None),
])
def test_parse_krw(raw, expected):
    assert parse_krw(raw) == expected


# --- 선별 기준 ---
def reason(notice):
    return filters.exclusion_reason(notice, NOW)


def test_closed_excluded():
    assert reason(n("AI 바우처 지원사업", deadline=datetime(2026, 12, 1))) == "마감"


def test_overseas_excluded():
    assert reason(n("2027 글로벌 AI 진출 지원사업")) == "해외 사업"


@pytest.mark.parametrize("title", [
    "2026/27년 EIPP 필리핀 전자정부 클라우드 고도화 및 AI 행정 서비스 역량 강화",
    "몽골 AI 행정 시스템 구축 ODA 사업",
    "KOICA 우즈베키스탄 디지털 정부 역량강화 용역",
])
def test_overseas_countries_and_oda(title):
    assert reason(n(title, source="g2b", budget=200_000_000)) == "해외 사업"


def test_region_rules():
    assert reason(n("[부산] AI 바우처 지원사업")).startswith("수행 불가 지역")
    assert reason(n("[서울] AI 바우처 지원사업")) is None
    assert reason(n("[충북] AX 공급기업 모집")) is None
    assert reason(n("AI 바우처", source="kstartup", region="전국")) is None
    assert reason(n("AI 바우처", source="kstartup", region="경기")) is None  # 수도권 가능
    assert reason(n("AI 바우처", source="kstartup", region="대전")).startswith("수행 불가 지역")
    assert reason(n("AI 바우처 지원사업")) is None  # 지역 정보 없으면 포함


def test_budget_rule():
    assert reason(n("AI 교육 용역", source="g2b", budget=50_000_000)) == "사업비 5천만 원 이하"
    assert reason(n("AI 교육 용역", source="g2b", budget=50_000_001)) is None
    assert reason(n("AI 교육 용역", source="g2b")) is None  # 예산 모르면 포함


def test_unrelated_field():
    assert reason(n("화장품 바우처 지원사업")) == "무관 분야"
    assert reason(n("제조 AI 특화 공급기업 모집")) is None  # AI와 같이 있으면 애매 → 포함


def test_keyword_relevance():
    assert reason(n("소상공인 임대료 안내")) == "키워드 무관"
    assert reason(n("MAINTENANCE 용역", source="g2b")) == "키워드 무관"  # 'AI' 부분일치 아님
    assert reason(n("아무 공고", source="nipa")) is None  # NIPA는 전체


def test_classify():
    assert filters.classify(n("생성형 AI 교육 용역")) == "교육 분야"
    assert filters.classify(n("AI 융합인재 양성 부트캠프 운영")) == "교육 분야"
    assert filters.classify(n("스타트업 연계 AI 마케팅 컨설팅 프로젝트 운영 용역")) == "컨설팅 분야"
    assert filters.classify(n("AI 교육 및 컨설팅 운영")) == "교육 분야"  # 둘 다면 교육
    assert filters.classify(n("경기도교육청 AI 플랫폼 구축")) == "기타 분야"  # 기관 이름 속 '교육'
    assert filters.classify(n("AX 전환 지원 공급기업 모집")) == "기타 분야"
    assert filters.classify(n("중소기업 기술개발 사업")) == "기타 분야"


@pytest.mark.parametrize("title,source,budget,expected", [
    ("AI 통합운영시스템 구축 및 최적화 용역", "g2b", 11_774_950_000, "개발 용역 사업비 5억 원 초과"),
    ("AI 통합운영시스템 구축 및 최적화 용역", "g2b", 500_000_000, None),        # 5억 원은 포함
    ("AI 통합운영시스템 구축 및 최적화 용역", "g2b", None, None),               # 사업비 미표기는 그대로
    ("AI 교육 운영 용역", "g2b", 800_000_000, None),                          # 개발 용역 아님
    ("AI 반도체 설계 검증 플랫폼 구축 용역", "g2b", 200_000_000, "딥테크 분야"),
    ("AI 신약 스크리닝 프로그램 고도화 용역", "g2b", 210_000_000, "딥테크 분야"),
    ("AI·로봇 전문가 양성 교육 운영", "g2b", 80_000_000, None),               # 딥테크라도 교육은 남김
    ("2027 바이오 AI 기업 지원사업 공고", "bizinfo", None, "딥테크 분야"),     # 지원사업에도 적용
])
def test_dev_budget_and_deeptech(title, source, budget, expected):
    assert reason(n(title, source=source, budget=budget, deadline=datetime(2027, 1, 20))) == expected


def test_new_exclusions_go_to_watch_with_reason():
    now = datetime(2026, 12, 21, 10)
    big = n("AI 학습지원 플랫폼 구축 용역", source="g2b", budget=1_200_000_000, deadline=datetime(2027, 1, 20))
    deep = n("AI 기반 반도체 교육 플랫폼 운영사 모집", source="bizinfo", deadline=datetime(2027, 1, 20))
    deep2 = n("AI 반도체 기업 지원 플랫폼 구축", source="g2b", budget=200_000_000, deadline=datetime(2027, 1, 20))
    kept, dropped = filters.select([big, deep2], now)
    watch = filters.watch_list(dropped, now)
    reasons = {w.title: w.extra["watch_reason"] for w in watch}
    assert reasons.get("AI 학습지원 플랫폼 구축 용역", "").startswith("개발 용역 사업비 5억 원 초과(12억")
    assert all(w.extra["watch_reason"] for w in watch)
    assert filters.classify(deep) == "교육 분야" and not filters.is_deeptech(deep)


def test_select_flags_and_dedup():
    items = [
        n("AI 바우처 공급기업 모집", deadline=datetime(2026, 12, 20)),
        n("AI 바우처 공급기업 모집", source="kstartup", deadline=datetime(2026, 12, 20)),
        n("AI 교육 운영 용역", source="g2b", budget=100_000_000, deadline=datetime(2027, 2, 1)),
    ]
    kept, dropped = filters.select(items, NOW)
    assert len(kept) == 2 and dropped[0][1] == "중복"
    assert kept[0].flags == ["기한 짧음"]
    assert kept[1].flags == ["교육"]


# --- 사이트 수집기 (가짜 응답) ---
def test_g2b_collect():
    calls = []

    def fake(url, params):
        calls.append(params["bidNtceNm"])
        return {"response": {"header": {"resultCode": "00"}, "body": {"totalCount": 1, "items": [{
            "bidNtceNo": f"R26BK{len(calls)}", "bidNtceOrd": "000", "bidNtceNm": f"{params['bidNtceNm']} 활용 교육 용역",
            "ntceInsttNm": "조달청", "dminsttNm": "충청북도교육청", "bidClseDt": "2027-01-10 10:00:00",
            "asignBdgtAmt": "120000000", "bidNtceDtlUrl": "https://www.g2b.go.kr/x",
        }]}}}

    out = g2b.collect_api(now=NOW, fetch=fake)
    assert calls == ["AI", "AX"]
    assert len(out) == 2
    assert out[0].org == "충청북도교육청 / 조달청"
    assert out[0].budget == 120_000_000
    assert out[0].deadline == datetime(2027, 1, 10, 10, 0)


def test_g2b_api_error():
    err = {"OpenAPI_ServiceResponse": {"cmmMsgHeader": {"returnAuthMsg": "등록되지 않은 서비스키"}}}
    with pytest.raises(RuntimeError, match="등록되지 않은 서비스키"):
        g2b.collect_api(now=NOW, fetch=lambda u, p: err)


def test_g2b_missing_key(monkeypatch):
    monkeypatch.delenv("DATA_GO_KR_API_KEY")
    with pytest.raises(RuntimeError, match="DATA_GO_KR_API_KEY"):
        g2b.collect_api(now=NOW, fetch=lambda u, p: {})


def test_bizinfo_collect():
    data = {"jsonArray": [{
        "pblancNm": "[서울] 2027년 AI 바우처 지원사업 공급기업 모집", "pblancUrl": "/web/lay1/bbs/S1T122C128/AS/74/view.do?pblancId=PBLN_1",
        "jrsdInsttNm": "과학기술정보통신부", "excInsttNm": "정보통신산업진흥원",
        "reqstBeginEndDe": "20261201 ~ 20270115", "bsnsSumryCn": "<p>AI 솔루션 공급기업 &amp; 수요기업 매칭</p>",
        "trgetNm": "중소기업",
    }]}
    [x] = bizinfo.collect_api(fetch=lambda u, p: data)
    assert x.url.startswith("https://www.bizinfo.go.kr/web/")
    assert x.org == "과학기술정보통신부 / 정보통신산업진흥원"
    assert x.deadline == datetime(2027, 1, 15, 23, 59)
    assert x.summary == "AI 솔루션 공급기업 & 수요기업 매칭"


def test_kstartup_collect():
    data = {"totalCount": 1, "data": [{
        "biz_pbanc_nm": "AX 실증 패키지 지원사업", "pbanc_ntrp_nm": "창업진흥원", "pbanc_rcpt_bgng_dt": "20261201",
        "pbanc_rcpt_end_dt": "20270105", "detl_pg_url": "https://www.k-startup.go.kr/x",
        "supt_regin": "전국", "aply_trgt_ctnt": "창업 7년 이내 기업", "pbanc_ctnt": "AX 실증 지원",
    }]}
    [x] = kstartup.collect_api(fetch=lambda u, p: data)
    assert x.region == "전국" and x.target == "창업 7년 이내 기업"
    assert x.deadline == datetime(2027, 1, 5, 23, 59)


# --- 보고서 ---
def test_report_format():
    kept, _ = filters.select([
        n("AI 교육 운영 용역", source="g2b", budget=100_000_000, deadline=datetime(2027, 2, 1, 10, 0), org="충북교육청"),
        n("AI 바우처 공급기업 모집", deadline=datetime(2026, 12, 20)),
        n("창업 패키지 지원사업 안내", deadline=datetime(2027, 1, 20)),  # 적합도 낮음
    ], NOW)
    text = report.build(kept, {"nipa": "수집기 준비 중"}, NOW)
    lines = text.splitlines()
    assert lines[0] == "◎ 공고리서치 현황_261215"
    assert lines[1] == "1. 나라장터 - 1개"
    assert lines[2] == "2. 기업마당 - 1개"
    assert lines[3] == "3. K-스타트업 - 없음"
    assert lines[4] == "4. NIPA - 미수집 (수집기 준비 중)"
    assert "◎ 나라장터 공고리서치_261215" in text
    assert "◎ 지원사업 공고리서치_261215" in text
    assert "◎ R&D 공고리서치_261215" in text
    assert "● 교육 분야" in text
    assert "● 컨설팅 분야\n\n없음" in text  # 공고 없는 분야는 '없음'
    assert "● 기타 분야" in text
    assert "1. AI 교육 운영 용역" in text
    assert "- 발주부서 : 충북교육청" in text
    assert "- 사업비 : 1억원" in text
    assert "- 마감일 : 2027-02-01 10:00" in text
    assert "- 신청대상 : 공고문 확인 필요" in text
    assert "그 외 새 공고 1건 (적합도 낮음)" in text
    assert text.index("나라장터 공고리서치") < text.index("지원사업 공고리서치") < text.index("R&D 공고리서치")
    # 지원사업은 분야(●)를 나누지 않고 바로 번호 목록
    support = text[text.index("◎ 지원사업"):text.index("◎ R&D")]
    assert "●" not in support
    assert "◎ 지원사업 공고리서치_261215\n\n1. AI 바우처 공급기업 모집" in support


@pytest.mark.parametrize("text,expected", [
    ("20261201 ~ 20270115", datetime(2027, 1, 15, 23, 59)),
    ("2026. 12. 07 ~ 2026. 12. 30", datetime(2026, 12, 30, 23, 59)),
    ("2026-12-10 10:00 ~ 2026-12-24 15:00", datetime(2026, 12, 24, 15, 0)),
    ("상시 접수", None),
])
def test_last_date_in(text, expected):
    from job_scout.util import last_date_in
    assert last_date_in(text) == expected


@pytest.mark.parametrize("title,expected", [
    ("2027년 영등포구 AI교육 운영 용역", None),
    ("VLA 기반 AI 로봇 자율작업 알고리즘 성능검증 연구", "딥테크 분야"),
    ("「전문대학 혁신지원사업」전공 교과목 AI 연계 고도화 콘텐츠 개발 용역", None),  # 고도화+콘텐츠 → 교육
    ("AI 융합인재 양성 교육과정 고도화 개발 용역", None),
    ("미래교원 역량 강화를 위한 AI 마이크로티칭 랩 구축 사업", "구매·시설 용역"),
    ("피지컬 AI 실습용 휴머노이드 로봇 구매 및 연계교육", "구매·시설 용역"),
    ("AI 첨단강의실 인테리어 공사", "구매·시설 용역"),
    ("[대학혁신] AI-NTree 및 토익캠프 위탁급식 용역", "구매·시설 용역"),
    ("도시과학빅데이터‧AI연구원 슈퍼컴퓨터 서버실 7차 클러스터 구축", "구매·시설 용역"),
    ("AI연구원 홍보 영상 제작 용역", "교육·R&D·AI솔루션 아님"),
    # AI 플랫폼·솔루션 구축·고도화·도입 용역은 포함 (노션 아카이빙 DB에 올린 공고들)
    ("AI 기반 학사관리시스템 고도화", None),
    ("AI 전환(AX) 추진을 위한 ISP 수립 용역", None),
    ("한국열린사이버대학교 AI 학습 매니저 및 서비스 플랫폼 고도화 사업", None),
    ("AI 기반 서·논술형 평가 평가지원시스템 솔루션 도입 및 운영 용역", None),
    ("소상공인 AI 서비스 구축 용역(2차)", None),
    ("JJ-Advisor HyperAI 의사결정 지원체계 고도화 용역", None),
])
def test_g2b_education_rnd_only(title, expected):
    assert reason(n(title, source="g2b")) == expected


def test_g2b_rnd_flag_and_missing_budget_shown():
    kept, _ = filters.select([n("AI 알고리즘 성능검증 연구 용역", source="g2b", deadline=datetime(2027, 2, 1))], NOW)
    assert kept[0].flags == ["R&D"]
    assert "- 사업비 : 공고문 확인 필요" in report.build(kept, {}, NOW)


def test_markdown_report_has_clickable_links():
    kept, _ = filters.select([
        n("[서울] AI 교육 운영 용역", source="g2b", budget=100_000_000, deadline=datetime(2026, 12, 20)),
    ], NOW)
    md = report.build_markdown(kept, {"bizinfo": "접속 실패"}, NOW)
    assert md.startswith("# ◎ 공고리서치 현황_261215")
    assert "2. 기업마당 - 미수집 (접속 실패)" in md
    assert "1. [서울] AI 교육 운영 용역" in md  # 템플릿 상자 안
    assert "- [［서울］ AI 교육 운영 용역](http://x)" in md  # 누를 수 있는 링크



@pytest.mark.parametrize("title,source,expected", [
    ("2026년 청년창업가 정주여건 지원(대구 AI 활용 청년 기술창업 지원사업)", "bizinfo", "수행 불가 지역(대구)"),
    ("2026년 경북AI데이터센터 테스트베드 실증지원 공고", "bizinfo", "수행 불가 지역(경북)"),
    ("서울시 AI 바우처 지원사업", "bizinfo", None),
    ("충북도 AX 공급기업 모집", "kstartup", None),
    ("부산대학교 창업지원단 AI 바우처 지원사업", "bizinfo", None),  # 학교 이름은 지역 아님
    ("2027년 일본 도쿄 K-ITㆍAI DX 전시회 한국관 참가기업 모집", "bizinfo", "해외 사업"),
    ("2026년 데이터 가치평가 컨설팅 안내", "bizinfo", "키워드 무관"),  # '데이터'만으로는 AI 분야 아님
])
def test_bizinfo_region_overseas_keywords(title, source, expected):
    assert reason(n(title, source=source)) == expected


# ---------------------------------------------------------------------------
# 새 공고만 보기
# ---------------------------------------------------------------------------
from job_scout import window  # noqa: E402


@pytest.mark.parametrize("now,start,end", [
    (datetime(2026, 12, 16, 17, 3), datetime(2026, 12, 15, 17), datetime(2026, 12, 16, 17)),  # 수요일
    (datetime(2026, 12, 14, 17, 3), datetime(2026, 12, 11, 17), datetime(2026, 12, 14, 17)),  # 월요일 → 금요일부터
    (datetime(2026, 12, 16, 10, 0), datetime(2026, 12, 15, 17), datetime(2026, 12, 16, 10)),  # 17시 전 수동 실행
    (datetime(2026, 12, 19, 12, 0), datetime(2026, 12, 18, 17), datetime(2026, 12, 19, 12)),  # 토요일
])
def test_window(now, start, end):
    assert window.window(now) == (start, end)


def test_is_new():
    start, end = datetime(2026, 12, 15, 17), datetime(2026, 12, 16, 17)
    timed = n("a", source="g2b")
    timed.posted_has_time = True
    timed.posted = datetime(2026, 12, 15, 16, 59)
    assert not window.is_new(timed, start, end, set())
    timed.posted = datetime(2026, 12, 15, 17, 30)
    assert window.is_new(timed, start, end, set())
    timed.posted = datetime(2026, 12, 16, 17, 1)
    assert not window.is_new(timed, start, end, set())

    dated = n("b")
    dated.posted = datetime(2026, 12, 15)  # 날짜만: 전 영업일이면 후보
    assert window.is_new(dated, start, end, set())
    assert not window.is_new(dated, start, end, {dated.key})  # 어제 이미 보고함
    dated.posted = datetime(2026, 12, 14)
    assert not window.is_new(dated, start, end, set())

    unknown = n("c")
    assert window.is_new(unknown, start, end, set())
    assert not window.is_new(unknown, start, end, {unknown.key})


def test_seen_roundtrip(tmp_path):
    window.save_seen(tmp_path, {"g2b:x": "2026-12-15", "nipa:y": "2026-12-16"})
    seen = window.load_seen(tmp_path)
    assert seen == {"g2b:x": "2026-12-15", "nipa:y": "2026-12-16"}
    assert window.seen_before(seen, datetime(2026, 12, 16).date()) == {"g2b:x"}
    (tmp_path / "seen.json").write_text('["old:z"]', encoding="utf-8")  # 예전 형식
    assert window.load_seen(tmp_path) == {"old:z": "0000-00-00"}


@pytest.mark.parametrize("now,finalized,expected", [
    # 12/16(수) 17:03 정규 실행 → 12/16 마감 정리
    (datetime(2026, 12, 16, 17, 3), "2026-12-15", ["2026-12-16"]),
    # 같은 날 18시에 또 돌면 12/16 정리를 새로 고침
    (datetime(2026, 12, 16, 18, 7), "2026-12-16", ["2026-12-16"]),
    # 17:03 실행이 밀려 다음날 새벽에 돌아도 12/16 기준으로 정리
    (datetime(2026, 12, 17, 3, 44), "2026-12-15", ["2026-12-16"]),
    # 이미 정리했으면 다음날 아침에는 할 일 없음
    (datetime(2026, 12, 17, 9, 7), "2026-12-16", []),
    # 이틀 빠지면 이틀 다
    (datetime(2026, 12, 17, 17, 5), "2026-12-15", ["2026-12-16", "2026-12-17"]),
    # 월요일 아침: 금요일 정리가 빠졌으면 금요일
    (datetime(2026, 12, 21, 9, 7), "2026-12-17", ["2026-12-18"]),
])
def test_days_to_close(now, finalized, expected):
    fin = datetime.strptime(finalized, "%Y-%m-%d").date()
    assert [f"{d}" for d in window.days_to_close(now, fin)] == expected


def test_report_window_fixed_and_preview_day():
    assert window.report_window(datetime(2026, 12, 21).date()) == (datetime(2026, 12, 18, 17), datetime(2026, 12, 21, 17))
    assert window.preview_day(datetime(2026, 12, 17, 10)) == datetime(2026, 12, 17).date()
    assert window.preview_day(datetime(2026, 12, 17, 17, 5)) is None
    assert window.preview_day(datetime(2026, 12, 19, 10)) == datetime(2026, 12, 21).date()  # 토 → 월


def test_late_run_keeps_daily_window(tmp_path, monkeypatch):
    """17시 실행이 다음날 새벽으로 밀려도 전날 보고서는 '전 영업일 17시 ~ 전날 17시' 기준."""
    from job_scout import cli
    x = n("AI 교육 운영 용역", source="g2b", budget=100_000_000, deadline=datetime(2027, 1, 20))
    x.posted, x.posted_has_time = datetime(2026, 12, 16, 16, 30), True    # 12/16 보고서 몫
    y = n("AI 챗봇 구축 용역", source="g2b", budget=100_000_000, deadline=datetime(2027, 1, 20))
    y.posted, y.posted_has_time = datetime(2026, 12, 17, 2, 0), True       # 12/17 보고서 몫
    monkeypatch.setattr(cli, "COLLECTORS", {"g2b": type("C", (), {"collect": staticmethod(lambda **k: [x, y])})})
    monkeypatch.setattr(cli.g2b_source, "add_bid_limits", lambda *a, **k: 0)

    class Late(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 17, 3, 44)
    monkeypatch.setattr(cli, "datetime", Late)
    window.save_finalized(tmp_path, datetime(2026, 12, 15).date())
    assert cli.main(["--sites", "g2b", "--out", str(tmp_path)]) == 0
    import json
    d16 = json.loads((tmp_path / "data" / "2026-12-16.json").read_text(encoding="utf-8"))
    d17 = json.loads((tmp_path / "data" / "2026-12-17.json").read_text(encoding="utf-8"))
    assert [i["title"] for i in d16["groups"][0]["items"]] == ["AI 교육 운영 용역"] and d16["final"]
    assert [i["title"] for i in d17["groups"][0]["items"]] == ["AI 챗봇 구축 용역"] and not d17["final"]
    assert window.load_finalized(tmp_path) == datetime(2026, 12, 16).date()
    assert json.loads((tmp_path / "latest.json").read_text(encoding="utf-8"))["date"] == "2026-12-17"


@pytest.mark.parametrize("title,source,high", [
    ("2026년 초중고 AI교육 성과 공유 주간 운영 위탁 용역", "g2b", True),
    ("2026년 AI 바우처 지원사업 공급기업 모집", "bizinfo", True),
    ("중소기업 AX 전환 지원사업 수행기관 모집", "kstartup", True),
    ("2027년 인공지능 핵심기술 개발 과제 공고", "iris", True),
    ("2026년 소상공인 AI 활용 교육 참가자 모집", "bizinfo", False),
    ("2026년 예비창업패키지 예비창업자 모집", "kstartup", False),
    ("2026년 수출바우처 설명회", "bizinfo", False),
    ("2027년 소재부품 기술개발사업 공고", "smtech", False),
    ("소상공인 AI 서비스 구축 용역(2차)", "g2b", True),  # 나라장터는 수혜 대상 감점 없음
    ("JJ-Advisor HyperAI 의사결정 지원체계 고도화 용역", "g2b", True),
    ("AI 기반 서·논술형 평가 평가지원시스템 솔루션 도입 및 운영 용역", "g2b", True),
])
def test_fit_score(title, source, high):
    """적합도 점수: 높음/낮음 판정."""
    score, reasons = filters.fit_score(n(title, source=source))
    assert (score >= config.FIT_THRESHOLD) == high, (score, reasons)


@pytest.mark.parametrize("text,expected", [
    ("2026/12/15 16:00", (datetime(2026, 12, 15, 16, 0), True)),
    ("2026-12-14", (datetime(2026, 12, 14), False)),
    ("2026.12.10", (datetime(2026, 12, 10), False)),
    ("", (None, False)),
])
def test_parse_posted(text, expected):
    from job_scout.util import parse_posted
    assert parse_posted(text) == expected


def test_watch_list_shows_high_fit_with_reason():
    kept, dropped = filters.select([
        n("[글로컬][AI기본교육] 2026 동계방학 AI 교수학습 설계 집중캠프 운영 업체 선정", source="g2b",
          budget=30_000_000, deadline=datetime(2026, 12, 29, 14), org="건국대학교"),
        n("베트남 현지 AI 교육 운영 용역", source="g2b", budget=200_000_000),  # 해외 수행
        n("[부산] AI 바우처 공급기업 모집"),                                # 지역
        n("2026 사무용품 구매", source="g2b", budget=10_000_000),          # 예산 아니어도 빠질 공고
        n("동네 축제 지원사업 안내", budget=10_000_000),                  # 적합도 낮음
        n("해외 AI 교육 운영 용역", source="g2b", deadline=datetime(2026, 12, 1)),  # 마감
    ], NOW)
    assert kept == []
    watch = filters.watch_list(dropped, NOW)
    reasons = {w.title[:5]: w.extra["watch_reason"] for w in watch}
    assert len(watch) == 3
    assert reasons["[글로컬]"] == "사업비 5천만 원 이하(3,000만원)"
    assert reasons["베트남 현"].startswith("해외 사업 - ") and "'베트남'" in reasons["베트남 현"]
    assert reasons["[부산] "].startswith("수행 불가 지역 - 부산")
    text = report.build(kept, {}, NOW, watch=watch)
    assert "참고: 적합도는 높지만 적합하지 않은 사유가 있는 공고 3건" in text
    assert "  사유: 사업비 5천만 원 이하(3,000만원)" in text
    md = report.build_markdown(kept, {}, NOW, watch=watch)
    assert "**사유: 사업비 5천만 원 이하(3,000만원)**" in md


def test_link_outside_template_and_short_deadline_not_scored():
    a = n("AI 교육 운영 용역", source="g2b", budget=100_000_000, deadline=datetime(2026, 12, 20))
    b = n("AI 교육 운영 용역2", source="g2b", budget=100_000_000, deadline=datetime(2027, 3, 20))
    kept, _ = filters.select([a, b], NOW)
    assert a.fit == b.fit  # 기한 짧음은 점수에 넣지 않음
    text = report.build(kept, {}, NOW)
    block = text[text.index("◎ 나라장터"):text.index("바로가기")]
    assert "링크" not in block and "http" not in block
    assert "※ 기한 짧음 (마감까지 5일)" in block
    assert "적합도" not in block
    assert "- AI 교육 운영 용역: http://x" in text


def test_site_page_built_from_daily_data(tmp_path):
    import json
    from job_scout import site
    kept, dropped = filters.select([
        n("AI 교육 운영 용역", source="g2b", budget=100_000_000, deadline=datetime(2026, 12, 20), org="충북교육청"),
        n("해외 AI 교육 운영 용역", source="g2b", budget=100_000_000),
    ], NOW)
    watch = filters.watch_list(dropped, NOW)
    data = report.to_site_data(kept, {"nipa": "접속 실패"}, NOW, watch=watch)
    g2b = data["groups"][0]
    assert g2b["title"] == "나라장터" and len(g2b["items"]) == 1
    assert g2b["items"][0]["template"].startswith("◎ 나라장터 공고리서치_261215")
    assert "http" not in g2b["items"][0]["template"]  # 링크는 템플릿 밖 버튼으로
    assert data["watch"][0]["watch_reason"].startswith("해외 사업")
    assert "posted_has_time" in g2b["items"][0]
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "2026-12-15.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    html = site.build(tmp_path, tmp_path / "site").read_text(encoding="utf-8")
    assert (tmp_path / "site" / "guide.html").exists() and "guide.html" in html
    assert "/*DATA*/" not in html and "충북교육청" in html and "<\\/" not in html.split("<script id")[0]


@pytest.mark.parametrize("title,included", [
    # 나라장터 용역 판단 골든셋(팀 판단)에서 뽑은 예
    ("AI 스마트 민원 챗봇 구축 용역", True),
    ("온라인 AX 수준진단 솔루션 개발 용역", True),
    ("빅데이터혁신융합대학사업_2026년 동계 AI 해커톤 프로그램 운영 용역", True),
    ("(국고-ANCHOR사업) 2026학년도 DSC 공유대학 ‘AI기반 지역문제 해결 캡스톤 경진대회’프로그램 외", True),
    ("2026년 수원시 중소기업 AX 지원 사업", True),
    ("지능형 AX 고도화 사업 개인정보 영향평가 용역", False),
    ("AI 기반 교통관리시스템 구축 사업관리 용역", False),
    ("[청년] 청년도약 인재양성 부트캠프 제조AI 반도체·모빌리티 중급, 고급 교육 운영 용역 업체 선정", False),
    ("(2단계) AI, 빅데이터 기반 기뢰전작전지원체계 구축사업", False),
    ("AI 교육 플랫폼 보상체계 및 게이미피케이션 기획·디자인", False),
])
def test_g2b_golden_set_examples(title, included):
    x = n(title, source="g2b", budget=100_000_000)
    kept, _ = filters.select([x], NOW)
    assert (bool(kept) and kept[0].fit >= config.FIT_THRESHOLD) == included


def test_g2b_platform_development_bonus():
    x = n("AI 학습 플랫폼 개발 용역", source="g2b")
    filters.select([x], NOW)
    assert "플랫폼 개발(+2)" in x.fit_reasons


def test_g2b_bid_limits_go_to_special_notes():
    detail = {
        "dmItemMap": {
            "rgnLmtYn": "Y", "rgnLmtCn": "[서울특별시]", "lcnsLmtYn": "Y", "prfmncLmtYn": "N",
            "intpLmtCn": "&lt;p&gt;[ &lt;a href=&#x27;http://x&#x27;&gt;정보통신공사업&#40;0036&#41;&lt;/a&gt;과 "
                         "&lt;a href=&#x27;http://y&#x27;&gt;소프트웨어사업자&#40;컴퓨터관련서비스사업&#41;&#40;1468&#41;&lt;/a&gt; ] "
                         "업종을 등록한 업체 &lt;/p&gt;",
        },
        "dmItemLmtList1": [{"bidLmtUntyNm": "서울특별시"}],
    }
    limits = g2b.limits_from_detail(detail)
    assert limits == [
        "투찰제한(지역) : 서울특별시 (본사 소재지 기준)",
        "투찰제한(업종) : [ 정보통신공사업(0036)과 소프트웨어사업자(컴퓨터관련서비스사업)(1468) ] 업종을 등록한 업체",
    ]
    assert g2b.limits_from_detail({"dmItemMap": {"rgnLmtYn": "N", "lcnsLmtYn": "N"}}) == []
    x = n("AI 챗봇 구축 용역", source="g2b", budget=100_000_000, deadline=datetime(2027, 3, 1))
    kept, _ = filters.select([x], NOW)
    x.extra["bid_limits"] = limits
    text = report.build(kept, {}, NOW)
    assert "※ 투찰제한(지역) : 서울특별시 (본사 소재지 기준)" in text
    assert "※ 투찰제한(업종) : [ 정보통신공사업(0036)과" in text


def test_failed_site_keeps_earlier_result_same_day():
    from job_scout.cli import keep_previous
    a = n("AI 교육 운영 용역", source="g2b", budget=100_000_000, deadline=datetime(2027, 1, 20))
    kept, _ = filters.select([a], NOW)
    before = report.to_site_data(kept, {}, NOW)
    before["updated"] = "2026-12-15 14:22"
    after = report.to_site_data([], {"g2b": "timed out"}, NOW)
    merged = keep_previous(after, before, {"g2b"})
    assert [i["title"] for i in merged["groups"][0]["items"]] == ["AI 교육 운영 용역"]
    g2b_count = merged["counts"][0]
    assert g2b_count["count"] == 1 and g2b_count["kept"] and "14:22 수집 결과 표시" in g2b_count["note"]
    assert keep_previous(after, None, {"g2b"})["groups"][0]["items"] == []


@pytest.mark.parametrize("org,expected", [
    ("전북특별자치도교육청", "수행 불가 지역(전북)"),
    ("창원대학교 산학협력단", "수행 불가 지역(경남)"),
    ("서울특별시 영등포구", None),
    ("수원시", None),             # 경기(수도권)
    ("충주시 건국대학교", None),     # 충북
    ("한국정보통신진흥협회", None),   # 위치를 모르면 포함
    ("계약자재부 / 한국남부발전주식회사", None),       # '발전주식회사' 속 '전주' 아님
    ("한국인터넷진흥원 / 조달청 광주지방조달청", None),  # 조달청은 계약만 맡음
    ("순천향대학교 산학협력단", None),                 # '순천' 아님
    ("세종대학교", None),                           # 서울
    ("세종특별자치시교육청 / 조달청", "수행 불가 지역(세종)"),
])
def test_g2b_region_from_org(org, expected):
    assert reason(n("AI 교육 운영 용역", source="g2b", org=org)) == expected


def test_g2b_bid_region_limit_moves_to_watch():
    a = n("AI 교육 운영 용역", source="g2b", budget=100_000_000, org="한국AI협회")
    b = n("AI 챗봇 구축 용역", source="g2b", budget=100_000_000, org="한국AI재단")
    kept, _ = filters.select([a, b], NOW)
    a.extra["bid_regions"] = ["대구광역시"]
    b.extra["bid_regions"] = ["서울특별시", "경기도"]
    kept, watch = filters.apply_bid_regions(kept, [])
    assert [x.title for x in kept] == ["AI 챗봇 구축 용역"]
    assert watch[0].extra["watch_reason"].startswith("투찰 지역제한 - 대구광역시")


@pytest.mark.parametrize("title, source, high", [
    # 팀 피드백: 피지컬AI·항만 같은 현장·장비 분야는 관련성 낮음
    ("2027년 기술확산형 협업지능 피지컬AI 연구개발사업 현장실증 R&D 프로젝트 참여 컨소시엄 모집 공고", "bizinfo", False),
    ("항만 자율하역이송장비 AX 실증사업 선정계획 공고", "bizinfo", False),
    # 지원사업의 교육·컨설팅 분야 공고는 우리가 지원받는 공고라 제외
    ("2027년 AI 컨설팅 지원사업 참여기업 모집", "bizinfo", False),
    ("중소기업 AI 역량강화 교육 지원사업 공고", "kstartup", False),
    # 플랫폼·지식베이스·챗봇은 우리 주력
    ("AI 지식베이스 기반 챗봇 플랫폼 구축 지원사업 공급기업 모집", "bizinfo", True),
    ("생성형 AI 플랫폼 기술개발 R&D 과제 공고", "iris", True),
    # 나라장터 교육·컨설팅 용역은 우리가 수행하는 것이라 그대로
    ("AI 교육 운영 용역", "g2b", True),
])
def test_feedback_fit(title, source, high):
    n = Notice(source=source, title=title, url="u", budget=200_000_000)
    n.field_name = filters.classify(n)
    score, reasons = filters.fit_score(n)
    assert (score >= config.FIT_THRESHOLD) is high, (score, reasons)
