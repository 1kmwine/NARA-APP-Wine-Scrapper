from __future__ import annotations
import os
import re
import time
from pathlib import Path
from urllib.parse import urlparse

from .sources import NewsSource, YoutubeSource, WassapSource, InternationalSource, SourcesConfig

_NEWS_ROW_RE = re.compile(
    r'\|\s*([^|]+?)\s*\|\s*(매거진|뉴스)\s*\|\s*([^|]+?)\s*\|\s*(https?://[^\s|]+)\s*\|'
)
_YOUTUBE_ROW_RE = re.compile(
    r'\|\s*([^|]+?)\s*\|\s*https?://www\.youtube\.com/@([\w.-]+)\s*\|\s*(UC[\w-]{22}|[^|]*?)\s*\|'
)
_WASSAP_BULLET_RE = re.compile(r'-\s*(https?://\S+?)\s*\(clubid:\s*(\d+)(?:,\s*cafeId:\s*(\d+))?\)')
_INTERNATIONAL_ROW_RE = re.compile(
    r'\|\s*([^|]+?)\s*\|\s*(✅[^|]*|❌[^|]*)\s*\|\s*(https?://[^\s|]+)\s*\|'
)
_QUERY_BLOCK_RE = re.compile(r'```수집쿼리\s*(.*?)```', re.DOTALL)


def _find_section_start(text: str, header_prefix: str) -> int:
    """header_prefix로 시작하는 실제 마크다운 헤더의 시작 위치를 찾는다(줄 맨 앞에
    있는 경우만 인정, 못 찾으면 -1). 순수 텍스트 검색(text.find)만으로는 문서 앞부분
    설명("## 국내 뉴스·매거진` 표의 검색어" 같은 백틱 인용구)이 실제 헤더보다 먼저
    매치돼 버려서, 그 뒤에 오는 진짜 헤더/표를 놓치는 문제가 있었다(2026-07-19 실제
    배포 서버에서 GET /sources가 뉴스/유튜브를 0개로 반환해 발견)."""
    marker = "\n" + header_prefix
    idx = text.find(marker)
    if idx != -1:
        return idx + 1
    if text.startswith(header_prefix):
        return 0
    return -1


def _extract_section(text: str, header_prefix: str) -> str:
    """header_prefix로 시작하는 절을 다음 '\\n## ' 헤더 전까지 잘라 반환. 없으면 빈 문자열."""
    start = _find_section_start(text, header_prefix)
    if start == -1:
        return ""
    end = text.find("\n## ", start + len(header_prefix))
    return text[start:end] if end != -1 else text[start:]


def _domain_from_url(url: str) -> str:
    host = urlparse(url).netloc.lower()
    return host[4:] if host.startswith("www.") else host


def _slugify(name: str) -> str:
    slug = re.sub(r'[^a-z0-9]+', '-', name.strip().lower()).strip('-')
    return slug or name


def _parse_news(text: str) -> list[NewsSource]:
    section = _extract_section(text, "## 국내 뉴스·매거진")
    sources = []
    for press, _category, query, url in _NEWS_ROW_RE.findall(section):
        domain = _domain_from_url(url)
        if not domain:
            continue
        sources.append(NewsSource(id=domain, name=press.strip(), domain=domain, query=query.strip()))
    return sources


def _parse_youtube(text: str) -> list[YoutubeSource]:
    section = _extract_section(text, "## 유튜브")
    sources = []
    for name, handle, channel_id in _YOUTUBE_ROW_RE.findall(section):
        handle = handle.strip()
        channel_id = channel_id.strip()
        sources.append(YoutubeSource(
            id=handle, name=name.strip(), handle=handle,
            channel_id=channel_id if channel_id.startswith("UC") else "",
        ))
    return sources


def _parse_wassap(text: str) -> list[WassapSource]:
    section = _extract_section(text, "### 와쌉")
    sources = []
    for url, clubid, cafe_numeric_id in _WASSAP_BULLET_RE.findall(section):
        path = urlparse(url).path.strip("/")
        cafe_id = path.split("/")[0] if path else ""
        if not cafe_id:
            continue
        sources.append(WassapSource(
            id=f"{cafe_id}-{clubid}", name="와쌉", cafe_id=cafe_id, clubid=clubid,
            cafe_numeric_id=cafe_numeric_id,
        ))
    return sources


def _parse_international(text: str) -> list[InternationalSource]:
    section = _extract_section(text, "## 해외·통계·이벤트")
    sources = []
    for name, status, url in _INTERNATIONAL_ROW_RE.findall(section):
        if "✅" not in status:
            continue
        name = name.strip()
        sources.append(InternationalSource(id=_slugify(name), name=name, url=url.strip()))
    return sources


def _parse_age_youtube(text: str) -> int:
    block = _QUERY_BLOCK_RE.search(text)
    if not block:
        return 7
    for line in block.group(1).strip().splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            if key.strip() == "최근_유튜브_일수":
                try:
                    return int(value.strip())
                except ValueError:
                    return 7
    return 7


