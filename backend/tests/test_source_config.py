from app.source_config import parse_sources_document

FIXTURE = """# 스크래핑 소스 목록

## 국내 뉴스·매거진 **[브리핑]**

| 매체 | 분류 | 검색어 | URL |
|------|------|--------|-----|
| 소믈리에타임즈 | 매거진 | 소믈리에타임즈 | https://www.sommeliertimes.com/ |
| 와인21 | 매거진 | 와인21 | https://www.wine21.com/11_news/news_list.html |
| 한국경제 | 뉴스 | 한국경제 와인 | https://www.hankyung.com/ |

## 뉴스룸 **[브리핑]**

| 매체 | URL | 방식 |
|------|-----|------|
| 나라셀라 칼럼 | https://www.naracellar.com/bbs/board.php?bo_table=column | board |

## 유튜브 **[브리핑]**

| 채널명 | URL | Channel ID |
|--------|-----|-----------|
| 비밀이야 | https://www.youtube.com/@bimirya | UCaKQ7_GT0k8u_sL0nE2tgkA |
| 양갱 | https://www.youtube.com/@yanggangtv | UCohsv4KNeRzmj7E6ipE8COA |
| 신규채널 | https://www.youtube.com/@newchannel |  |

## 커뮤니티

### 와쌉 (네이버 카페) **[브리핑]**

- https://cafe.naver.com/winerack24 (clubid: 10050146)

### 네이버 블로그 **[공통]**

내용

## 해외·통계·이벤트 소스 **[브리핑]**

| 소스 | 상태 | URL | 비고 |
|------|------|-----|------|
| Decanter | ✅ 수집 중 | https://www.decanter.com/wine-news/ | 비고1 |
| Wine Spectator | ✅ 수집 중 | https://www.winespectator.com/ | 비고2 |
| Wine Enthusiast | ❌ 수집 불가 | https://www.wineenthusiast.com/ | 403 |
| Wine Advocate | ❌ 미확인 | https://winejournal.robertparker.com/ | TODO |

| 소스군 | 항목 | 상태 |
|--------|------|------|
| 국내 통계 | 가처분소득 | 미수집 |

```수집쿼리
와쌉_clubid: 10050146
최근_유튜브_일수: 5
```
"""


def test_parses_news_sources_with_domain():
    cfg = parse_sources_document(FIXTURE)
    assert len(cfg.news) == 3
    wine21 = next(s for s in cfg.news if s.name == "와인21")
    assert wine21.domain == "wine21.com"
    assert wine21.query == "와인21"
    assert wine21.id == "wine21.com"


def test_parses_youtube_sources_including_blank_channel_id():
    cfg = parse_sources_document(FIXTURE)
    assert len(cfg.youtube) == 3
    bimirya = next(s for s in cfg.youtube if s.handle == "bimirya")
    assert bimirya.channel_id == "UCaKQ7_GT0k8u_sL0nE2tgkA"
    new_channel = next(s for s in cfg.youtube if s.handle == "newchannel")
    assert new_channel.channel_id == ""


def test_parses_wassap_source_from_bullet():
    cfg = parse_sources_document(FIXTURE)
    assert len(cfg.wassap) == 1
    assert cfg.wassap[0].cafe_id == "winerack24"
    assert cfg.wassap[0].clubid == "10050146"


def test_parses_only_checked_international_sources():
    cfg = parse_sources_document(FIXTURE)
    names = {s.name for s in cfg.international}
    assert names == {"Decanter", "Wine Spectator"}


def test_international_second_summary_table_not_parsed_as_sources():
    cfg = parse_sources_document(FIXTURE)
    assert all(s.name != "국내 통계" for s in cfg.international)


def test_parses_age_youtube_from_query_block():
    cfg = parse_sources_document(FIXTURE)
    assert cfg.age_youtube == 5


def test_age_youtube_defaults_to_seven_when_block_missing():
    minimal = "## 국내 뉴스·매거진\n\n| 매체 | 분류 | 검색어 | URL |\n|--|--|--|--|\n"
    cfg = parse_sources_document(minimal)
    assert cfg.age_youtube == 7


