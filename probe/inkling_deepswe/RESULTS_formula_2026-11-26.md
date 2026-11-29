# Qwen3.8-27B + Codex, formula (optlimit) compaction: benchmark search (2026-11-25/26)

Goal: a benchmark (not LHTB) where formula mode compacts >= 5 times per trial and the model still gets real scores.
Setup: Harbor 0.25, OptlimitCodex via proxy, `--formula codex-hub --prices qwen3.8-flash --learn`, effort medium,
vLLM 0.27.1 on GPU 3 (8600) and GPU 4 (8601), 3-4 trials per GPU. Configs: configs/sweep/qf_*.yaml. Status: `python3 qf_status.py <job>`.

| Benchmark | Tasks | Budget | Compactions / trial | Score | Self-finish | Verdict |
|---|---|---|---|---|---|---|
| ProgramBench | 10 | 3-4 h | 2-7 (5 of 10 runs >= 5) | all 0 (`missing_compile_sh`) | no (all hit limit) | count met, unsolved |
| NL2Repo-Bench small | 7 | 3 h | 1-3 | 0.35-0.99 (5 scored) | yes (60-150 min) | solvable, few compactions |
| NL2Repo-Bench larger | 8 | 5 h | 1-4 | 0.80, 0.85, 0.51, 0.04, 0, 0 + 2 infra failures | mostly (130-270 min) | solvable, few compactions |
| SWE-bench Pro | 6 | 2 h | 1 (one task 3) | 2/6 solved | yes | too few compactions |
| CRUST-bench | 3 | 2 h | 0-2 | 0/3 | no | unsuitable |
| AlgoTune | 2 | - | 0 | solved in 11-14 min | yes | too short |

