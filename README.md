# DB AI — Database Performance Monitoring Assistant

> AI 기반 데이터베이스 성능 이상 탐지 및 운영 보조 시스템

실시간/배치로 수집된 DB 성능 이상을 AI가 정리하여 운영자의 빠른 판단을 돕는 시스템입니다.
핵심 목적은 "문제를 발견하는 것"이 아니라, **이미 발견된 문제 중 지금 사람이 봐야 할 것을 명확하게 보여주는 것**입니다.

---

## 주요 기능

- **성능 이상 탐지** — baseline 대비 p95 응답 시간, 표본 수, 비율 등 비교
- **이벤트 분류** — PAGE, TICKET, CAPTURE, LOG 등 심각도별 자동 분류
- **AI 요약** — 여러 이벤트를 사람이 이해하기 쉽게 패턴별 요약
- **우선순위 제안** — 위험도 높은 항목 우선 표시
- **노이즈 제거** — 중요한 사건만 남기고 불필요한 알림 필터링

## 아키텍처

```
┌───────────────┐     ┌──────────────────┐     ┌─────────────┐
│  Performance  │ ──→ │  Action Engine   │ ──→ │  AI Summary │
│  Data Source  │     │  (Rule-based)    │     │  (LLM)      │
│  (DB Metrics) │     │                  │     │             │
└───────────────┘     └──────────────────┘     └──────┬──────┘
                                                      │
                                                      ▼
                                               ┌─────────────┐
                                               │  Operator   │
                                               │  Dashboard  │
                                               └─────────────┘

흐름:
1. 성능 데이터 수집 → baseline 비교
2. 규칙 기반으로 조치 후보 이벤트 생성
3. 사람 개입이 필요한 이벤트만 선별 (PAGE, CRIT TICKET)
4. AI가 선별된 이벤트를 요약/정리
5. 운영자가 결과를 보고 최종 판단
```

## 기술 스택

| 구분 | 기술 |
|------|------|
| Language | Python |
| AI/LLM | OpenAI API (요약/분류) |
| Monitoring | Custom Rule Engine |
| Data | DB Performance Metrics (p95, latency, throughput) |

## 프로젝트 구조

```
db_ai/
├── action/           # 이벤트 생성 및 분류 로직
├── ai_kit/           # AI 요약/분석 모듈
├── error/            # 에러 핸들링
├── slow_project/     # 슬로우 쿼리 분석
├── db_ai.md          # 상세 설계 문서
├── requirements.txt  # Python 의존성
└── .gitignore
```

## 설계 철학

| 원칙 | 설명 |
|------|------|
| AI는 결정하지 않는다 | AI는 정리 도구일 뿐, 판단은 사람이 한다 |
| 장애 이전 단계 포착 | 에러가 아닌 "위험 신호"를 다룬다 |
| 노이즈 최소화 | 운영자가 봐야 할 것만 남긴다 |
| 과감한 필터링 | 중요하지 않은 것은 과감히 버린다 |

## 실행 방법

```bash
# 의존성 설치
pip install -r requirements.txt

# 실행
python -m action.main
```
