# humanoid-behavior

휴머노이드 로봇의 **행동 관리자**다. 로봇 온보드에서 도는 상태 머신으로, LLM의 작업(예: `go_to`, `express`)을 받아 언제, 어떻게, 해도 되는지를 정하고 조이스틱 형식 명령으로 바꿔 컨트롤러에 보낸다.

> 🚧 상태 머신 코드는 4단계(로봇 상태와 안전 검사)에서 시작한다. 그 전에는 humanoid-llm-gateway가 명령을 조이스틱 형식으로 바꿔 컨트롤러에 바로 보낸다. 지금 있는 코드는 말하기 프로그램 하나다.

## 맡는 일

- 상태 머신, 작업 이벤트와 출처 규칙
- 회피 정책 실행, 표현 궤적 생성기와 동작 라이브러리 재생
- 장애 처리와 연결 끊김 처리
- 자동 충전 흐름
- 대화 진행 중 행동 관리자가 맡는 부분 (대화 상대 유지, 자동 동작)

## 맡지 않는 일

- 정책 실행, 정책 전환 실행, 명령 중재(조이스틱 우선): humanoid-controller
- 위치 추정, 장애물 지도, 물체·얼굴 인식: 인식 계층
- 도구 제공과 LLM 명령의 형식·범위 검사: humanoid-llm-gateway

## 말하기 프로그램 (`humanoid-speech`)

로봇의 스피커로 말한다. 말 메시지(`humanoid/speech`)를 받아 로봇 안에서 소리로 만들어 낸다. 로봇을 움직이지 않는다.

| 항목 | 내용 |
|---|---|
| 도는 곳 | 스피커가 있는 곳. 시뮬레이션 PC 또는 로봇의 온보드 컴퓨터 |
| 받는 것 | 게이트웨이가 검사를 마친 문장 (글) |
| 순서 | 한 번에 한 문장. 새 문장은 앞 문장이 끝난 뒤 말한다 |
| 언어 | 한 문장에 하나. 한글이 있으면 한국어, 없으면 영어 |
| 목소리 | `config/speech.yaml` (목소리 번호, 빠르기, 기계음 높이와 섞는 비율) |
| 소리 내기 | Windows는 시스템 재생, Linux는 `aplay` |

설치:

```
python -m venv .venv
.venv/bin/pip install -e ../humanoid-interfaces -e .
```

모델 파일은 저장소에 없다. sherpa-onnx 배포 페이지(`k2-fsa/sherpa-onnx`, `tts-models`)에서 `sherpa-onnx-supertonic-3-tts-int8-2026-05-11.tar.bz2`(약 129 MB)를 받아 풀고, 그 폴더를 `model/`에 두거나 `--model_dir`로 알려 준다.

실행:

```
.venv/bin/humanoid-speech --test "안녕하세요. 저는 아티입니다."
.venv/bin/humanoid-speech --connect tcp/127.0.0.1:7447
```

- `--test`는 연결 없이 한 문장만 말하고 끝난다.
- `--connect`는 로봇 연결 주소다. 시뮬레이션에서는 시뮬레이션 로봇(`humanoid-sim-robot`)이 여는 주소다.
- `--wav_dir <폴더>`를 주면 소리를 내지 않고 파일로만 남긴다.
- 시험: `pytest`. 모델까지 시험하려면 `HUMANOID_SPEECH_MODEL`에 모델 폴더를 준다.

### 합성 시간과 메모리 재기 (`tools/speech_bench.py`)

온보드 컴퓨터에서 말하기가 얼마나 걸리고 메모리를 얼마나 쓰는지 잰다. 소리를 내지 않고, 아무것도 보내지 않는다.

```
.venv/bin/python tools/speech_bench.py --threads 1,2,4 --out speech_bench.json
```

| 출력 | 뜻 |
|---|---|
| `synth_s` | 한 문장을 만드는 시간 (여러 번 중 가장 빠른 것) |
| `audio_s` | 만들어진 소리의 길이 |
| `ratio` | `synth_s / audio_s`. 1보다 작으면 밀리지 않고 말한다 |
| `first sentence` | 켠 뒤 첫 문장에 걸리는 시간 |
| `peak memory` | 이 프로그램이 쓴 최대 메모리 |

- 문장은 `tools/speech_bench_sentences.txt`에 있다 (한국어 6, 영어 6). `--sentences`로 바꾼다.
- `--threads`에 여러 값을 주면 값마다 새로 실행해 따로 잰다. 말하기 프로그램은 4를 쓴다.
- `--loop <초>`는 표를 낸 뒤 그 시간 동안 계속 합성한다. 컨트롤러 주기 시험(humanoid-controller `loop_jitter`)의 부하로 쓴다.
- `--wav_dir <폴더>`를 주면 소리 파일을 남긴다.
- 통과 기준은 아직 없다. 먼저 재서 기준값으로 삼는다.

## 연결

- 다른 구성 요소와는 `humanoid-interfaces`의 메시지로만 주고받는다.
- 로봇에 묶이지 않는다. 로봇마다 다른 값은 로봇별 설정 파일에서 읽는다.
- 시뮬레이터와 실제 로봇은 주소만 바꿔 오간다.

설계 문서는 [humanoid-ws](https://github.com/SeonilChoi/humanoid-ws)의 `docs/system-architecture.md`(6~10장)와 `docs/interfaces.md`(I2, I3, I5, I6, I8)에 있다.
