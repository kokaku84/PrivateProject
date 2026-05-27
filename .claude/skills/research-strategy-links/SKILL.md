---
name: research-strategy-links
description: |
  Codex CLI 다중패스 오케스트레이션으로 특정 트레이딩 전략 카테고리의
  웹 리소스(논문, 블로그, GitHub, Reddit, TradingView 등)를 대량 수집한다.
  단일 패스로는 ~130개에 캡되는 Codex 응답 한계를 우회하기 위해
  3-4회 연속 호출하면서 매 패스마다 기존 URL을 자동 배제한다.
  Triggers: "스윙 전략 조사", "헌터 전략 자료 수집", "감성 전략 리서치",
  "통계 전략 링크 모아줘", "research strategy links".
metadata:
  short-description: Codex 다중패스로 전략별 웹 리소스 500+ 수집
---

# Research Strategy Links — Multi-pass Codex Crawler

특정 트레이딩 전략 카테고리에 대한 웹 리소스를 Codex CLI로 대량 수집하는 스킬.

## 언제 사용하나

- 사용자가 "X 전략 조사해줘" / "X AI 리소스 모아줘" 라고 요청할 때
- 새로운 전략 연구 시작 전 광범위 자료 수집이 필요할 때
- 검증된 5종 카테고리 사용 가능: `swing`, `hunter`, `emotional`, `statistical`, 또는 사용자가 직접 정의한 토픽

## 동작 원리

```
.claude/skills/research-strategy-links/
├── SKILL.md                    ← 이 파일
├── orchestrator.py             ← 다중패스 Python 러너
└── topics/
    ├── swing.md                ← 스윙 전략 토픽 컨텍스트
    ├── hunter.md               ← 헌터(거래량 돌파) 토픽 컨텍스트
    ├── emotional.md            ← 감성/심리 토픽 컨텍스트
    └── statistical.md          ← 통계/팩터 토픽 컨텍스트
```

**핵심**:
- Codex CLI 단일 호출은 130개 정도에서 자체 종료
- 다중패스로 우회: 매 패스마다 이전 URL 자동 추출 → 차단 리스트 주입
- 4회 패스 ≈ 20분 ≈ 450-550 URL 누적 (검증된 결과)

## 실행 방법

### 단일 토픽 (가장 일반적)

```bash
py -X utf8 .claude/skills/research-strategy-links/orchestrator.py <topic>
```

`<topic>` ∈ `{swing, hunter, emotional, statistical}` 또는 새 토픽명.

새 토픽일 경우 `topics/<topic>.md` 가 없으면 생성 안내가 나옴.

### 모든 4 AI 일괄

```bash
for topic in swing hunter emotional statistical; do
  py -X utf8 .claude/skills/research-strategy-links/orchestrator.py "$topic"
done
```

각 토픽당 ~20분 → 전체 ~80분.

### 패스 수 조정

```bash
py -X utf8 .claude/skills/research-strategy-links/orchestrator.py <topic> --passes 6
```

기본 4. 늘리면 더 많은 URL 수집 가능 (수확체감 있음).

## 출력 위치

```
.claude/docs/research/<topic>_strategy_links.md
```

형식:
```markdown
# <Topic> Trading Resources — Multi-pass Codex Crawl
Generated: YYYY-MM-DD HH:MM
Tool: codex exec --model gpt-5.4-mini

## Pass 1 (N URLs)
TITLE | URL | SOURCE_TYPE | STRATEGY_CATEGORY | SUMMARY
...
```

각 라인은 파이프 구분: `TITLE | URL | SOURCE_TYPE | STRATEGY_CATEGORY | SUMMARY`

CSV 변환 필요 시:
```bash
py -X utf8 -c "
import csv
lines = open('.claude/docs/research/<topic>_strategy_links.md').read().split('\n')
rows = [l.split(' | ') for l in lines if l.count(' | ') == 4]
csv.writer(open('out.csv','w',newline='')).writerows(rows)
"
```

## 신규 토픽 추가

`topics/<new_topic>.md` 파일 작성. 형식:

```markdown
# <new_topic> Strategy Research Context

## Strategy areas (rotate)
- ...
- ...

## Source types (rotate)
- ...
- ...

## Special considerations
- ...
```

이 파일이 Codex 프롬프트에 자동 주입된다.

## 검증된 결과 (Swing 토픽, 2026-05-14)

- 4 패스 / 16분 소요
- 219 → 633 unique URLs (+414 신규)
- Pass별: 136 / 96 / 91 / ~91

## 트러블슈팅

| 증상 | 원인 | 해결 |
|---|---|---|
| `FileNotFoundError: codex` | Windows에서 PATH 미해결 | `shell=True` (orchestrator에 이미 적용) |
| `--search` flag error | Codex 0.125.0 미지원 | 해당 옵션 사용 금지 |
| `model not supported` | ChatGPT 계정 인증 | `gpt-5.4-mini`/`gpt-5.5` 사용 |
| 패스 출력이 빈 파일 | Codex가 task를 거부 | stderr 확인 — 프롬프트 형식 문제 |

## 제약사항

- 30분 강제 지속 불가능 (Codex 시간 추적 미작동, 자체 판단으로 종료)
- 패스당 평균 ~100-130 URL, 수확체감으로 6패스 이상은 비효율
- workspace-write 샌드박스 명시해도 Codex가 read-only 모드로 인식하는 경우 있음
  → stdout 캡처 방식으로 우회 (이미 적용됨)
