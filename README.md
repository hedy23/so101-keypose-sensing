# Sensor Skillbook

*When a Robot Needs to Sense — Input Cost, Timing, and Encoding* · SO-ARM101 / MuJoCo

**로봇이 조작할 때, 어떤 센서 데이터를 언제 받아야 할까?**

Sensor Skillbook은 로봇의 조작 명령과 센서 요청을 연결한다. A는 센서 7종을 자동으로 받고, C는 필요한 센서를 따로 요청하고, E는 동작이 끝날 때 받을 센서를 미리 고를 수 있다. A′와 F는 각각 A와 E의 관측 방식을 유지하면서 한 번에 최대 세 목표 자세를 계획할 수 있다.

새 실험은 **GPT-6.3 Astra** 모델과 xhigh 추론 강도를 기본으로 사용한다. 아래 영상과 표는 GPT-6.2 Astra로 측정한 80회 기록이다. [실행 설정과 재현 방법](experiments/keypose-study/README.ko.md)

[통합 프로젝트 페이지](https://hedy23.github.io/so101-keypose-sensing/) · [80개 로봇 실행 영상과 모델 입력](https://hedy23.github.io/so101-keypose-sensing/#astra-runs) · [다섯 조건 실측표](https://hedy23.github.io/so101-keypose-sensing/keypose-study/results.html) · [센서 실험실](https://hedy23.github.io/so101-keypose-sensing/#field-study) · [원본 페이지](https://jhyeong687.github.io/so101-sensing-cost/) · [원 논문 PDF](https://jhyeong687.github.io/so101-sensing-cost/sensing-feedback/When-a-Robot-Needs-to-Sense.pdf)

**공동 제1저자**　Jinhyeong Lee · Dowon Kim · Sia Park · Seunghyeon Park · Donggeun Choi (동등 기여)

**2026-12-24 후속 실험**　[다섯 조건 실측표](#같은-16개-장면에서-동작을-묶으면-어떻게-달라질까) · [신규 325회 호출 기록](experiments/keypose-study/calls.csv) · [결과 해석 및 재현](experiments/keypose-study/README.ko.md) · [통합 페이지 소스](docs/index.html)

[F의 네 번째 호출 보기](https://hedy23.github.io/so101-keypose-sensing/?case=2026156003-F&call=4#astra-runs)에서 모델은 목표 자세 두 개를 한 번에 지시하고, 동작 후 손목 카메라와 양손 촉각만 요청했다. 같은 장면에서 **A·C·E·A′·F** 버튼을 바꾸면 영상과 모델 입력, 명령, 사용 토큰을 비교할 수 있다.

## E와 F는 언제 다시 판단할까?

E와 F는 모두 동작을 마친 뒤 받을 센서를 선택할 수 있다. **E는 동작마다 모델이 다시 판단한다. F는 다음 관측이 필요할 때까지 최대 세 목표 자세를 한 번에 지시할 수 있다.** 아래는 그리퍼를 벌린 뒤 캔 쪽으로 이동하는 두 동작을 같은 순서로 지시한다고 가정한 예다.

```mermaid
flowchart TD
    S["그리퍼를 벌린 뒤 캔 쪽으로 이동"] --> E1["E · 모델 판단 ①<br/>그리퍼 벌리기 지시"]
    S --> F1["F · 모델 판단 ①<br/>벌리기와 이동을 함께 지시"]
    E1 --> E2["그리퍼를 벌리고 상태 반환"]
    E2 --> E3["E · 모델 판단 ②<br/>이동할 위치 결정"]
    E3 --> E4["이동 후 선택한 센서 전달"]
    F1 --> F2["그리퍼 벌리기"]
    F2 -->|"모델 재호출 없이"| F3["이동 후 선택한 센서 전달"]
    E4 --> N["결과를 보고 다음 행동 판단"]
    F3 --> N
    style E3 fill:#ffe6af,color:#382600,stroke:#b27400
    style F1 fill:#ccf2dd,color:#133d27,stroke:#298252
```

[SOLVE §3.2](https://arxiv.org/html/2611.34750v1)에서 여러 목표 자세를 순서대로 실행한 뒤 결과를 보고 다시 계획하는 방식을 가져왔다. SOLVE는 최대 다섯 자세를 지정한다. 여기서는 SO-ARM101의 5축 제어에 맞춰 상한을 세 개로 두고 E의 선택 관측을 유지했다. F도 도중에 접촉을 확인해야 한다면 한 동작만 지시할 수 있다.

**실제 영상에서 비교하기**　따뜻한 통을 들어 옮기는 장면(`2026156201`)에서 E는 [7번째 호출로 들어 올린 뒤](https://hedy23.github.io/so101-keypose-sensing/?case=2026156201-E&call=7#astra-runs) 센서를 확인하고 [8번째 호출로 옆으로 옮겼다](https://hedy23.github.io/so101-keypose-sensing/?case=2026156201-E&call=8#astra-runs). F는 [9번째 호출에서 두 동작을 함께 지시했다](https://hedy23.github.io/so101-keypose-sensing/?case=2026156201-F&call=9#astra-runs). 이 구간은 F가 한 번 덜 호출했지만 장면 전체에서는 E가 11회, F가 12회였다.

[두 방식의 흐름도와 영상](https://hedy23.github.io/so101-keypose-sensing/#ef-flow) · [F의 관측·실행·오류 처리 과정](experiments/keypose-study/README.ko.md#f의-판단과-실행-흐름) · [연속 동작 코드](environment/keypose_sequence.py)

## 16개 장면에서 다섯 조건 비교

[![A·C·E·A′·F의 장면별 모델 호출 수와 API 단가 환산액](docs/sensing-feedback/keypose-comparison.svg)](https://hedy23.github.io/so101-keypose-sensing/#paired-scenes)

[그래프에서 한 장면 고르기](https://hedy23.github.io/so101-keypose-sensing/#paired-scenes) · [가열 시험지 다섯 영상 동시 재생](https://hedy23.github.io/so101-keypose-sensing/#timing-film) · [다섯 조건의 센서 입력 횟수](https://hedy23.github.io/so101-keypose-sensing/#channel-totals)

따뜻한 통을 옮긴 F의 [장면 1/2](https://hedy23.github.io/so101-keypose-sensing/?case=2026156200-F#astra-runs)는 두 통에 회색 패치가 붙어 있어 열화상을 별도로 두 번 요청했다. [장면 2/2](https://hedy23.github.io/so101-keypose-sensing/?case=2026156201-F#astra-runs)는 따뜻한 통에 주황색 패치가 붙어 있었고 열화상 없이 실행했다. 두 장면 모두 성공했다. 모델 호출은 16회에서 12회로 줄었고 총 토큰은 166,373개에서 127,350개로 23.46% 줄었다. 통의 간격과 위치도 달라 표시의 효과만 분리할 수는 없다.

[따뜻한 통 1/2의 첫 번째 판단](https://hedy23.github.io/so101-keypose-sensing/?case=2026156200-F&call=1#astra-runs)에서 시작해 호출 번호를 누르면 해당 시점으로 이동한다. 영상은 연구자 시점이고, ‘Astra가 받은 입력’에서 모델이 볼 수 있었던 센서를 확인한다. 초록색은 이번 판단에 새로 전달한 표본, 파란색은 이전 표본이다. [열화상 요청](https://hedy23.github.io/so101-keypose-sensing/?case=2026156200-F&call=2#astra-runs)과 [연속 동작 중단](https://hedy23.github.io/so101-keypose-sensing/?case=2026156200-F&call=14#astra-runs)을 차례로 누르면 관측 요청과 실제 동작의 차이를 볼 수 있다.

### 기존 실험과 후속 실험

네 과제의 같은 16개 장면에서 A·C·E·A′·F를 비교했다. A′는 16회, 나머지 조건은 각각 15회 성공했다. 실패한 실행도 포함해 총 환산액을 성공 횟수로 나누면 F가 성공 한 건당 $0.596으로 가장 낮았다. [기존 실험 설계](experiments/2026-12-05/README.ko.md) · [80회 실행 원장](experiments/keypose-study/keypose-episodes.csv)

## 같은 16개 장면에서 동작을 묶으면 어떻게 달라질까?

한 번의 판단으로 최대 세 목표 자세를 정할 수 있도록 두 조건을 추가했다. **A′**는 동작 묶음을 마치면 전체 센서를 받고, **F**는 그때 요청한 센서만 받는다. 원본의 네 과제와 성공 판정 기준은 유지했다.

2026년 12월 24일, GPT-6.2 Astra(xhigh)가 MuJoCo 센서 입력을 보고 A′·F 각 16회를 직접 수행했다. A·C·E는 기존 48회의 사용량과 판정을 유지했다. 기존 실험은 연구실 R4 그리퍼, 후속 실험은 공개 근사 형상을 사용했다. 두 실험은 실행 시기와 로봇의 외형이 달라 비교 결과를 해석할 때 주의가 필요하다.

| 관측 방식 | 성공 | 모델 호출 | 평균 토큰/호출 | 실측 총 토큰 | A 대비 | 성공당 환산액 |
|---|---:|---:|---:|---:|---:|---:|
| A · 전체 전달 | 15/16 (93.75%) | 134 | 12,444 | **1,667,533** | 기준 | $0.638 |
| C · 별도 요청 | 15/16 (93.75%) | 270 | 10,499 | 2,834,714 | +69.99% | $0.930 |
| E · 동작 직후 요청 | 15/16 (93.75%) | 192 | 10,992 | 2,110,554 | +26.57% | $0.876 |
| A′ · 연속 동작 후 전체 전달 | **16/16 (100%)** | 146 | 12,050 | 1,759,275 | +5.50% | $0.610 |
| F · 연속 동작 후 선택 관측 | 15/16 (93.75%) | 179 | 10,440 | 1,868,740 | +12.07% | **$0.596** |

**선택 관측은 전체 토큰을 줄였을까?** F는 기존 E보다 241,814토큰(11.46%) 적게 썼고, A보다 201,207토큰(12.07%) 많이 썼다. 같은 후속 실험에서 F는 A′보다 호출당 평균 토큰이 13.36% 적었지만 모델 호출이 33회 더 필요해 총 토큰은 6.22% 늘었다.

**총 토큰과 비용은 어떻게 달랐을까?** 총 토큰은 모든 호출의 입력과 출력을 더한 값이다. 캐시 입력도 포함한다. F의 캐시 입력 비율은 55.07%로 A의 40.84%보다 높았다. 기존 API 단가를 적용했을 때 F의 성공당 환산액은 A보다 6.52% 낮았다. 실제 사용은 ChatGPT 구독을 통해 이루어졌다.

**기존 명령을 묶어 재생한 별도 검증**에서는 A의 환경 명령이 134개에서 86개로, E는 192개에서 144개로 줄었다. 기존 행동을 미리 알고 묶은 수치다. 모델이 직접 계획한 후속 실험의 실제 호출 수는 A′ 146회, F 179회였다. [재생 검증](experiments/keypose-study/replay.csv) · [실측 전 가정 계산](experiments/keypose-study/README.ko.md#토큰-계산-예시)

[전체 집계](experiments/keypose-study/results.csv) · [과제별 집계](experiments/keypose-study/by-task.csv) · [장면별 80회 기록](experiments/keypose-study/keypose-episodes.csv) · [조건별 증감률](experiments/keypose-study/comparisons.csv) · [연속 동작 사용 횟수](experiments/keypose-study/sequences.csv)

저장소를 내려받아 [결과 화면](docs/keypose-study/results.html) 또는 [A′·F의 호출별 동작](docs/keypose-study/actions.html)을 브라우저에서 열면 된다. 재생 화면에서 과제와 시드를 고른 뒤 A′와 F를 전환하면 명령, 동작 직후 화면, 사용 토큰을 확인할 수 있다. [원본 저장소](https://github.com/jhyeong687/so101-sensing-cost/tree/886d501dd85953917dff911a8caff4893dd3cbd2)의 논문과 영상은 기존 세 조건을 다룬다.

## 네 장면 파일럿

네 과제에서 같은 장면을 전체 센서와 선택 관측으로 한 번씩 실행했다. 두 조건 모두 4/4회 성공했다. 선택 관측에서 한 판단의 평균 환산비는 20.6% 낮았고, 종료까지의 호출은 41회에서 71회로 늘었다. 네 작업의 합산 비용은 $3.6604에서 $5.0299로 37.4% 올랐다. 구독 세션의 토큰 사용량을 공개 API 단가로 환산한 값이다. 과제당 한 장면이므로 성공률 유지 여부와 다른 장면에서의 비용 차이는 후속 실험에서 검증한다.

[초기 파일럿 PDF](https://jhyeong687.github.io/so101-sensing-cost/research/manuscript.pdf) · [그림과 한국어 결과 해설](https://jhyeong687.github.io/so101-sensing-cost/research/#results) · [8회 실행 영상과 대기 시간](https://jhyeong687.github.io/so101-sensing-cost/research/#films) · [심투리얼 계획](https://jhyeong687.github.io/so101-sensing-cost/research/#sim-to-real) · [논문과 그림 소스](paper/README.md)

초기 파일럿에서 과제 버튼을 누르면 해당 실행의 1080p·50 fps 작업 카메라가 재생된다. 영상 옆에는 Astra가 그 호출에서 받은 센서 표본과 촬영 시각, 로봇 상태, 선택한 명령, 실행 결과가 바뀐다. [얇은 캔의 16번째 판단](https://jhyeong687.github.io/so101-sensing-cost/?task=can_transfer&condition=C&call=16#top)에는 7.85초 왼쪽 RGB와 5.75초 열화상이 들어갔다. 연구자용 접촉 지도와 전체 마이크 기록도 같은 시뮬레이션 시각에서 확인할 수 있다. 8편의 고해상도 작업 카메라는 보관한 명령을 다시 실행해 만들었다. [영상 생성 코드](tools/render_study_camera.py) · [프롬프트·첨부 검증 코드](tools/publish_call_inputs.py)

![작업대의 SO-ARM101, 외부 열화상 스탠드와 마이크](docs/media/robot.webp)

## 현재 공개된 것

새 장면, 5축 엔드이펙터 IK, 이동·그리퍼 명령과 센서 데이터 요청을 받는 인터페이스, 완료 판정기, 실제 CAD에서 렌더한 그리퍼, 센서 시운전 기록을 제공한다. 페이지에서는 동일 시점의 RGB·깊이·촉각·열화상·소리를 함께 재생하고 원본을 받을 수 있다. 공개 기록은 MuJoCo 계측이다. 공개된 네 과제에서는 GPT-6.2 Astra xhigh의 판단을 실행했으며, 입력·응답·물리 판정과 구독 영수증의 API 단가 환산을 기록한다. [과제별 실험 원자료와 재현](experiments/2026-12-02/README.md)

| 자료 | 내용 |
|---|---|
| [연구 프로토콜](protocol/STUDY.ko.md) | 같은 지시에서 분기하는 네 장면, 네 전송 방식, 기억·시점 선택 보조 비교, 실패 포함 비용, 성공률 비열등성 |
| [어떤 센서를 언제, 얼마나 자세히 볼 것인가](protocol/EXPERIMENT-PLAN.ko.md) | 가열 순간을 고르는 시험지 과제, 촉각 시점 선택, 관측 상세도와 기억 비교, 표본·비용 판정. [34 °C 관측 그래프](https://jhyeong687.github.io/so101-sensing-cost/research/#timed-sensing) |
| [온도로 분기하는 시험지와 스포이드](protocol/LAB-TASKS.ko.md) | 같은 지시의 온도 도달·미도달, 접촉과 결과 확인, MuJoCo 예시 실행 |
| [장비 선택과 실물 전환](protocol/HARDWARE.ko.md) | 센서 부품, 설치 좌표·시야, 음향과 열화상의 물리 가정, 실물 교정 절차 |
| [PaXini GEN3 실물 자료 대조](protocol/PAXINI.ko.md) | 고속보드 자동 푸시, 77점 축 부호와 단위, 제조사 프로그램과 Windows 시연 |
| [그리퍼](environment/GRIPPER.md) | 사선 턱·센서 창·톱니 랙, 개구 폭, 공개 형상과 정밀 CAD 프로필 |
| [계측 원본](docs/media/trace.json) | 가상 센서 시계열, 시간·단위·표시 범위. [원시 배열](docs/media/bench-raw.npz) · [48 kHz PCM](docs/media/bench.wav) |
| [실물 캡처 도구](environment/CAPTURE.md) | MLX90640 프레임과 명시적으로 선택한 UMIK-1의 PCM, 장치 시각·호스트 시각 저장 |
| [개발 검증 기록](protocol/VALIDATION.ko.md) | 장면·행동·평가·비용 계산·센서 데이터에 대한 통과 조건과 측정 범위 |

## MuJoCo와 PaXini를 한 창에서 보기

[작업별 센서 계측](https://jhyeong687.github.io/so101-sensing-cost/#materials)에서 캔 파지, 바이알, 시험지 두 조건, 스포이드 분주, 따뜻한 통 이송을 고른다. 50 fps 카메라, 100 Hz 손끝 힘, 4 Hz 열영상, 48 kHz 합성 소리를 같은 시각에 조회한다. 강한 그립에서 캔 벽에 남은 변형과 국소 발열 추정치를 보여준다. 연구자는 모든 채널을 보고 에이전트는 선택한 스킬의 결과를 받는다. 같은 스킬북에서 `--sample can` 또는 `--sample vial`로 시료를 바꾼다. [시료 구조·물리 가정·시운전 결과](protocol/MATERIALS.ko.md)

[그리퍼 촉각 모니터](https://jhyeong687.github.io/so101-sensing-cost/bench.html)에서 카메라를 바꾸거나 양쪽 패드의 힘 벡터와 MuJoCo 접촉점을 대조할 수 있다. 시연은 50 fps 카메라와 100 Hz 촉각을 같은 시계로 재생한다. 로컬에서는 **Open Workbench.command**로 같은 뷰어를 열고 `--monitor`로 실험 중 점별 힘을 기록한다. 제조사 소프트웨어는 심투리얼 대조용으로 보관했다. [실험 창과 재현 절차](protocol/WORKBENCH.ko.md) · [공간·힘·시각 검증](docs/media/monitor/audit.json) · [따뜻한 통 이송 점검 영상](docs/media/warm/transport.mp4)

프로젝트 첫 화면에서 **34 °C 조건부 시험지**, **스포이드로 종이에 한 방울 놓기**, **15초 금속 캔 파지**를 고른다. 온도 조건에는 같은 지시를 준 도달·미도달 기록이 있다. 전체 동기화 기록에서는 캔 파지의 카메라·양손 촉각·열·소리를 함께 본다. [작업 시연](https://jhyeong687.github.io/so101-sensing-cost/#demos) · [전체 동기화 기록](https://jhyeong687.github.io/so101-sensing-cost/#all-sensors)

## 실행

Python 3.11과 MuJoCo 3.17.0에서 점검했다. 카메라 렌더링에는 OpenGL 컨텍스트가 필요하다. 아래는 저장소 루트에서 실행한다.

```sh
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python tools/prepare_gripper.py
python environment/bench_capture.py --out runs/commissioning
python environment/skillbook.py --condition C --seed 2026120101 --visibility thermal_only --spacing close
```

마지막 명령은 **스킬북**을 연다. 입력은 한 줄에 JSON 하나다. Astra 또는 사람이 목표와 명령 목록을 받고, 한 턴에 조작 명령이나 센서 데이터 요청을 보낸다. `sense_heat`는 가상 MLX90640의 열영상을 읽고, `feel_contact`는 두 패드의 77점 힘을 한 쌍으로 읽는다. `move`와 `set_grip`은 실행 상태를 반환한다. 선택형 조건에서는 별도 관측 스킬을 골라야 다음 센서 결과가 온다. 같은 장면에서 받은 첫 관측에 따라 다음 선택이 달라진다.

```jsonl
{"skill":"sense_heat"}
{"skill":"feel_contact"}
```

스킬은 `look_left`, `look_right`, `look_wrist`, `measure_depth`, `sense_heat`, `feel_contact`, `listen`, `move`, `set_grip`, `finish`, `give_up`이다. 위치는 m, 기울기·롤은 deg, 간격은 mm다. 이동 요청 예시는 `{"skill":"move","xyz_m":[0.19,0.046,0.08],"tilt_deg":-15}`다. 완료 선언 시 시뮬레이터가 독립적으로 판정하고 세션을 닫는다.

`--condition A`는 매 비종료 판단에 가용 센서 전체를, B는 처음 `select_kit`에서 지정한 조합을 반환한다. C는 선택한 감각만, D는 같은 인터페이스에 Astra가 보존할 `valid_facts` 목록을 추가한다. `runs/` 아래에 받은 입력과 결과를 줄 단위로 보관한다. 이 기본 세팅은 로컬 실행기가 요청한 이미지 파일 경로와 수치를 반환하는 단계다. 유료 API를 연결할 때는 해당 픽셀·교정 정보·약정한 과거 맥락을 전송하고 모델 배포 ID와 실제 사용량을 별도 기록한다. [스킬북 구현](environment/skillbook.py) · [단일 동작과 복합 호출을 점검하는 저수준 콘솔](environment/pilot_console.py)

추가 조건은 `--condition AP`(A′) 또는 `--condition F`로 선택한다. `execute_sequence`로 최대 세 목표 자세를 지정할 수 있다. `python tools/run_keypose_study.py`로 모델을 호출하지 않고 80회 배정을 확인한다.

공개 클론은 준비 명령으로 독립 제작한 개략 그리퍼를 생성한다. 원 연구실에서는 해시가 일치하는 R4 정밀 CAD를 사용했다. 여섯 STL은 로컬에 보관하고 공개 페이지에 해당 조립 상태의 렌더를 실었다. 두 시각 프로필의 RGB는 다르므로 다섯 조건을 새로 비교할 때는 모두 같은 프로필로 구동한다.

로컬 페이지는 `python -m http.server 8000 --directory docs`로 열 수 있다. 장면·조명·메시 재질과 센서 모델의 변경은 Git으로 추적하며, 4.5초 점검 기록을 갱신할 때는 시계열과 렌더를 함께 갱신한다.