def parse_sources_document(text: str) -> SourcesConfig:
    """scraping-sources.md 원문을 파싱한다 (네트워크 호출 없음, 순수 함수)."""
    return SourcesConfig(
        news=_parse_news(text),
        youtube=_parse_youtube(text),
        wassap=_parse_wassap(text),
        international=_parse_international(text),
        age_youtube=_parse_age_youtube(text),
    )


# 소스 설정 문서는 이 서버의 로컬 파일에서 읽는다. 예전엔 GitHub Contents API로
# 가져왔는데, 저장소가 공개라 읽기에 토큰이 필요 없는데도 Authorization 헤더를 항상
# 붙여서 **토큰이 만료되면 읽기까지 401로 깨졌다**(실측 2026-09-02, 2026-12-22 —
# "소스 설정을 불러오지 못했습니다: 401 Unauthorized"). 로컬 파일이면 토큰·네트워크
# 의존이 아예 없고, 소스 추가도 같은 파일에 바로 쓴다.
#
# 경로는 SOURCES_FILE 환경변수로 지정한다(개발서버 예:
# /var/www/NID/wine-scraper-api/scraping-sources.md). 없으면 저장소 체크아웃의
# docs/scraping-sources.md를 쓴다 — 로컬 개발에선 설정 없이 그대로 동작한다.
SOURCES_FILE_ENV = "SOURCES_FILE"
_DEFAULT_SOURCES_FILE = Path(__file__).resolve().parents[2] / "docs" / "scraping-sources.md"
_CACHE_TTL_SECONDS = 30.0

_cache: dict = {"text": None, "stamp": None, "fetched_at": 0.0}


class SourcesFileNotFoundError(Exception):
    pass


def sources_file_path() -> Path:
    configured = os.environ.get(SOURCES_FILE_ENV)
    return Path(configured) if configured else _DEFAULT_SOURCES_FILE


def _file_stamp(path: Path) -> str:
    """내용이 바뀌었는지 판단할 지문 — GitHub 시절의 blob SHA를 대신한다."""
    stat = path.stat()
    return f"{stat.st_mtime_ns}:{stat.st_size}"


def _read_sources_document() -> tuple[str, str]:
    path = sources_file_path()
    try:
        return path.read_text(encoding="utf-8"), _file_stamp(path)
    except FileNotFoundError as exc:
        raise SourcesFileNotFoundError(
            f"소스 설정 파일이 없습니다: {path} ({SOURCES_FILE_ENV} 환경변수로 경로를 지정하세요)"
        ) from exc


def load_sources_document(*, force_refresh: bool = False) -> tuple[str, str]:
    """로컬 파일에서 scraping-sources.md 원문과 지문을 읽는다.

    _CACHE_TTL_SECONDS 동안은 재사용해 job마다 반복해서 읽지 않는다. 소스 추가
    직후에는 force_refresh=True로 무효화한다.
    """
    now = time.monotonic()
    if not force_refresh and _cache["text"] is not None and now - _cache["fetched_at"] < _CACHE_TTL_SECONDS:
        return _cache["text"], _cache["stamp"]
    text, stamp = _read_sources_document()
    _cache.update(text=text, stamp=stamp, fetched_at=now)
    return text, stamp


def invalidate_sources_cache() -> None:
    _cache.update(text=None, stamp=None, fetched_at=0.0)


def load_sources(*, force_refresh: bool = False) -> SourcesConfig:
    """로드+파싱까지 한 번에 수행하는 편의 함수."""
    text, _stamp = load_sources_document(force_refresh=force_refresh)
    return parse_sources_document(text)


class DuplicateSourceError(Exception):
    pass


class SourcesWriteConflictError(Exception):
    pass


def _insert_table_row_after_section(text: str, section_header_prefix: str, new_row: str) -> str:
    start = _find_section_start(text, section_header_prefix)
    if start == -1:
        raise ValueError(f"{section_header_prefix} 섹션을 찾을 수 없습니다")
    end = text.find("\n## ", start + len(section_header_prefix))
    section_end = end if end != -1 else len(text)
    section = text[start:section_end]
    lines = section.splitlines(keepends=True)
    last_row_idx = None
    for i, line in enumerate(lines):
        if line.strip().startswith("|"):
            last_row_idx = i
    if last_row_idx is None:
        raise ValueError(f"{section_header_prefix} 섹션에서 표를 찾을 수 없습니다")
    lines.insert(last_row_idx + 1, new_row if new_row.endswith("\n") else new_row + "\n")
    return text[:start] + "".join(lines) + text[section_end:]