# 회귀 테스트: 실제 scraping-sources.md는 "## 국내 뉴스·매거진" 헤더보다 앞선
# "스크립트 동작" 절에서 백틱 인용구로 헤더 이름을 미리 언급한다
# ("- **국내 뉴스·매거진** — `## 국내 뉴스·매거진` 표의 검색어" 같은 문장). 순수
# text.find()만 쓰면 이 인용구를 진짜 헤더로 오인해 그 뒤의 실제 표를 놓친다
# (2026-07-19 실제 배포 서버에서 GET /sources가 뉴스/유튜브를 0개로 반환해 발견).
FIXTURE_WITH_PREAMBLE = """# 스크래핑 소스 목록

## 스크립트 동작 (scrape.py)

스크립트가 이 문서에서 읽어가는 설정 (파싱 대상):
- **유튜브 채널** — `## 유튜브` 표의 `youtube.com/@핸들` 과 `Channel ID`
- **국내 뉴스·매거진** — `## 국내 뉴스·매거진` 표의 검색어

""" + FIXTURE[FIXTURE.index("## 국내 뉴스·매거진"):]


def test_parses_news_sources_even_when_header_name_quoted_in_earlier_preamble():
    cfg = parse_sources_document(FIXTURE_WITH_PREAMBLE)
    assert len(cfg.news) == 3
    assert {s.name for s in cfg.news} == {"소믈리에타임즈", "와인21", "한국경제"}


def test_parses_youtube_sources_even_when_header_name_quoted_in_earlier_preamble():
    cfg = parse_sources_document(FIXTURE_WITH_PREAMBLE)
    assert len(cfg.youtube) == 3


import base64

from app.source_config import load_sources_document, invalidate_sources_cache


import os

import pytest

from app.source_config import SOURCES_FILE_ENV, SourcesFileNotFoundError, sources_file_path


@pytest.fixture
def sources_file(tmp_path, monkeypatch):
    """소스 설정 파일을 임시 경로에 두고 SOURCES_FILE로 가리킨다 —
    이제 GitHub가 아니라 이 서버의 로컬 파일이 정본이다."""
    path = tmp_path / "scraping-sources.md"
    monkeypatch.setenv(SOURCES_FILE_ENV, str(path))
    invalidate_sources_cache()
    return path


def test_sources_file_path_follows_env(sources_file):
    assert sources_file_path() == sources_file


def test_load_sources_document_reads_local_file(sources_file):
    sources_file.write_text("hello world", encoding="utf-8")
    text, stamp = load_sources_document()
    assert text == "hello world"
    assert stamp  # 지문은 비어있지 않다(mtime:size)


def test_load_sources_document_uses_cache_on_second_call(sources_file):
    sources_file.write_text("v1", encoding="utf-8")
    assert load_sources_document()[0] == "v1"
    sources_file.write_text("v2", encoding="utf-8")
    assert load_sources_document()[0] == "v1"  # TTL 동안 캐시 재사용


def test_load_sources_document_force_refresh_bypasses_cache(sources_file):
    sources_file.write_text("v1", encoding="utf-8")
    load_sources_document()
    sources_file.write_text("v2", encoding="utf-8")
    assert load_sources_document(force_refresh=True)[0] == "v2"


def test_invalidate_sources_cache_forces_reread(sources_file):
    sources_file.write_text("v1", encoding="utf-8")
    load_sources_document()
    sources_file.write_text("v2", encoding="utf-8")
    invalidate_sources_cache()
    assert load_sources_document()[0] == "v2"


def test_missing_sources_file_raises_explaining_error(sources_file):
    # 파일을 만들지 않은 상태 — 경로와 환경변수 이름이 메시지에 있어야 고칠 수 있다.
    with pytest.raises(SourcesFileNotFoundError) as exc:
        load_sources_document()
    assert str(sources_file) in str(exc.value)
    assert SOURCES_FILE_ENV in str(exc.value)


from app.source_config import (
    add_news_source, add_youtube_source, add_wassap_source, add_international_source,
    DuplicateSourceError, SourcesWriteConflictError,
)

