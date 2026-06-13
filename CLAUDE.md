영어 지문 확보 파이프라인 v2

프로젝트 개요

고등학교 영어 시험 지문(PDF/이미지)을 입력받아
할루시네이션 없이 원문 추출 → 복원 → 파싱 → 검증까지 완료하는 독립 모듈.


운영자: 영어 전문 학원 (더퍼스트)
역할: STEP 1A~4 (텍스트 확보·검증 전 단계)
입력: C:\Users\jinta\OneDrive\바탕 화면\더퍼스트\000. the_first_project_revision\01. passage_extractor\01. 본문\
출력: C:\Users\jinta\OneDrive\바탕 화면\더퍼스트\000. the_first_project_revision\02. 본문_ex\{시험정보}_parsed.txt



역할 분리

담당작업Claude Code (AI)텍스트 추출, 지문 복원, 구조 파싱, AI 심층검증Python 스크립트구조 검증, SHA-256 잠금, difflib 비교, 결과 저장


API 키 불필요. Claude Code가 직접 AI 작업을 수행하고
Python은 검증·해시·저장만 담당한다.




디렉토리 구조

000. the_first_project_revision/
├── 01. passage_extractor/           ← 작업 루트
│   ├── CLAUDE.md                    ← 이 파일
│   ├── passage_extractor_v2.py      ← Python 검증·저장 유틸 (API 키 불필요)
│   ├── skills/
│   │   ├── ocr_extract.md           ← STEP 1A 프롬프트
│   │   ├── restore_passage.md       ← STEP 2A 프롬프트
│   │   ├── verify_restore.md        ← STEP 2B AI 심층검증 프롬프트
│   │   └── parse_structure.md       ← STEP 3 프롬프트
│   ├── tmp/                         ← 중간 결과 임시 저장
│   └── 01. 본문/                    ← 입력 파일 루트 (PDF 및 이미지 폴더)
└── 02. 본문_ex/                     ← 최종 출력


verify_extract.md, verify_parse.md 미사용 (Python으로 대체)




파이프라인 흐름 (절대 순서 변경 금지)

STEP 1A — 원문 추출 (Claude Code AI)


skills/ocr_extract.md Read
입력 파일(PDF/이미지) 읽기
ocr_extract.md 규칙에 따라 텍스트 추출
<extracted_text> 내용을 tmp/extracted.txt 에 저장
<input_type>, <source_question_types>, <unclear_count> 기록


STEP 1B — 추출 검증 (Python)

bashpython passage_extractor_v2.py verify-extract tmp/extracted.txt


PASS → STEP 1B-lock 진행
FAIL → STEP 1A 재실행 (최대 3회, 3회 초과 시 중단)


STEP 1B-lock — raw_text SHA-256 잠금 (Python)

bashpython passage_extractor_v2.py lock-raw tmp/extracted.txt \
  --state tmp/state.json \
  --q-name Q20 \
  --type QUESTION_FORM \
  --source 빈칸추론

STEP 2A — 지문 복원 (Claude Code AI)


skills/restore_passage.md Read
tmp/state.json 에서 raw_text, input_type, source_question_types 읽기
PURE_PASSAGE → raw_text 그대로 tmp/restored.txt 저장
QUESTION_FORM → restore_passage.md 규칙에 따라 문제 풀기
<restored_text> 내용을 tmp/restored.txt 에 저장


STEP 2B — 복원 검증 (Python 선검증 + Claude Code AI 심층검증)

bashpython passage_extractor_v2.py verify-restore tmp/restored.txt --state tmp/state.json


Python FAIL → STEP 2A 재실행 (최대 3회)
Python PASS + PURE_PASSAGE → STEP 2B-lock 바로 진행
Python PASS + QUESTION_FORM → Claude Code가 verify_restore.md로 AI 심층검증

AI FAIL → STEP 2A 재실행
AI PASS → STEP 2B-lock 진행





STEP 2B-lock — restored_text SHA-256 잠금 (Python)

bashpython passage_extractor_v2.py lock-restored tmp/restored.txt --state tmp/state.json

STEP 3 — 구조 파싱 (Claude Code AI)


skills/parse_structure.md Read
tmp/state.json 에서 canonical_text (restored_text 우선, 없으면 raw_text) 읽기
parse_structure.md 규칙에 따라 XML 구조 분리
결과를 tmp/parsed.txt 에 저장


STEP 4 — 파싱 검증 (Python difflib, AI 미사용)

bashpython passage_extractor_v2.py verify-parse tmp/parsed.txt --state tmp/state.json


PASS → 저장 진행
FAIL → STEP 3 재실행 (최대 3회)


최종 저장 (Python)

bashpython passage_extractor_v2.py save --state tmp/state.json

→ 02. 본문_ex/{q_name}_parsed.txt 생성

결과 파일 명명 규칙 (필수)

- 개별 문항 저장 파일: {q_name}_parsed.txt (예: Q20_parsed.txt)
- 회차 통합 파일: {시험명}_parsed.txt (예: 해커스9회_parsed.txt)
- "_parsed" 접미사는 어떤 결과 파일에도 절대 생략하지 않는다


장문독해(Q41_42, Q43_45) 저장 규칙

수능 장문독해는 하나의 지문을 여러 문항이 공유한다.
- Q41_42: 지문 1개 → 2문항 공유
- Q43_45: 지문 1개 → 3문항 공유