def _insert_bullet_after_section(text: str, section_header_prefix: str, new_bullet: str) -> str:
    start = _find_section_start(text, section_header_prefix)
    if start == -1:
        raise ValueError(f"{section_header_prefix} 섹션을 찾을 수 없습니다")
    end = text.find("\n### ", start + len(section_header_prefix))
    end2 = text.find("\n## ", start + len(section_header_prefix))
    candidates = [e for e in (end, end2) if e != -1]
    section_end = min(candidates) if candidates else len(text)
    section = text[start:section_end]
    lines = section.splitlines(keepends=True)
    last_bullet_idx = None
    for i, line in enumerate(lines):
        if line.strip().startswith("-"):
            last_bullet_idx = i
    if last_bullet_idx is None:
        raise ValueError(f"{section_header_prefix} 섹션에서 항목 목록을 찾을 수 없습니다")
    lines.insert(last_bullet_idx + 1, new_bullet if new_bullet.endswith("\n") else new_bullet + "\n")
    return text[:start] + "".join(lines) + text[section_end:]


def _commit(new_text: str, stamp: str) -> None:
    """읽은 뒤 파일이 바뀌지 않았을 때만 저장한다(읽기-수정-쓰기 경합 방지).

    같은 디렉터리에 임시 파일로 쓰고 os.replace로 바꾼다 — 쓰는 도중 다른
    요청이 반쯤 쓰인 파일을 읽는 일이 없게 하기 위함."""
    path = sources_file_path()
    if _file_stamp(path) != stamp:
        raise SourcesWriteConflictError("다른 프로세스가 먼저 문서를 수정했습니다. 다시 시도해주세요.")
    tmp_path = path.with_name(f"{path.name}.tmp")
    tmp_path.write_text(new_text, encoding="utf-8")
    os.replace(tmp_path, path)
    invalidate_sources_cache()


def add_news_source(*, press: str, category: str, query: str, url: str) -> None:
    text, stamp = load_sources_document(force_refresh=True)
    domain = _domain_from_url(url)
    existing = parse_sources_document(text)
    if any(s.domain == domain for s in existing.news):
        raise DuplicateSourceError(f"이미 등록된 URL입니다: {url}")
    new_row = f"| {press} | {category} | {query} | {url} |"
    new_text = _insert_table_row_after_section(text, "## 국내 뉴스·매거진", new_row)
    _commit(new_text, stamp)


def add_youtube_source(*, name: str, url: str, channel_id: str = "") -> None:
    text, stamp = load_sources_document(force_refresh=True)
    existing = parse_sources_document(text)
    handle_match = re.search(r'youtube\.com/@([\w.-]+)', url)
    handle = handle_match.group(1) if handle_match else ""
    if any(s.handle == handle for s in existing.youtube):
        raise DuplicateSourceError(f"이미 등록된 채널입니다: {url}")
    new_row = f"| {name} | {url} | {channel_id} |"
    new_text = _insert_table_row_after_section(text, "## 유튜브", new_row)
    _commit(new_text, stamp)


def add_wassap_source(*, url: str, clubid: str) -> None:
    text, stamp = load_sources_document(force_refresh=True)
    existing = parse_sources_document(text)
    if any(s.clubid == clubid for s in existing.wassap):
        raise DuplicateSourceError(f"이미 등록된 카페입니다: {url}")
    new_bullet = f"- {url} (clubid: {clubid})"
    new_text = _insert_bullet_after_section(text, "### 와쌉", new_bullet)
    _commit(new_text, stamp)


def add_international_source(*, name: str, url: str, note: str = "") -> None:
    """해외소스는 사이트마다 전용 파서가 collectors.py에 있어야 실제로 수집된다
    (collect_international 참고, 범용 파서 없음). 예전엔 여기서 무조건 "✅ 수집
    중"으로 기록해서, 파서 없는 사이트를 추가하면 검색할 때마다 100% 실패했다
    (실측 2026-07-31 — 블룸버그/Investopedia/Financial Times 전부 이 경로로
    추가돼서 매번 "지원되지 않는 해외소스" 실패). 파서가 있는 이름일 때만
    ✅로 기록하고, 없으면 ❌로 기록해 애초에 sources.international에 안
    들어가게 한다(_parse_international이 ❌는 걸러냄)."""
    from .collectors import _INTERNATIONAL_PARSERS

    text, stamp = load_sources_document(force_refresh=True)
    existing = parse_sources_document(text)
    if any(s.name == name for s in existing.international):
        raise DuplicateSourceError(f"이미 등록된 소스입니다: {name}")
    if name in _INTERNATIONAL_PARSERS:
        status = "✅ 수집 중"
    else:
        status = "❌ 수집 불가"
        note = (note + " — " if note else "") + "전용 파서 미구현(사이트마다 직접 구현 필요, 개발자 문의)"
    new_row = f"| {name} | {status} | {url} | {note} |"
    new_text = _insert_table_row_after_section(text, "## 해외·통계·이벤트", new_row)
    _commit(new_text, stamp)
