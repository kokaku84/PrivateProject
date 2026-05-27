# AI Trading Simulation System

생산 환경 수준의 구조를 갖춘 AI 트레이딩 시뮬레이션 시스템입니다. 

## 프로젝트 구조 (Project Structure)

```text
py_trading_system/
├── src/
│   ├── config/
│   │   └── settings.py       # 전역 설정 (로그 레벨, 세션 등)
│   ├── core/
│   │   ├── base_strategy.py  # 전략 추상 클래스 및 신호 구조
│   │   ├── portfolio.py      # 포트폴리오 집계 및 계산
│   │   └── scheduler.py      # 세션 및 전략 실행 관리
│   ├── strategies/
│   │   ├── emotional.py      # EmotionalAI 구현
│   │   ├── statistical.py    # StatisticalAI 구현
│   │   └── swing.py          # SwingAI 구현
│   ├── data/
│   │   ├── db.py             # SQLite 연동 및 저장
│   │   └── data_loader.py    # 데이터 로딩 (가상 데이터 생성)
│   ├── utils/
│   │   └── logger.py         # 중앙 집중식 로깅 (회전 파일 핸들러)
│   └── main.py               # 시뮬레이션 진입점 및 테스트 러너
├── logs/                     # 로그 파일 저장소
├── tests/                    # 유닛 테스트 (추가 예정)
├── requirements.txt          # 프로젝트 의존성
└── README.md                 # 프로젝트 설명서
```

## 주요 기능 (Key Features)

1. **세 가지 독립 전략 에이전트**: Emotional, Statistical, Swing AI 전략이 각기 다른 로직으로 종목을 선정합니다.
2. **세션 기반 실행**: 오전/오후 두 세션으로 나누어 시뮬레이션이 진행됩니다.
3. **포트폴리오 집계**: 중복 틱커를 허용하며, 단순 금액 합산 방식을 사용합니다.
4. **상세 로깅 및 디버깅**: `DEBUG_MODE` 활성 시 점수 계산의 상세 근거(Breakdown)를 로그로 기록합니다.
5. **데이터 영속성**: 모든 트레이딩 신호는 SQLite 데이터베이스에 기록됩니다.

## 실행 방법 (How to Run)

```bash
# 의존성 설치
pip install -r requirements.txt

# 시뮬레이션 실행
python -m src.main
```
