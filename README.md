# STV Magazine

삼성 공급망(SCM) 업체와 베트남 경쟁사의 뉴스·공시·증권가 소식을 매일 아침 한 화면에 모아 보는 사이트입니다.

- 매일 **06:30 KST** 자동 수집 → **08:00 전** 사이트 갱신 + 텔레그램 아침 브리핑
- 출처: Google 뉴스 RSS(한국어·베트남어·중국어 등), DART(공시·재무)
- 저장 원칙: 기사 **제목·매체·날짜·링크만** 저장 (본문 복제 없음)
- 특허(KIPRIS): 인증 완료 후 연결 예정 (화면에는 "준비 중" 표시)

## 폴더 구성

| 폴더 | 내용 |
|---|---|
| `config/companies.json` | 대상 업체 49개 (SCM 39, 경쟁사 10) + 검색어 |
| `config/tree.json` | 왼쪽 업체 목록의 묶음 구조 |
| `config/settings.json` | 유형 분류 단어, 조회 기간 등 |
| `collector/` | 수집 프로그램 (Python) |
| `site/` | 웹 화면 |
| `data/` | 수집 결과 (자동 생성, 월별 파일) |
| `.github/workflows/daily.yml` | 매일 자동 실행 설정 |

## 처음 설정 (한 번만)

1. **저장소 만들기**: GitHub에서 `New repository` → 이름 `stv-magazine` → **Public** → Create.
   (무료 계정에서 Pages를 쓰려면 Public이어야 합니다. 업체 목록과 검색어가 공개되며, 내부 정보는 들어 있지 않습니다.)
2. **파일 올리기**: 저장소 화면의 `uploading an existing file` → 이 폴더 안의 내용 전체를 끌어다 놓기 → Commit.
   `.github` 폴더가 함께 올라갔는지 확인하세요 (숨김 폴더라 빠지기 쉽습니다).
3. **비밀 키 등록**: `Settings → Secrets and variables → Actions → New repository secret`
   | 이름 | 값 |
   |---|---|
   | `DART_API_KEY` | DART 오픈API 인증키 |
   | `GEMINI_API_KEY` | Google AI Studio API 키 |
   | `TELEGRAM_BOT_TOKEN` | 텔레그램 봇 토큰 (BotFather) |
   | `TELEGRAM_CHAT_ID` | 브리핑 받을 채팅방 ID |
   | `KIPRIS_API_KEY` | (나중에) KIPRIS 승인 후 |
4. **Pages 켜기**: `Settings → Pages → Build and deployment → Source: GitHub Actions`.
5. **첫 실행**: `Actions → STV Magazine 일일 업데이트 → Run workflow`.
   첫 실행은 최근 30일치를 모아서 10~20분 걸립니다. 끝나면 `https://<아이디>.github.io/stv-magazine/` 에서 확인.

## 운영

- **수동 재실행**(실패 복구용): Actions 화면의 `Run workflow` 버튼. 저장소 관리자에게만 보입니다.
- **실패 알림**: 수집이 실패하면 텔레그램으로 알림이 갑니다.
- **업체 추가·삭제**: `config/companies.json`에서 항목을 추가/삭제하고 `config/tree.json`의 목록에 id를 넣거나 빼면 됩니다.
- **검색어 조정**: 업체의 `keywords`
  - `queries`: 검색할 이름들
  - `require`: 이름이 흔한 업체용 동반어. 제목에 동반어(또는 주가·실적 같은 시황 용어)가 함께 있어야 수집
  - `exclude`: 제목에 있으면 제외할 단어
- **GEMINI 모델 변경**: 저장소 `Settings → Secrets and variables → Actions → Variables`가 아니라, 필요하면 워크플로 env에 `GEMINI_MODEL`을 추가 (기본: `gemini-flash-latest`).

## 참고

- GitHub 예약 실행은 서버 사정으로 수~수십 분 늦게 시작될 수 있습니다. 06:30 시작이면 보통 07시 전후 갱신됩니다.
- AI(Gemini) 호출이 실패하면 브리핑은 규칙 기반 요약(건수·유형)으로 대체됩니다.
- `data/dart_map.json`에서 업체별 DART 매칭 결과를 확인할 수 있습니다. 잘못 매칭되면 `companies.json`의 `dart_corp_code`에 고유번호를 직접 넣으세요.
