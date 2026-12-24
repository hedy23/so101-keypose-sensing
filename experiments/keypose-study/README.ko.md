# 연속 동작과 선택 관측을 함께 비교하기

[원본 Sensor Skillbook](https://github.com/jhyeong687/so101-sensing-cost/tree/886d501dd85953917dff911a8caff4893dd3cbd2)의 SO-ARM101 환경에서 **한 번에 계획할 동작 수**와 **동작이 끝날 때 전달할 관측**을 바꾼다. [SOLVE §3.2와 그림 6](https://arxiv.org/html/2611.34750v1)에서 한 번에 여러 목표 자세를 지정하는 방식을 가져왔다. 로봇은 원본의 5축 역기구학, 그리퍼와 속도 제한을 사용한다. SOLVE의 6자유도 로봇, 깊이 질의, 경험 학습은 추가하지 않았다.

| 조건 | 초기 관측 | 한 번에 내릴 수 있는 조작 명령 | 성공적으로 동작을 마친 시점 |
|---|---|---|---|
| A | 전체 | 이동 또는 파지 | 전체 |
| C | 없음 | 이동 또는 파지 | 필요할 때 별도 관측 |
| E | 없음 | 이동 또는 파지 | 선택 관측 |
| A′ (`AP`) | 전체 | 단일 동작 또는 최대 3개 목표 자세 | 전체 |
| F | 없음 | 단일 동작 또는 최대 3개 목표 자세 | 선택 관측 |

모든 조건에 기본 로봇 상태가 있으며 별도 관측 명령을 쓸 수 있다. AP의 전체 관측은 원본 A처럼 센서 7종을 전달한다. 양손 촉각은 좌우 배열 2개로 기록된다. F도 E와 동일하게 별도 요청과 명령 끝의 `observe_after`를 모두 지원한다.

## 공개 그리퍼로 검증한 결과

MuJoCo 3.17.0과 공개 그리퍼(`public-schematic`)로 원본 48회의 명령 596개를 재생했다. 각 실행의 성공·실패 판정이 원장과 48/48 일치했다. 이어서 A 및 E의 명령을 묶어 32회 더 실행했다. [재생 화면](../../docs/keypose-study/replay.html)과 [개별 결과](replay.csv)를 함께 제공한다.

| 비교 | 원래 명령 수 | 묶은 명령 수 | 명령 감소율 | 물리 상태와 판정 일치 |
|---|---:|---:|---:|---:|
| A → A′ | 134 | 86 | 35.8% | 16/16 |
| E → F | 192 | 144 | 25.0% | 16/16 |

C의 270개 명령은 그대로 재생했다. 별도의 [파지 검증](../../docs/keypose-study/index.html)도 개발용 4장면 × 5조건에서 통과했다. 검증 환경은 Windows, Python 3.12, MuJoCo의 기본 렌더러와 로컬 WGL 그래픽 컨텍스트였다. 아래의 표준 설치에서는 MuJoCo 패키지의 그래픽 의존성을 함께 설치한다.

**여기서 모델에 새로 보낸 요청은 0회다.** 에이전트가 중간 관측 없이 같은 묶음을 미리 선택할 수 있는지는 아직 모른다. 새 모델 비교에서는 F와 A′가 각각 어떻게 행동을 묶는지부터 다시 측정해야 한다.

## 토큰 계산 예시

[기존 호출 기록](../../docs/sensing-feedback/executions)에서 각 묶음의 첫 번째 입력만 남긴다. 중간 입력을 빼고, 중간 출력과 추론을 포함한 원래 출력은 모두 유지한다. `python tools/keypose_token_scenario.py`로 [장면별 가정 계산](token-scenario.csv)을 재현한다.

| 조건 | 원래 총 토큰 | 가정에 따른 합계 | 원래 조건 대비 |
|---|---:|---:|---:|
| A → A′ | 1,667,533 | 1,077,819 | −35.36% |
| E → F | 2,110,554 | 1,581,989 | −25.04% |

실제 모델 사용량을 예측하는 통계 모형이나 실측값의 상·하한은 아니다. 새 명령 형식, 계획·추론 길이, 관측의 변경, 재시도는 반영하지 않는다. F가 144번 판단한다고 가정하면 기존 A보다 적게 쓰려면 호출당 평균이 약 11,580토큰 이하여야 한다. 위 계산보다 합계가 85,544토큰 늘면 A와 같아진다.

## 재현 순서

저장소 루트에서 Python 3.11 이상, OpenGL 렌더링이 가능한 환경으로 실행한다. 원 논문은 연구실의 R4 형상을 사용했다. 공개본은 아래 명령으로 개략 형상을 만든다. 연구실의 검증된 STL 6개가 있으면 첫 준비 때 `python tools/prepare_gripper.py --cad-dir 경로`를 사용한다. 서로 다른 형상으로 측정한 조건은 주 비교에서 섞지 않는다.

```sh
python -m pip install -r requirements.txt
python tools/prepare_gripper.py
python tools/run_keypose_study.py
python tools/run_keypose_study.py --mode extension
```

마지막 두 명령은 배정표만 검증하고 모델을 호출하지 않는다.

### 1. 모델 없이 실행기와 센서 확인

```sh
python tools/check_keypose_sequence.py
python tools/check_keypose_summary.py
python tools/check_keypose_study.py
python tools/check_keypose_physics.py --scenes 4
python tools/replay_keypose_study.py
```

- 앞 세 테스트는 패킷·오류 처리, 영수증 집계, 배정표, 실행 중단 후 상태와 재생을 검증한다. 중간에 일부러 도달 불가능한 자세를 요청하는 테스트가 포함된다.
- 네 번째는 원본 개발용 얇은 캔 4장면에서 각 조건을 재생한다. 접근·하강·파지 후의 관절 위치, 속도, 시뮬레이션 시각과 전달된 센서 표본을 비교한다. 결과 화면은 `runs/keypose-check/index.html`이다.
- 마지막은 본실험의 [기존 명령 원장](../../docs/sensing-feedback/executions) 48개를 A·C·E에서 다시 실행한다. AP에는 A의 명령, F에는 E의 명령을 사용한다. 기록상 거부되지 않은 연속 이동을 최대 3개까지 묶고 그 직후의 그리퍼 명령 한 개는 마지막 목표에 붙인다. 별도 센서 요청, 거부 및 종료는 그대로 둔다. 묶음 중간의 관측은 보내지 않는다.
- 재생 중에는 `runs/keypose-check/replay.html`을 열면 된다. [검증 결과 CSV](replay.csv)의 `requests`는 환경에 전달한 명령 수다. `matched`는 A′와 A, F와 E의 최종 qpos·qvel·ctrl 해시, 시각, 판정 및 거부 횟수가 같은지 나타낸다. `outcome`은 고정된 명령의 재생 판정이다. CSV가 이미 있으면 새 파일명으로 `--out runs/keypose-check/replay2.html`을 지정한다.
- 어떤 명령이 거부될지 사전에 아는 재생 검증이므로 이 수치로 새 정책의 성공률, 모델 호출 수 또는 토큰 절감률을 추정하지 않는다. 실시간 실행기는 과거 명령 원장과 재생 결과를 읽지 않는다.

### 2. 다섯 조건을 같은 환경에서 측정

`codex` CLI가 PATH에 있어야 하며 원 연구와 같은 ChatGPT 로그인, 모델 접근 권한이 필요하다. **아래의 `--live`는 구독 사용량을 소모한다.** 한 가지 모드를 고른다.

```sh
python tools/run_keypose_study.py --live
python tools/summarize_keypose_study.py
python tools/keypose_results.py --live-root runs/keypose-study
```

[전체 일정](assignments.csv)은 얇은 캔 6장면, 시험지 6장면, 스포이드와 따뜻한 통 각 2장면에 5조건씩 총 80회다. [기존 배정표](../2026-12-05/assignments.csv)의 시드, 배치, 회차와 A·C·E의 상대 순서를 보존한다. AP와 F의 삽입 위치를 순환시키고, 과제 안에서 어느 쪽을 먼저 실행할지 번갈아 배정한다. 결과 폴더는 `runs/keypose-study/`다.

기존 48회와 [추가 32회](extension.csv)만 탐색적으로 비교하려면 다음을 사용한다.

```sh
python tools/run_keypose_study.py --mode extension --live
python tools/summarize_keypose_study.py --mode extension
python tools/keypose_results.py --live-root runs/keypose-extension
```

이 모드는 `runs/keypose-extension/`에 저장하고 [과거 원장](../2026-12-05/subscription-study/episodes.csv)의 A·C·E를 `historical-2026-12-05`로 명시한다. 과거와 현재의 모델 버전, 캐시, 시간대, 로봇 형상 차이가 섞일 수 있다.

두 모드 모두 원본 `Astra`, `simulate`, `episode_key`를 호출한다. 모델은 GPT-6.2 Astra, 추론 강도 xhigh, 이력 5회, 채널별 최근 표본, 원본 이미지, 희소 촉각 인코딩을 사용한다. 판단 상한은 시험지 72회, 나머지 30회다. 모델 응답을 기다리는 동안 물리 시계는 멈춘다. 기본 동시 실행 수는 2이며 `--workers 1`로 순차 실행할 수 있다. 같은 명령으로 재개하면 완료된 실행을 건너뛴다. 일부만 기록된 실행, 통신 장애, 설정과 코드가 다른 기록이 있으면 원장을 보호하기 위해 중단한다.

### 3. 결과 해석

`python tools/keypose_results.py`는 [전체 집계](results.csv), [과제별 집계](by-task.csv), [결과 화면](../../docs/keypose-study/results.html)을 기존 48회 원장과 재생 기록으로 다시 만든다. 위의 `--live-root`를 지정하면 세 파일을 선택한 실측 집계로 갱신한다. 원래 명령 재생 결과와 새 모델 측정치를 구분한다.

결과 폴더에서 `keypose-episodes.csv`는 각 실행, `keypose-pairs.csv`는 같은 장면의 조건별 차이, `keypose-summary.csv`는 과제별 및 전체 합계를 보여준다.

- F − A′로 같은 다중 동작 환경에서 선택 관측의 효과를 확인한다. F − E와 A′ − A는 각각 선택 관측과 전체 관측에서 다중 동작의 효과를 비교한다. F − A는 제안 방식과 원래 기준선의 차이다.
- 실패를 포함한 총 토큰은 모든 호출의 입력과 출력을 더한다. 캐시 입력과 추론 출력은 다시 더하지 않는다. 사용량 영수증이 누락된 경우 불완전한 비교표를 생성하지 않는다. 환산 비용은 원본 단가표를 사용하며 실제 구독 결제액과 구분한다.
- 성공 수, 성공당 총 토큰, 성공당 환산 비용을 함께 확인한다. 16개 장면만으로 성공률 유지가 입증되지는 않는다.

## 명령 예시

`python environment/skillbook.py --condition F --seed 2026156000 --sample can --visibility thermal_only --spacing open`을 실행하고 한 줄에 JSON 하나를 보낸다. 다음은 문법 예시다. 실제 좌표는 관측으로 결정한다.

```json
{"skill":"execute_sequence","keyposes":[{"xyz_m":[0.19,0.046,0.076],"tilt_deg":-16},{"xyz_m":[0.19,0.046,0.024],"tilt_deg":-6,"gap_mm":26}],"observe_after":["feel_contact","sense_heat"]}
```

AP에는 `observe_after`를 넣지 않는다. 목표마다 이동 후 그리퍼를 조절하며 그리퍼만 지정해도 된다. 전체 입력 형식은 첫 동작 전에 검증한다. 도중에 역기구학 해가 없으면 앞서 성공한 동작은 유지하고 실패한 지점에서 멈춘다. 새 관측이 없는 오류 시 AP는 기존 표본을 원래 시각과 함께 유지하고 F는 빈 센서 묶음을 돌려준다. `sequence`에 완료한 자세와 기본 동작 수, 실패 위치를 기록한다.