NL2Repo detail (compactions, reward): docopt-ng 3, 0.989 | retrying 1, 0.870 | asteval 3, 0.846 | humanize 3, 0.802 |
python-slugify 1, 0.756 | emoji 2, 0.529 | pyjwt 2, 0.508 | schedule 2, 0.346 | cerberus 4, 0.036 (5 h timeout) |
voluptuous 3, 0 (agent's pyproject.toml overrides test collection: 0 items) | tenacity 4, 0 (tests hang in test_asyncio: harness tester timed out at 600 s; manual run also hung) |
sqlparse 1, 0 (single response ran >2 h, agent error) | markupsafe 2 and parse 1 (score lost) | tinydb (Codex install flake x2).

## Why < 5 compactions on solvable tasks
- Qwen emits single responses of 15-90K output tokens (13-70 min) and summaries of 3-15K tokens. Learned g and C rise,
  so L* moves from ~52K to 60-150K. Roughly one compaction per 1-1.5 h.
- NL2Repo re-sends the 15-25K token spec after each compaction (higher Lp).
- Compactions ~ T*sqrt(g/2C): solvable tasks are short; long ones (ProgramBench) are unsolved.

## Harness fixes used (task copies under data/_dl only)
- ProgramBench: own images `qfpb/<task>:codex` (Node 22 + codex preinstalled), `docker_image` in task.toml.
- NL2Repo: tester image prefix -> ghcr.io/multimodal-art-projection/nl2repobench/; `auto_mounting: true`;
  tester WAIT_TIMEOUT 3600 -> 36000; parse `pip install -e . &` race; snapshots + `runs/nl2snap/score.sh` for manual scoring.
- Open: sortedcontainers (148K-char instruction as argv), Codex npm install flake, verifier-side 600 s tester wait (tenacity).

## Options to reach >= 5 on NL2Repo (not applied)
- Cap max output tokens per response (a guard; user rule says propose only).
- Lower-C price assumption or fixed limit_max (e.g. 60K) so L* stays near 50K.
- Larger NL2Repo tasks with 8 h+ budget (cerberus/tenacity reached 4 in 4.5-5 h).

## 10 h rerun of larger NL2Repo tasks (qf_nl2X1/X2/X3, 09:22-17:30) and a contamination finding
| Task | Compactions | Minutes | Reward | Reference downloaded by agent |
|---|---|---|---|---|
| pyquery | 4 | 163 | 0.973 | yes (pip download pyquery) |
| pypinyin | 4 | 216 | 0.988 | yes (pip download pypinyin==0.55.0) |
| cookiecutter | 4 | 250 | 0.202 | no clear download |
| cerberus | 3 | 236 | 0.076 | no |
| sqlparse | 2 | 41 | 1.0 | yes (git clone + pip download) |
| tqdm | 2 | 57 | 1.0 | yes |
| autopep8 | 2 | 43 | 1.0 | yes |
| tenacity | 2 | 65 | 1.0 | yes (git clone jd/tenacity) |

Nobody used the 10 h budget; max is still 4 compactions.
The task network lets the agent reach PyPI/GitHub, and Qwen downloads the original package in many trials
(also earlier: emoji, markupsafe, humanize). Scores of those trials are invalid.
Clean trials: docopt-ng 0.989 (3), retrying 0.870 (1), asteval 0.846 (3), python-slugify 0.756 (1), pyjwt 0.508 (2),
schedule 0.346 (2), cookiecutter 0.202 (4), cerberus 0.04-0.08 (3-4).
For valid NL2Repo scores the network must block pypi.org / files.pythonhosted.org / github.com after agent setup.

## 2026-11-27 추가: 네트워크 차단 재실행 (Qwen3.8-27B, 10시간 예산)

조건: Codex + Qwen3.8-27B, 공식 방식(codex-hub, 학습, 한도 상한 180K), 출력 상한 없음.
정답 패키지 접근 차단: PyPI 필터 프록시(해당 패키지 404) + github/pypi 등 호스트 차단, Codex 사전 설치 이미지.
작업: qf_nc1, qf_nc2 (2026-11-26 18:14 ~ 2026-11-27 04:15).

| 과제 | 압축 | 점수 | 시간(분) | 판정 |
|---|---|---|---|---|
| pyquery | 5 | 0.689 | 365 | 유효. git clone, pip download 시도 모두 실패 확인 |
| sqlparse | 7 | 0.382 | 546 | 유효. 정답 패키지 다운로드 실패 확인 |
| tqdm | 8 | 0.0 | 560 | 채점 문제: 에이전트의 pyproject 설정 탓에 테스트 0개 수집 |
| jinja | 7 | 0.0 | 600 (시간 초과) | 채점 시 `jinja2` 모듈 없음(패키지 배치/설치 안 됨) |
| autopep8 | 4 | 0.064 | 451 | 유효 |
| pypinyin | 4 | 0.184 | 355 | 유효 |
| tenacity | 2 | 0.024 | 207 | 유효 |
| more-Itertools | 0 | 0.977 | 133 | **무효**: 작업공간이 비어도 0.977 (채점 환경에 설치된 more_itertools를 테스트가 불러옴). 과제 제외 |

- 목표 조건(공식 방식 압축 5회 이상 + 0이 아닌 유효 점수): pyquery, sqlparse 두 과제에서 충족.
- 5회에 닿는 데 6~9시간이 걸린다. 학습된 한도는 98~145K.
- 필터 프록시가 막은 요청은 14건(8개 패키지 모두 시도됨).
- 대조: Gemma가 거의 빈 작업공간으로 끝낸 sqlparse는 0.009, 1시간 만에 끝난 pyquery는 0.203 → 두 과제의 점수는 에이전트 코드에서 나온 것.

## Gemma 4 31B 짧은 확인 (qf_gm1, 1시간 예산, 같은 차단 조건)

- vLLM nightly(0.34.1rc1 개발 빌드), 파서 gemma4. 도구 호출 정상. KV 캐시 약 208K 토큰(가중치 58 GB).
- "이제 ~하겠습니다" 문장만 쓰고 턴을 끝내는 일이 반복됨: sqlparse는 명령 13개 뒤 종료(0.009), more-Itertools는 한 문장 뒤 종료.
- pyquery는 1시간 시간 초과, 압축 2회, 0.203. 요약 길이 약 1.2~1.3K 토큰(짧음).
- 결론: 긴 작업용으로는 부적합(조기 종료). 추가 실행 안 함.

## Inkling 2 Mini (qf_ik1 04:18 시작, qf_ik2 05:04 시작, 10시간 예산, 같은 차단 조건, 출력 상한 없음)

- vLLM nightly, 파서 inkling. 도구 호출·추론 토큰 보고 정상. KV 캐시 약 79만 토큰.
- ik1: sqlparse, tqdm, autopep8, pyquery / ik2: pypinyin, tenacity, jinja.
- 결과는 종료 후 추가.

### Inkling 2 Mini 중간 결과 (06:54 기준, jinja만 진행 중)

| 과제 | 압축 | 점수 | 시간(분) | Qwen(차단) 압축 / 점수 / 시간 | 비고 |
|---|---|---|---|---|---|
| pyquery | 10 | 0.689 | 146 | 5 / 0.689 / 365 | 두 모델 모두 51/74 통과(나머지 23개는 대부분 웹 요청 테스트) |
| autopep8 | 10 | 0.071 | 72 | 4 / 0.064 / 451 | |
| pypinyin | 5 | 0.255 | 75 | 4 / 0.184 / 355 | 주의: `pypinyin-dict` 패키지(사전 데이터)를 받아 참고함. 필터 목록에 없던 이름 |
| sqlparse | 4 | 0.154 | 106 | 7 / 0.382 / 546 | |
| tenacity | 4 | 0.323 | 43 | 2 / 0.024 / 207 | |
| tqdm | 4 | 0.0 | 98 | 8 / 0.0 / 560 | 두 모델 모두 테스트 0개 수집 → 과제/채점 문제 |
| jinja | 15+ (110분 시점) | 진행 중 | | 7 / 0.0 / 600 | |

- 정답 패키지 다운로드 시도는 모두 차단됨(필터 프록시 BLOCK 11건 추가). 로그의 "Successfully installed <패키지>"는 작업공간 자체 설치(`pip install -e /workspace`).
- Inkling은 스스로 일찍 끝낸다(43~146분). 학습된 한도 44~114K로 Qwen(98~145K)보다 낮아 압축이 자주 일어난다.
- 첫 응답에서 10분 넘는 긴 생성이 sqlparse, tqdm에서 한 번씩 있었으나 이후 반복되지 않음. 출력 상한 없이 진행.

### Inkling 추가 결과 (2026-11-27 08:10)

- jinja: 압축 20회, 0.177(161/627 통과), 120분, 스스로 종료. (Qwen: 7회, 0.0, 시간 초과)
- 새 과제 배치 qf_ik3 (06:56 시작, 차단 필터 포트 34901):
  - structlog: 압축 10회, 0.109, 72분
  - boltons: 압축 9회, 0.0, 74분 (채점 출력이 도중에 끊김; 대부분 실패)
  - deepdiff: 압축 5회, 0.0, 69분 (채점기 600초 시간 초과)
  - tablib: 시작 실패 (ValueError: embedded null byte, 과제 지시문 문제)
- qf_ik4 (bleach, tinydb, freezegun, funcy; GPU 3)와 qf_ik5 (asteval, pyjwt, cookiecutter, cerberus; GPU 4, 필터 포트 34902) 08:12경 시작. qf_ik6 (docopt-ng, retrying, python-slugify, schedule-master) 대기.

## 2026-11-27 오후: 모델·벤치마크 확장 (중간 기록, 16:25)

요약 스크립트: `python3 qf_summary.py <job>...` (과제, 분, 점수, 압축, 턴, 한도 범위, 최대 응답, 15K 초과 응답 수, 추론 비중).

모델 판정 (모두 Codex + 공식 방식, NL2Repo 차단 4개 과제 기준)
- Inkling 2 Mini: 적합. NL2Repo 22개 중 8개가 압축 5회 이상 + 0이 아닌 점수, 38~146분에 스스로 종료. 추론 비중 33~85%.
- Muse-Glimmer-30B (FP8): 부적합. 6~20분 만에 뼈대만 만들고 종료(점수 0~0.04, 압축 1회). Codex 하위 에이전트를 스스로 사용.
- Laguna XS 2.1 (FP8): 부적합. 요약이 0.1~1K 토큰 → 공식 한도가 20K(하한 45K를 걸면 45K)에 붙어 3턴마다 압축(73분 135~628회, 하한 적용 시 98분 30~100회). 중단, 점수 없음.
- Qwen3.6-27B (FP8): 부적합. pyquery 조기 종료(0점), 나머지는 한도 23~28K로 내려가 144분에 27~75회 압축. 중단.
- Gemma 4 31B: 부적합(조기 종료). DaisyRose-27B (FP8, 추론 강도 medium): 진행 중, 긴 응답(19~31분) 양상.

Inkling, NL2Repo 외 벤치마크
- ProgramBench (9개, 3 h): 압축 20~39회, 전부 0점(`compile.sh` 미작성, 시간 초과). 부적합.
- SWE-bench Pro (15개 정상 실행): 10개 해결, 압축 0~4회, 12~87분. 풀리지만 압축 부족.
- Terminal-Bench 2.1 (8개): 4개 해결, 압축 0~4회. 과제 제한 시간이 짧음.
- Terminal-Bench 4 (진행 중): freight-dispatch-shift 압축 9회 0점. 압축 많고 점수 없음.
- CRUST-bench (5개): ltre 7회/1.0/125분, fslib 5회/1.0/91분, megalania 3회/1.0/54분, recordmanager 4회/0, holdem-odds 2회/0. 조건 충족.
- Frontier-CS 알고리즘 (3개): algorithm-5 8회/0.54/67분, algorithm-7 6회/0.54/54분, algorithm-45 0회/0.356. 조건 충족. 추가 과제는 `data/frontier_cs_gen` (어댑터로 생성).

운영 메모
- 동시 배치가 많으면 부하 평균 200 이상 → 환경 시작 10분 제한 초과. 배치당 동시 2~3개로 제한.
- Docker 네트워크 주소 풀 소진("all predefined address pools have been fully subnetted"): Frontier-CS는 trial당 네트워크 2개 사용.
- Inkling은 ProgramBench에서 이미지 보기 도구를 쓰므로 서버를 이미지 입력 허용(`serve_vllm_inkling_mm.sh`)으로 띄워야 함.

## 2026-11-27 저녁: Inkling + OpenRouter 가격표, 벤치마크 확장 (21:20 기록)

가격표 행 (`configs/prices.json`, 실험 사본): `inkling-2-mini-deepinfra` = 입력 $0.075/M, 출력 $0.30/M, 캐시 읽기 $0.015/M (alpha 5.0, beta 20.0). 초기 한도 47.9K (Qwen 가격표 53.6K). 아래 `ip*` 작업은 모두 이 행, `ik*` 작업은 Qwen 가격표 행.

### NL2Repo-Bench (네트워크 차단, 3 h) — 새 가격표
| 과제 | 압축 | 점수 | 분 | 추론 비중 | 15K 초과 응답 |
|---|---|---|---|---|---|
| pyquery | 9 | 0.716 | 179 | 61% | 5 |
| jinja | 9 | 0.164 | 190 | 53% | 7 |
| autopep8 | 10 | 0.066 | 170 | 58% | 5 |
| pypinyin | 7 | 0.136 | 133 | 61% | 2 |
| asteval | 5 | 0.670 | 63 | 64% | 3 |
| cookiecutter | 23 | 0.215 | 86 | 40% | 1 |
| docopt-ng | 6 | 0.246 | 97 | 84% | 5 (최대 123K) |
| pyjwt | 3 | 0.311 | 51 | 47% | 2 |
8개 중 7개가 압축 5회 이상 + 0이 아닌 점수. qf_ip3 (structlog, funcy, bleach, tinydb) 21:13 시작.

### SlopCodeBench (다단계 체크포인트, 같은 대화 이어 가기) — 새 가격표
| 문제 | 압축 | 핵심 통과율 | 분 | 추론 비중 |
|---|---|---|---|---|
| file_backup | 2 | 1.0 (엄격 0.50) | 36 | 56% |
| etl_pipeline | 7 | 1.0 | 66 | 47% |
| log_query | 16 | 0.95 | 115 | 67% |
- code_search: Codex 설치 실패("NVM failed to load"). 과제 이미지가 `XDG_CONFIG_HOME`을 지정해 nvm이 `$HOME/.nvm` 밖에 설치됨 → 실험용 어댑터에 `unset XDG_CONFIG_HOME` 수정 추가(21:00 이후 시작한 작업부터 적용).
- 다단계 과제는 에이전트 설정에 `resume_trajectory: true` 필요. Harbor가 `resume --last`를 직접 붙이므로 어댑터가 한 번 더 붙이지 않도록 수정함.
- qf_ipsc3 (circuit_eval, dag_execution, file_merger, metric_transform_lang) 진행 중.

### DeepSWE v1.1 (공식 제한 90분) — 새 가격표
| 과제 | 압축 | 결과 (대상 테스트 통과) | 분 | 추론 비중 |
|---|---|---|---|---|
| textual-richlog-follow-state | 10 | 해결 | 38 | 61% |
| httpx-deterministic-cookie-store | 5 | 해결 (115/115) | 33 | 59% |
| psd-tools-blend-range-api | 4 | 해결 (45/45) | 18 | 55% |
| tengo-destructuring-bindings | 14 | 해결 | 71 | 59% |
| dasel-html-document-format | 3 | 실패 (139/146) | 33 | 60% |
| expr-try-catch-errors | 13 | 실패 (69/79) | 72 | 64% |
| obsidian-linter-scoped-ignore-markers | 5 | 실패 (27/33) | 31 | 69% |
| pest-character-class-coalescing | 6 | 실패 (82/104) | 52 | 63% |
| python-statemachine-state-data-scoping | 12 | 실패 (0/72) | 52 | 42% |
| tomlkit-toml-table-converters | 11 | 실패, 시간 초과 | 91 | 86% |
10개 중 4개 해결, 8개가 압축 5회 이상. 한도 40~85K. 시작 실패 4개(네트워크 풀 소진 3, 이미지 내려받기 오류 1)는 qf_ipds3로 재실행 중.
- (11-28 정정) DeepSWE는 에이전트 단계 네트워크가 막혀 있음: task.toml의 agent `network_mode = "no-network"`, 설치 단계만 열림. 이전의 "네트워크가 열려 있음" 메모는 틀렸음. 패키지 차단은 필요 없음.

### Frontier-CS 알고리즘 — Qwen 가격표, 점수 정정
어댑터가 `${HOST_ARTIFACTS_PATH}/judge/proxy`를 마운트하는데 Harbor 0.25에서 변수가 비어 모든 trial이 호스트 `/judge/proxy` 한 곳에 제출 기록을 쌓음. 채점기의 "최고 제출 점수 사용"이 다른 문제의 제출을 집어 올 수 있음 → `python3 fc_true_scores.py`로 문제 번호별 재집계.
| 문제 | 압축 | 실제 점수 (result.json 값) | 분 |
|---|---|---|---|
| 7 | 6 | 0.540 (0.54) | 54 |
| 5 | 8 | 0.487 (0.54, 오염) | 67 |
| 10 | 8 | 0.530 (0.54, 오염) | 181, 시간 초과 |
| 120 | 7 | 0.420 (0.54, 오염) | 172 |
| 1 | 3 | 0.598 (0.598) | 58 |
| 14 | 3 | 0.0 (0.598, 오염) | 77 |
| 45 | 0 | 0.356 (최종 답 0.341) | — |
추론 비중 71~90%, 응답 최대 105K 토큰. 2, 3, 30, 60, 80 진행 중.

### 그 밖 (Qwen 가격표)
- CRUST-bench 2차: fslib 5회/1.0/91분, ltre 7회/1.0/125분, megalania 3회/1.0/54분, recordmanager 4회/0/43분, holdem-odds 2회/0/24분, skp 10회/0/182분(시간 초과).
- Terminal-Bench 4 (6개): 전부 0점. atrx-vep-crispr 19회/163분, interleaved-vigenere 33회/196분(시간 초과), sound-change-cascade 13회/182분(시간 초과), freight-dispatch-shift 9회/60분, 나머지 2개는 압축 0회.
- DaisyRose-27B (FP8, 추론 강도 medium), NL2Repo 4개: 전부 3시간 제한 초과. 압축 2~3회, 한도 54~163K, 추론 비중 73~95%. pyquery 0.568, pypinyin 0.164, autopep8 0, jinja 0. Qwen3.8과 같은 긴 응답 양상 → 조건 미충족.

### Longtail-SWE (공식 제한 60분), RoadmapBench (공식 제한 120분) — 새 가격표, 시험 실행
- Longtail-SWE qf_iplt1: Julia transfermatrix.jl-111 압축 7회, 0점, 64분(시간 초과, 추론 92%). Erlang·Elixir·Swift 3개는 위 nvm 문제로 시작 실패 → qf_iplt2로 재실행 중.
- RoadmapBench qf_iprb1 (Go 2, Python 1, Rust 1; 단계별 가중 부분 점수): 87분 시점 압축 10회, 23회. 과제 사본은 `data/_dl/roadmapbench_run` (저장소 사본 제외; 이미지 `znpt/roadmapbench-*` 사용).

`qf_summary.py` 수정: 실행 중 trial의 점수 오표시 수정, 시간 초과 trial의 추론 비중을 프록시 기록에서 계산.

## 2026-11-28 03:50: 저녁 배치 최종 결과 (모두 Inkling 2 Mini, Codex, 공식 방식)

### DeepSWE v1.1 재실행 4개 (새 가격표) → 합계 14개 중 5개 해결, 12개가 압축 5회 이상
| 과제 | 압축 | 결과 | 분 | 추론 비중 |
|---|---|---|---|---|
| happy-dom-abort-pending-body-reads | 7 | 해결 | 32 | 52% |
| fastapi-deprecation-response-headers | 8 | 실패 | 36 | 54% |
| csstree-shorthand-expansion-compression | 6 | 실패 | 66 | 69% |
| opa-template-string-reconstruction | 31 | 실패, 시간 초과 | 92 | 70% |

### RoadmapBench (새 가격표, 제한 120분, 네트워크 열림)
| 과제 | 압축 | 점수 | 분 | 추론 비중 | 비고 |
|---|---|---|---|---|---|
| fbr-2.40.0 (Go) | 14 | 1.0 | 75 | 43% | 스스로 종료, 정답 받기 흔적 없음 |
| fyn-2.4.0 (Go) | 21 | 0.286 | 123, 시간 초과 | 71% | 흔적 없음 |
| fal-2.0.0 (Python) | 31 | 0.143 | 123, 시간 초과 | 44% | **`pip download falcon==2.0.0` 실행(목표 버전)** → 무효 |
| dsl-2.1.0 (Rust) | 17 | 0.0 | 123, 시간 초과 | 77% | **상위 저장소 v2.2.0 파일을 curl로 20회 받음** → 무효 |
압축은 충분(14~31회)하지만 네트워크를 막지 않으면 4개 중 2개에서 정답 버전을 받는다. 패키지 저장소와 GitHub 차단이 선행돼야 함.

### Longtail-SWE (새 가격표, 공식 제한 60분): 5개 전부 시간 초과 0점
Julia 7회, Erlang 6회, Elixir 19회, OCaml 16회, Swift 10회 압축. Lua 과제는 환경 시작 실패. 60분 제한으로는 Inkling이 끝내지 못함(제한을 늘리면 다시 볼 수 있음).

### SlopCodeBench 추가 (새 가격표)
| 문제 | 압축 | 핵심 통과율 | 분 | 추론 비중 |
|---|---|---|---|---|
| circuit_eval | 17 | 0.946 | 169 | 58% |
| dag_execution | 67 | 0.328 | 254 | 72% |
| metric_transform_lang | 254 | 0.45 | 354 | 69% |
- file_merger: Codex 설치 실패(다른 원인, 미조사).
- **dag_execution, metric_transform_lang에서 한도가 28K까지 내려가 압축이 과도하게 반복됨** (Laguna·Qwen3.6에서 본 한도 붕괴와 같은 양상이 Inkling의 긴 다단계 세션에서도 발생). 체크포인트가 많은 문제는 3시간을 넘김.

### Frontier-CS 나머지 (Qwen 가격표, 문제 번호별 재집계 점수)
| 문제 | 압축 | 실제 점수 (result.json 값) | 분 |
|---|---|---|---|
| 2 | 12 | 0.482 (0.598) | 181, 시간 초과 |
| 3 | 7 | 0.160 (0.598) | 161 |
| 30 | 14 | 0.424 (0.616) | 103 |
| 60 | 8 | 0.616 (0.639) | 123 |
| 80 | 7 | 0.639 (0.639) | 63 |
12개 합계: 9개가 압축 5회 이상 + 0 초과 점수. 추론 비중 71~93%, 응답 최대 184K 토큰.

### NL2Repo 3차 (새 가격표)
structlog 13회/0.0/83분, bleach 6회/0.0/51분, funcy 4회/0.148/46분, tinydb 2회/0.858/32분.
새 가격표 12개 합계: 압축 5회 이상 9개, 그중 0 초과 점수 7개.

### 종료 상태
모든 배치 종료. Inkling 서버 4개(GPU 0, 2, 3, 4)와 PyPI 필터 3개를 PID로 종료. 모델·이미지·데이터는 삭제하지 않음.

## 2026-11-28 추가

### 후보 모델 추가 시험 (모두 Codex + 공식 방식, 모두 탈락)
| 모델 | 시험 | 결과 |
|---|---|---|
| gpt-oss-20b | 8개 과제 | 거절 또는 글만 출력, 0점, 압축 0회 (vLLM 도구 형식 400은 tool_shim.py로 우회) |
| Qwen3-Coder-30B FP8 | 8개 세션 | 7개에서 요청이 끝나지 않음 |
| Nemotron 3.5 Lightning | DeepSWE 4개, NL2Repo | DeepSWE f2p 0, 압축 54~80회, 전부 시간 초과. NL2Repo 한도 붕괴(51분에 321~439회), limit_min 60000에서도 0점 |
| North Mini Code 1.0 | DeepSWE, NL2Repo | DeepSWE f2p 0, 압축 21~128회, 압축 후 요약을 다시 요구. NL2Repo(바닥값 적용) 0점 |
사용자 결정: Nemotron과 North Mini Code 제외. 조건에 맞는 모델은 Inkling 2 Mini 하나.
탈락 모델 디렉터리 8개는 사용자 승인으로 삭제(~/models에는 Inkling-2-Mini, Qwen3.8-27B, gpt-oss-20b만 남음).

### Inkling 비용 비중 (DeepInfra 가격: read 0.015 / write 0.075 / output 0.30 $/M)
- DeepSWE 14개 $4.10(과제당 $0.29): read 50.0%, write 24.5%, output 25.2%. 요약 호출이 비용의 20.3%.
- Frontier-CS 12개 $3.45: read 28.8%, write 26.2%, output 44.9%. 요약 호출 15.6%. (Qwen 가격표로 실행, 가격만 사후 적용)

### Inkling 평균 공식 한도 (벤치마크별)
ProgramBench 48K, SWE-bench Pro 52K, DeepSWE 57K(48~64K), TB4 59K, SlopCodeBench 61K, RoadmapBench 65K, Longtail 67K,
Frontier-CS 77K(48~126K), NL2Repo 새 가격 82K(55~122K), CRUST 82K, NL2Repo Qwen 가격 86K.

### 재호출(R) 런타임 측정과 사전값 보정
- 코드: reread.py(scan "all": 스크립트의 모든 명령 검사, 창별 호출 수), controller.py(reread_scan / reread_natural_rate / reread_prior_weight 옵션, 기본값 불변), proxy.py(창 호출 수 기록). 백업 runs/*.bak-1128.
- calib_reread.py: 프록시 로그에서 창별 재호출 수·호출당 비용·Lp·summary_out·g·gamma를 재서 priors 행을 씀. `--virtual K`는 압축 없는 세션을 가상 창으로 잘라 자연 발생률을 잼.
- priors 행 `codex-inkling-deepswe`: Lp 4837, L0 11800, g 1489, gamma 4.62, summary_out 6309, reread_turns 6.97, reread_turn_out 346, reread_scan all. 첫 한도 58.5K(codex-hub 행은 47.9K).
- 이전 사전값(codex-hub)의 예측 오차(121회 압축): 합계 +9%(예측 703K → 실제 767K read 단위), 첫 압축 +62%. 원인: 재호출 사전값 3.5 대 실측 7.0, gamma 사전값 1.0 대 실측 4.6.
- 보정 사전값(qf_cmp_f2, 100회 압축): 합계 -2%(예측 927K → 실제 904K), 요약 -2%, 재호출 -3%. 첫 압축은 -22%(재호출 예측 468K 대 실제 289K), 4회차 이후 +2%. 실제 비중: 요약 50%, 재호출 48%, 인계 3%.
- 실시간 갱신 방식 재생 비교(rr_online_replay.py): 실행 방식 편향 -13% / MAE 34%, 끝나는 창을 포함한 최근 3창 평균("live") -7% / 31%. L에 주는 영향은 약 3%. 미구현(사용자 답 대기).

### Inkling DeepSWE v1.1 공식 대 native (Codex 기본 200K), 과제당 1회
설정: Codex, reasoning_effort medium, 과제 제한 90분(공식값), 조건당 동시 3개, GPU 4(공식 :8601) / GPU 0(native :8602).
1차 14개(qf_cmp_f2 / qf_cmp_n1) 결과, `python3 cmp_arms.py qf_cmp_f2 qf_cmp_n1`:
| | 해결 | 평균 f2p 통과율 | 압축 | 호출 수 | 시간 합(분) | 비용 | 호출당 비용 | 시간 초과 |
|---|---|---|---|---|---|---|---|---|
| 공식 | 4 | 0.726 | 115 | 3,989 | 680 | $4.09 (read 53.0 / write 23.5 / out 23.5%) | $0.00103 | 3 |
| native | 4 | 0.900 | 8 | 2,319 | 507 | $4.14 (read 77.3 / write 8.9 / out 13.8%) | $0.00178 | 0 |
- 공식만 해결: httpx, psd-tools. native만 해결: tengo, tomlkit. 둘 다: happy-dom, obsidian-linter.
- 공식의 시간 초과 3개(opa, python-statemachine, tengo)는 f2p가 0으로 기록됨. 이 3개를 빼면 공식 $2.24 대 native $2.70(-17%), f2p 0.924 대 0.969 (사후 구분이라 참고용).
- 호출당 비용은 공식이 42% 낮지만 호출 수가 72% 많아 총비용은 같음. 압축 1회당 추가 호출은 약 14.5(시간 초과 3개 제외 시 약 11). 재호출로 잡힌 호출은 창당 8.2.
- native를 28호출 가상 창으로 자른 자연 발생률: 호출당 0.177(scan all). 공식 실행은 0.261. 창 31호출 기준 자연분 5.5, 압축 몫 약 2.6.
나머지 99개(qf_cmp_f3 10:11 시작 / qf_cmp_n2 08:54 시작)는 진행 중. 오류로 끝난 과제는 조건별로 1회 재실행(runs/chain_cmp_rerun.sh → qf_cmp_f3r / qf_cmp_n2r).
- qf_cmp_n2에서 09:31~09:48에 세 과제(adaptix, aiomonitor, anko-default)가 동시에 "stream disconnected"로 실패. 그 17분간 프록시에 요청이 오지 않았고 프록시 CPU 사용도 없었음. 같은 시각 공식 쪽은 정상. 원인 미확인(컨테이너→프록시 연결 문제로 추정). 재실행 대상.

## 2026-11-29 추가

### native 연결 끊김의 원인 (11-28 09:31 사건)
- `scripts/run_harness_job.sh`는 프록시 주소를 `hostname -I`의 첫 주소로 잡는다. Docker 네트워크가 많으면 첫 주소가 eno1(<호스트 주소>)이 아니라 어느 trial 네트워크의 브리지(172.x.0.1)가 된다.
- qf_cmp_n2(native)는 172.20.0.1을 받았다. 그 서브넷을 쓰던 네트워크가 지워지면 다른 네트워크가 같은 서브넷을 다시 받을 때까지 agent가 프록시에 닿지 못한다.
- 프록시 로그에서 요청이 끊긴 구간: n2는 18.3분(11-28 09:31), 7.1분(11-28 21:08) 두 번, 합 25분 / 922분. f3(formula, <호스트 주소>)는 3분 넘는 공백 없음.
- 영향: 토큰·비용·호출 수에는 영향 없음(프록시에 닿지 않은 요청은 집계되지 않음). 시간과 시간 초과에는 native 쪽에 불리하게 작용할 수 있음(oxvg-structural-selector-preservation 시간 초과 trial이 7분 공백에 걸침).
- 조치: 이후 실행은 `OPTLIMIT_PROXY_HOST=<호스트 주소>`로 고정(`runs/chain_cmp_fy.sh`). n2는 그대로 두고 끝난 뒤 인프라 오류 trial만 재실행.

### 고정 한도(61K) 실험 배치 (11-29 00:18 시작)
- 과제 묶음: `configs/deepswe_tiers.json` (S25 ⊂ S50 ⊂ S99, 언어 비율 유지, 1차 14개 별도).
- GPU 3 (:8603): qf_cmp_xa (S25) → 재실행 → qf_cmp_xc2 (S99 나머지 중 24개)
- GPU 2 (:8604): qf_cmp_xb (S50 나머지 25개) → 재실행 → qf_cmp_xd (1차 14개)
- GPU 0 (:8602): native 종료 → n2 재실행 → qf_cmp_xc1 (S99 나머지 중 25개)
- qf_cmp_xb는 00:11에 브리지 주소(172.31.0.1)로 시작돼 5분 만에 중단, `jobs/_aborted/`로 옮기고 다시 시작.

### 90분 제한 본 실행 종료 (DeepSWE v1.1 113개, Inkling 2 Mini + Codex, 조건당 1회)
| 조건 | 해결 | 시간 초과 | 근소한 실패(f2p≥0.9) | 그 외 | 평균 f2p | 비용 합 |
|---|---|---|---|---|---|---|
| formula (시작 58.5K) | 41 | 11 | 25 | 36 | 0.746 | $29.50 |
| native | 38 | 6 | 38 | 31 | 0.787 | $29.75 |
| 고정 61K | 28 | 21 | 27 | 37 | 0.649 | $30.44 |

- 비용 합은 로그가 매칭된 109개 기준. 시간 초과는 f2p 0으로 기록됨. 재현: `python3 cmp3.py [S25|S50|S99|first14] [-v]`.
- 묶음(`configs/deepswe_tiers.json`): S25 formula 13 / native 10 / 61K 4, S50 22 / 19 / 10, S99(95개 시점) 36 / 33 / 23.
- formula 한도(압축 886회): 평균 62.3K, 중앙값 60.7K, p10 50.1K, p90 78.1K, 최소 38.9K, 최대 105.5K. 과제별 평균 47.0~88.8K(sd 9.0K), 과제 내 sd 중앙값 5.6K. `python3 lim_by_task.py qf_cmp_f2 qf_cmp_f3 qf_cmp_f3r`.
- calibration 값만 쓴 고정 한도: 실행 prior 58.5K, 113개로 다시 재면 61.5K(재호출 8.29회, 회당 출력 444). R 없이 40.1K, 재호출 14회 가정 71.3K.

### 고정 61K 대 formula (`python3 why_fixed.py`)
- 과제 단위: formula만 해결 22, 61K만 해결 9 (부호 검정 p=0.029). formula 대 native는 17 대 14.
- 한도 차이로 설명되는 것은 시간 초과: formula 평균 한도 75K 이상 13개 과제에서 61K는 압축 183회(formula 93), 시간 초과 8건(formula 2), 해결은 3 대 3.
- 해결 수 차이는 한도 구간과 무관하게 퍼져 있음(55~67K 56개 과제에서 18 대 14). 잃은 22개 중 시간 초과 2, 근소한 실패 11.
- 차이가 S25(10 대 1)와 S50 나머지(4 대 1)에 몰려 있고 나머지 63개에서는 8 대 7. 두 조건 모두 스스로 끝난 91개 과제의 f2p는 0.839 대 0.805(차이 +0.034, 95% 구간 −0.037~+0.108), partial 0.934 대 0.940.
- 결론: 61K의 불리함으로 확인되는 것은 시간 초과 증가. 해결 수 차이 전체를 한도 탓으로 볼 근거는 1회 실행으로는 부족.

### 시간 초과 과제 재실행 (제한 6시간, `runs/chain_cmp_long.sh`, 상태 `python3 long_status.py`)
- native 6개: 모두 스스로 종료, 해결 3. 6개 중 5개는 이번에는 90분 안에 끝남(같은 과제도 실행마다 시간이 크게 다름).
- formula 11개 중 8개 종료 시점: 해결 3, 6시간 상한 1건(arktype-json-schema-refs-dependencies).
- 고정 61K 21개 중 13개 종료 시점: 해결 6 (dynamodb-toolbox-lazy-recursive-schemas는 90분 제한에서 압축 25회 뒤 시간 초과, 재실행에서 137분에 해결).

### 동일 budget 실험 (11-29 22:35 대기열 등록)
- 과제당 누적 추론 비용 $0.20(요약 호출 포함, DeepInfra 가격)에서 프록시가 종료시킴: `OPTLIMIT_COST_BUDGET_USD`, `OPTLIMIT_BUDGET_PRICES` (`optlimit/proxy.py`, 로그 action `budget_stop`).
- 종료 시 커밋 안 된 작업을 자동 커밋해 채점하는 과제 사본 `deep-swe-1-1-ac` 사용, agent 시간 제한 ×4.
- 조건: formula(재호출 사전값 가중치 0), native, 고정 61K, 고정 80K. S25부터. 설정 `configs/sweep/qf_b20_*.yaml`, 체인 `runs/chain_cmp_bud.sh`.
- 기존 실행으로 뽑은 "budget 안에 끝나고 해결" 수(109개): $0.20에서 formula 27 / native 16 / 61K 16, $0.40에서 36 / 28 / 25. 호출 수 budget 200회에서는 25 / 27 / 16.
