# NARA-APP-Wine-Scrapper
와인에 대한 정보를 웹에서 모으는 도구

## 로컬 실행

**프런트엔드**(정적 파일):
```bash
python3 -m http.server 8935
```

**백엔드**(FastAPI):
```bash
cd backend
python3.11 -m venv .venv && source .venv/bin/activate
# 주의: 그냥 python3는 이 개발 환경에서 3.14로 해석되어, 이 프로젝트가 고정한
# 의존성 일부의 프리빌트 wheel이 없다(설치 실패 또는 소스 빌드 필요). 반드시
# python3.11(또는 3.11.x)로 venv를 만들 것.
pip install -r requirements-dev.txt
cp .env.example .env  # DB_PASSWORD/NAVER_CLIENT_ID/NAVER_CLIENT_SECRET/NAVER_COOKIE 채우기
uvicorn app.main:app --reload --port 8001
```

**테스트**:
```bash
cd backend && source .venv/bin/activate && pytest -v
```

## 소스 설정 (scraping-sources.md)

스크래퍼가 검색할 소스 목록은 하드코딩돼 있지 않고, 매 `POST /jobs` 호출마다
`scraping-sources.md`(서버 로컬 파일, 30초 캐싱)를 읽어 결정된다. 경로는
`SOURCES_FILE` 환경변수로 지정하고(개발서버:
`/var/www/NID/wine-scraper-api/scraping-sources.md`), 지정하지 않으면 저장소의
`docs/scraping-sources.md`를 쓴다. `POST /sources`로 새 소스를 추가하면 그 파일에
바로 기록된다(읽은 뒤 파일이 바뀌었으면 409). `GET /sources`는 현재
등록된 소스 카운트/이름을 조회 전용으로 반환한다(프런트의 검색 화면 문구와
"소스 데이터 추가" 패널의 "등록된 소스" 목록이 이 엔드포인트를 쓴다). 상세
포맷은 `docs/scraping-sources.md` 자체의 안내를 참고.

예전엔 이 파일을 GitHub Contents API로 읽었는데, 공개 저장소라 읽기에 토큰이
필요 없는데도 Authorization 헤더를 항상 붙여서 **토큰이 만료되면 소스 로드 자체가
401로 깨졌다**(2026-09-02, 2026-12-22). 로컬 파일로 옮겨 그 의존을 없앴고,
`GITHUB_TOKEN`은 더 이상 쓰지 않는다. 개발서버 쪽 파일은 저장소의
`docs/scraping-sources.md`와 자동 동기화되지 않으니, 수동 추가분을 저장소에도
남기려면 따로 복사해야 한다.

주의: `NAVER_COOKIE`(와쌉 수집용)는 만료/회전될 수 있다 — 갱신 절차는
`docs/scraping-sources.md`의 "쿠키 갱신 가이드" 참고.
