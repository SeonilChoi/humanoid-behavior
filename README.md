# humanoid-behavior

휴머노이드 로봇의 **행동 관리자**다. 로봇 온보드에서 도는 상태 머신으로, Claude의 작업(예: `go_to`, `express`)을 받아 언제, 어떻게, 해도 되는지를 정하고 조이스틱 형식 명령으로 바꿔 컨트롤러에 보낸다.

> 🚧 코드는 4단계(로봇 상태와 안전 검사)에서 시작한다. 그 전에는 humanoid-llm-gateway가 명령을 조이스틱 형식으로 바꿔 컨트롤러에 바로 보낸다.

## 맡는 일

- 상태 머신, 작업 이벤트와 출처 규칙
- 회피 정책 실행, 표현 궤적 생성기와 동작 라이브러리 재생
- 장애 처리와 연결 끊김 처리
- 자동 충전 흐름
- 대화 진행 중 행동 관리자가 맡는 부분 (대화 상대 유지, 자동 동작)

## 맡지 않는 일

- 정책 실행, 정책 전환 실행, 명령 중재(조이스틱 우선): humanoid-controller
- 위치 추정, 장애물 지도, 물체·얼굴 인식: 인식 계층
- 도구 제공과 Claude 명령의 형식·범위 검사: humanoid-llm-gateway

## 연결

- 다른 구성 요소와는 `humanoid-interfaces`의 메시지로만 주고받는다.
- 로봇에 묶이지 않는다. 로봇마다 다른 값은 로봇별 설정 파일에서 읽는다.
- 시뮬레이터와 실제 로봇은 주소만 바꿔 오간다.

설계 문서는 [humanoid-ws](https://github.com/SeonilChoi/humanoid-ws)의 `docs/system-architecture.md`(6~10장)와 `docs/interfaces.md`(I2, I3, I5, I6, I8)에 있다.