작업 중에는 q_name을 Q41_42, Q43_45로 저장해도 된다.
단, 해당 회차 모든 문항 save 완료 후 반드시 메인 파일({시험명}_parsed.txt)에 병합하고
개별 파일(Q41_42_parsed.txt, Q43_45_parsed.txt)은 삭제한다.

병합 순서: 메인 파일의 Q40 항목 뒤에 Q41_42 → Q43_45 순으로 추가.

장문독해 SOURCE 표기 규칙 (단일 SOURCE 금지):
장문독해는 문항마다 유형이 다르므로 SOURCE를 문항별로 각각 표기한다.

올바른 예:
# Q41_SOURCE: 제목
# Q42_SOURCE: 빈칸추론
# Q43_SOURCE: 순서
# Q44_SOURCE: 지칭추론
# Q45_SOURCE: 내용일치

잘못된 예:
# SOURCE: 빈칸추론  ← 장문독해에 단일 SOURCE 사용 금지


회차 작업 완료 후 tmp 폴더 삭제 (필수)

한 회차의 모든 문항(Q20~Q24) save 완료 후 해당 tmp_{회차}/ 폴더를 삭제한다.

powershellRemove-Item -Recurse -Force "tmp_{회차}"

- 02. 본문_ex/ 에 저장이 확인된 후에만 삭제한다.
- 삭제 전 반드시 save PASS 여부를 확인한다.


핵심 설계 원칙 (절대 위반 금지)

원칙 1 — 단계 게이트


각 단계는 Python 검증 PASS 전까지 절대 다음 단계로 진행하지 않는다.
FAIL 시 최대 3회 재시도. 3회 초과 시 전체 중단.



원칙 2 — 해시 잠금


raw_text: STEP 1B-lock에서 SHA-256 잠금
restored_text: STEP 2B-lock에서 SHA-256 잠금
이후 1글자라도 바뀌면 즉시 FAIL.



원칙 3 — 지문 불변


추출·복원된 텍스트는 어떤 이유로도 수정하지 않는다.
요약·변형·보완·재창작 모두 절대 금지.



원칙 4 — 검증은 Python이 담당


STEP 1B, STEP 2B(선검증), STEP 4는 Python이 직접 판정한다.
AI 응답을 검증 근거로 사용하지 않는다.
Python PASS 후에만 AI 보조 사용 (STEP 2B QUESTION_FORM).



원칙 5 — Skill 파일 우선


각 단계 실행 전 반드시 해당 skill.md를 Read한다.
skill.md의 규칙이 일반 지시보다 항상 우선한다.




필수 패키지

bashpip install anthropic


passage_extractor_v2.py 자체는 표준 라이브러리만 사용 (설치 불필요)
Claude Code 실행 환경에 anthropic 패키지만 있으면 됨




작업 시작 전 필수 체크리스트

1. [ ] passage_extractor_v2.py     확인
2. [ ] skills/ocr_extract.md       Read 완료
3. [ ] skills/restore_passage.md   Read 완료
4. [ ] skills/verify_restore.md    Read 완료
5. [ ] skills/parse_structure.md   Read 완료
6. [ ] tmp/ 폴더 생성 확인
7. [ ] 입력 파일 확인 (PDF 또는 캡처 이미지)


출력 형식

EXAM: {q_name}
HASH_RAW: {SHA-256}
HASH_RESTORED: {SHA-256}
TYPE: PURE_PASSAGE 또는 QUESTION_FORM
SOURCE: 빈칸추론,어법 등
---
[복원된 완전한 지문]


Claude 절대 금지 행동

- Python verify PASS 없이 다음 단계로 진행하는 것
- 3회 재시도 실패 시 강제로 PASS 처리하는 것
- <passage> 안의 텍스트를 단 한 글자라도 변경하는 것
- UNCLEAR 부분을 추측으로 채우는 것
- Python 검증 결과를 무시하고 AI 판단으로 PASS 처리하는 것
- lock 전에 다음 단계로 진행하는 것


소스 파일 정보 (사전 확인 불필요 — 바로 사용)

해커스 수능 독해 불변의 패턴 실전편 PDF
- 경로: C:\Users\jinta\OneDrive\바탕 화면\더퍼스트\000. the_first_project_revision\01. passage_extractor\01. 본문\해커스 수능 독해 불변의 패턴 실전편.pdf
- 추출 도구: pdfplumber (python)
- 회차별 페이지 범위 (1-indexed):
  9회:  148~159 (Q18 시작: p148, Q43-45 끝: p159)
  12회: 148~159 (Q18 시작: p148, Q43-45 끝: p159)
  ※ 회차 간격 약 12~13페이지. 신규 회차는 python으로 "N회" 텍스트 검색 후 확인.
- PowerShell 경로 확인 없이 위 경로를 그대로 사용한다.

절대유형_2024 PNG
- 경로: C:\Users\jinta\OneDrive\바탕 화면\더퍼스트\000. the_first_project_revision\01. passage_extractor\01. 본문\절대유형_2024\{N회}\{문항번호}.png
- 파일명: 20.png ~ 24.png (Q20~Q24 각 1장)


오류 발생 시

1. STEP 1B FAIL → tmp/extracted.txt 내용 확인, 입력 파일 품질 확인
2. STEP 2B FAIL → Python: 잔재 종류 확인 / AI: 복원 로직 재검토
3. STEP 4 FAIL  → tmp/parsed.txt의 <passage> vs state.json 비교
4. 3회 모두 FAIL → 수동 검토