WRITE_FIXTURE = """# 스크래핑 소스 목록

## 국내 뉴스·매거진 **[브리핑]**

| 매체 | 분류 | 검색어 | URL |
|------|------|--------|-----|
| 와인21 | 매거진 | 와인21 | https://www.wine21.com/11_news/news_list.html |

## 뉴스룸 **[브리핑]**

| 매체 | URL | 방식 |
|------|-----|------|
| 나라셀라 칼럼 | https://www.naracellar.com/bbs/board.php?bo_table=column | board |

## 유튜브 **[브리핑]**

| 채널명 | URL | Channel ID |
|--------|-----|-----------|
| 비밀이야 | https://www.youtube.com/@bimirya | UCaKQ7_GT0k8u_sL0nE2tgkA |

## 커뮤니티

### 와쌉 (네이버 카페) **[브리핑]**

- https://cafe.naver.com/winerack24 (clubid: 10050146)

## 해외·통계·이벤트 소스 **[브리핑]**

| 소스 | 상태 | URL | 비고 |
|------|------|-----|------|
| Decanter | ✅ 수집 중 | https://www.decanter.com/wine-news/ | 비고1 |
"""


def test_add_news_source_writes_back_to_the_file(sources_file):
    sources_file.write_text(WRITE_FIXTURE, encoding="utf-8")
    add_news_source(press="한국경제", category="뉴스", query="한국경제 와인", url="https://www.hankyung.com/")
    assert "한국경제" in sources_file.read_text(encoding="utf-8")


def test_add_source_leaves_no_temp_file(sources_file):
    sources_file.write_text(WRITE_FIXTURE, encoding="utf-8")
    add_news_source(press="한국경제", category="뉴스", query="한국경제 와인", url="https://www.hankyung.com/")
    assert list(sources_file.parent.iterdir()) == [sources_file]


def test_add_news_source_rejects_duplicate_domain(sources_file):
    sources_file.write_text(WRITE_FIXTURE, encoding="utf-8")
    with pytest.raises(DuplicateSourceError):
        add_news_source(press="와인21 재등록", category="매거진", query="와인21", url="https://www.wine21.com/other")
    assert sources_file.read_text(encoding="utf-8") == WRITE_FIXTURE  # 파일은 그대로


def test_add_youtube_source_inserts_row(sources_file):
    sources_file.write_text(WRITE_FIXTURE, encoding="utf-8")
    add_youtube_source(name="양갱", url="https://www.youtube.com/@yanggangtv", channel_id="UCohsv4KNeRzmj7E6ipE8COA")
    assert "yanggangtv" in sources_file.read_text(encoding="utf-8")


def test_add_wassap_source_inserts_bullet(sources_file):
    sources_file.write_text(WRITE_FIXTURE, encoding="utf-8")
    add_wassap_source(url="https://cafe.naver.com/anothercafe", clubid="99999")
    written = sources_file.read_text(encoding="utf-8")
    assert "anothercafe" in written and "99999" in written


def test_add_wassap_source_rejects_duplicate_url(sources_file):
    sources_file.write_text(WRITE_FIXTURE, encoding="utf-8")
    with pytest.raises(DuplicateSourceError):
        add_wassap_source(url="https://cafe.naver.com/winerack24", clubid="10050146")


def test_add_international_source_inserts_row(sources_file):
    sources_file.write_text(WRITE_FIXTURE, encoding="utf-8")
    add_international_source(name="OIV", url="https://www.oiv.int/news/press", note="비고")
    written = sources_file.read_text(encoding="utf-8")
    assert "OIV" in written and "✅" in written


def test_add_source_raises_conflict_when_file_changed_underneath(sources_file, monkeypatch):
    # 읽은 뒤 다른 프로세스가 파일을 바꾸면 덮어쓰지 않고 충돌로 알린다.
    sources_file.write_text(WRITE_FIXTURE, encoding="utf-8")
    import app.source_config as sc
    real_insert = sc._insert_table_row_after_section

    def insert_then_touch(text, header, row):
        result = real_insert(text, header, row)
        sources_file.write_text(WRITE_FIXTURE + "\n<!-- 다른 프로세스 수정 -->\n", encoding="utf-8")
        return result

    monkeypatch.setattr(sc, "_insert_table_row_after_section", insert_then_touch)
    with pytest.raises(SourcesWriteConflictError):
        add_news_source(press="새매체", category="뉴스", query="새매체 와인", url="https://newmedia.example.com/")


def test_add_source_invalidates_cache_after_write(sources_file):
    sources_file.write_text(WRITE_FIXTURE, encoding="utf-8")
    load_sources_document()
    add_news_source(press="새매체", category="뉴스", query="새매체 와인", url="https://newmedia.example.com/")
    from app.source_config import _cache
    assert _cache["text"] is None
