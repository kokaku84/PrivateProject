# 개발 환경 및 워크플로우 지침

## 워크플로우 (Workflow)
`/startproject <기능명>` 입력 시 다음 순서로 진행:
1. **Gemini:** 리포지토리 전체 분석 (서브 에이전트)
2. **Claude:** 요구사항 정리 및 개발 계획 수립
3. **Codex:** 설계 리뷰 및 리스크 검토 (서브 에이전트)
4. **Claude:** 실행 가능한 태스크 리스트 생성
5. (구현 완료 후 별도 세션에서 코드 리뷰 권장)

## 기술 스택 (Tech Stack)
- **Python:** 패키지 관리는 `uv` 사용 (`pip` 직접 사용 금지. 속도와 재현성 우선)
- **Code Quality:** `ruff` (lint/format 통합), `ty` (type check)
- **Testing:** `pytest` (테스트 표준)
- **공통 명령어:** `poe lint`, `poe test`, `poe all`

## 문서 구조 기준
- `.claude/rules/`: 코딩, 보안, 언어 등 프로젝트 규칙
- `.claude/docs/DESIGN.md`: 주요 설계 결정 기록
- `.claude/docs/research/`: Gemini 등을 이용한 조사 결과물 보관
- `.claude/logs/cli-tools.jsonl`: 서브 에이전트(Codex, Gemini) 입출력 로그

## ⚠️ 파일 인코딩 처리 규칙 (CRITICAL)

### 🔒 대전제 (Prime Directive)
**어떠한 경우에도 기존 파일의 인코딩 타입을 변경하지 않는다.**

- 동료가 EUC-KR로 작업 중인 소스를 내가 UTF-8로 커밋하면, 동료의 IDE(VSCode 등)가 인코딩 충돌(EUC-KR → UTF-8 업데이트 시도)을 일으켜 한글이 깨진다 — 실제 발생한 사고 사례.
- 따라서 수정 전 반드시 `file` 명령어로 원본 인코딩(+ 줄바꿈)을 확인하고, 저장 시 동일하게 보존해야 한다.
- 새로운 코드만 추가하더라도, 원본 파일이 EUC-KR이면 결과물도 EUC-KR이어야 한다 (UTF-8 BOM/plain 모두 금지).

### 파일 유형별 규칙

- **C++ 소스 파일 (`.cpp`, `.h`):** 대부분 **EUC-KR** (한국어 주석 포함).
    - 확인: `file <filepath>` 결과가 `ISO-8859 ... CRLF`이면 EUC-KR이다.
    - **수정 원칙:** 한국어 주석이 있는 파일에 새 코드를 추가할 때는 ASCII(영어 주석+영어 코드)만 사용하여 인코딩 충돌을 방지한다. 새 한국어 주석을 추가할 때도 반드시 EUC-KR 바이트로 저장한다.
    - **AI Edit/Write 도구 사용 금지:** 이 도구들은 파일을 UTF-8로 덮어써 한글을 깨뜨리므로 **EUC-KR 파일에는 절대 사용 금지**한다. ASCII-only 파일에는 사용 가능하나, 그 결과로 한국어가 추가되면 즉시 EUC-KR로 변환 저장해야 한다.
    - **EUC-KR 수정 절차 (Python 필수):**
      ```bash
      python.exe - << 'PYEOF'
      # 1. 바이트로 읽고 EUC-KR 디코드
      with open(filepath, 'rb') as f:
          text = f.read().decode('euc-kr')
      # 2. 텍스트 수정 (CRLF 보존 위해 \r\n 명시적 사용 또는 LF 작업 후 일괄 변환)
      # 3. EUC-KR 인코드 후 바이트로 쓰기
      with open(filepath, 'wb') as f:
          f.write(text.encode('euc-kr'))
      PYEOF
      ```
- **UTF-8 BOM 파일 (일부 `.cpp`, `.vcxproj`, `.filters`):** BOM(`\xef\xbb\xbf`) 보존 필수.
    - 확인: `file` 결과가 `UTF-8 (with BOM)`이면 BOM 파일이다.
    - 처리: 바이트 모드 읽기 → BOM 분리 → UTF-8 디코드 → 수정 → UTF-8 인코드 → BOM 재부착 → 바이트 모드 쓰기.
- **문서 파일 (`.md`, `.json`):** UTF-8 plain 사용. AI Edit/Write 도구 사용 가능.

### 수정 전 체크리스트
1. `file <filepath>` 로 인코딩 + 줄바꿈 확인.
2. EUC-KR 또는 UTF-8 BOM이면 → Python 스크립트 경유 필수.
3. ASCII 또는 UTF-8 plain이면 → AI 도구 사용 가능 (단, 한국어 입력 시 인코딩 변경 위험 인지).
4. 수정 후 `file` 명령으로 원본과 동일한 인코딩이 유지되었는지 재확인.