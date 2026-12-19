# Ralph Loop Verified

[English](README.md) · [스킬 지침](SKILL.md) · [검증 코드](tests/test_loop.py) · [라이선스](LICENSE)

Windows의 **OpenAI Codex와 Claude Code**에서 같은 방식으로 작업 결과를 검사하는 스킬입니다. 에이전트가 통과한 검사 항목을 기록합니다. 응답을 종료할 때 미통과 항목이 남아 있으면 종료 훅이 같은 세션에 재시도를 요청합니다.

```text
명시적 요청 → 검사 항목 정의 → 실행 → 결과 기록 → 종료 시도
                               ↑                     │
                               └─ 미통과 항목 재시도 ─┤
                                                     └─ 통과 또는 중단
```

**verified의 의미**는 마지막 회차에 모든 검사가 통과로 기록됐다는 것입니다. 훅은 기록을 신뢰합니다. 시험을 실제로 실행했는지, 배포가 성공했는지는 별도로 확인해야 합니다. 미완료 상태에서도 반복이 끝날 수 있습니다.

## Windows 설치

Python 3.12, Git, 명령형 훅을 지원하는 로컬 클라이언트를 사용합니다. 아래 예시는 PowerShell 기준입니다. 먼저 [스크립트](scripts)와 [Claude Code 플러그인 설정](.claude-plugin/plugin.json)을 검토하세요. 신뢰할 수 있는 프로젝트에서 사용하고 스킬은 작업 대상 폴더 밖에 설치하세요.

```powershell
$skill = "$HOME/.codex/skills/ralph-loop"
git clone https://github.com/papas-j1/ralph-loop-verified.git $skill
```

대상 폴더가 이미 있다면 내용을 먼저 확인하세요. 시험용으로 다른 경로를 선택한 경우 아래 예시도 그에 맞게 변경합니다. 각 도구에서 훅을 별도로 연결해야 합니다.

### Claude Code

실행 경로의 `python.exe`가 의도한 Python인지 확인합니다. 작업할 프로젝트 폴더에서 다음 명령으로 해당 세션에만 플러그인을 불러옵니다.

```powershell
claude --plugin-dir "$HOME/.codex/skills/ralph-loop"
```

`codex-ralph` 플러그인과 훅이 로드됐는지 확인한 다음 Claude Code에서 아래 플러그인 스킬을 호출합니다. 자동 완성 목록에 다른 항목이 강조되면 이름을 다시 확인하세요.

```text
/codex-ralph:ralph-loop 실패하는 파서 시험을 수정하세요. 파서 시험과 전체 시험을 검증하고 6회 이내로 제한하세요. 게시와 배포는 제외합니다.
```

`CLAUDE_CODE_SESSION_ID`와 제공된 `prompt_id`로 요청을 구분합니다. Stop 훅은 `additionalContext`로 재시도를 요청합니다. jq와 완료 문구는 필요하지 않습니다. 같은 세션에서 다른 Ralph 반복 기능을 동시에 활성화하지 마세요. [Claude Code 훅 공식 문서](https://code.claude.com/docs/en/hooks#stop)

### Codex

1. [훅 설정 예시](examples/codex-hooks.json)의 각 명령에서 Python 실행 파일과 설치한 스크립트 경로를 신뢰할 수 있는 실제 절대 경로로 바꿉니다. 마지막 `hook` 인자는 유지합니다.
2. 사용자 훅 파일에 `Stop`, `Interrupt`, `SessionStart` 항목을 병합합니다. 기본 경로는 `$HOME/.codex/hooks.json`입니다. 기존 항목을 유지하고 중복 등록을 피합니다.
3. 새 세션을 열고 [Codex 훅 공식 문서](https://developers.openai.com/codex/hooks/)에 따라 등록된 정의를 검토하고 신뢰 여부를 결정합니다. 스킬 이름에 접두어가 붙어 있으면 목록에서 설치한 Ralph Loop 항목을 선택합니다.

```text
$ralph-loop 실패하는 파서 시험을 수정하세요. 파서 시험과 전체 시험을 검증하고 6회 이내로 제한하세요. 게시와 배포는 제외합니다.
```

Codex는 `CODEX_THREAD_ID` 또는 `CODEX_SESSION_ID`로 세션을 판별합니다. Stop 입력에는 `turn_id`가 필요합니다. 스킬 설치만으로는 종료 차단이 활성화되지 않습니다.

## 반복 한도와 취소

| 조건 | 동작 |
| --- | --- |
| 일치하는 활성화 기록 없음 | 종료 허용 |
| 미통과 항목이 있고 잔여 한도가 있음 | 같은 세션에 재시도 요청 |
| 모든 항목이 통과로 기록됨 | verified로 종료 |
| 동일한 미통과 항목 집합이 3회 연속 나타남 | stalled로 중단 |
| 검사 회차 또는 종료 시도 한도 도달 | exhausted로 중단. 기본 20회, 최대 50회 |
| 취소, 외부 차단, 만료, 기록 손상 또는 검사 기준 변경 | 성공으로 간주하지 않고 종료 허용 |

한 번의 활성화는 최대 4시간 유효합니다. 검사 회차와 종료 시도는 별도로 계산합니다. 도구가 먼저 턴을 끝낼 수도 있습니다. 사용자 결정이나 승인이 필요하면 반복을 먼저 중단합니다. 모델을 반복 호출하면 사용량이 소모될 수 있습니다.

에이전트에 중단을 요청하거나 **작업을 시작한 세션과 폴더**에서 다음 명령을 사용하세요. 두 번째 명령은 취소할 때만 실행합니다.

```powershell
$gate = "$HOME/.codex/skills/ralph-loop/scripts/stop_gate.py"
python -I -S -B $gate status
python -I -S -B $gate cancel
```

두 도구의 세션 환경 변수가 모두 존재하면 명령 끝에 `--host codex` 또는 `--host claude`를 지정합니다. 세션 식별자를 임의로 만들지 마세요. active 표시는 로컬 상태만 확인해 줍니다.

## 로컬 기록과 시험

- **각 작업 프로젝트에서** `.ralph-loop/`를 Git 추적 대상에서 제외합니다. 로컬 경로, 요청 식별자, 검사 이력이 남습니다. 두 도구가 같은 작업 식별자를 재사용하지 않도록 합니다. 한 작업의 기록은 한 담당자만 씁니다. 서로 다른 검사 이름을 최대 80개까지 사용합니다. 이름에 비밀값이나 대화 내용을 넣지 마세요.
- 신뢰할 수 있는 폴더에서 사용합니다. 훅은 기록의 진위를 인증하지 않습니다. 훅이 없거나 동작하지 않으면 작업이 일찍 종료될 수 있습니다. 완료 판정 전에 실제 근거를 확인하세요.
- 스킬 폴더에서 아래 첫 명령으로 임시 폴더와 모의 세션을 사용하는 검증을 실행합니다. 모델 계정은 필요하지 않습니다. 두 번째 명령은 선택 사항이며 플러그인 구성을 검사합니다.

```powershell
python -I -S -B tests/test_loop.py -v
claude plugin validate . --strict
```

## 출처와 라이선스

[Geoffrey Huntley의 Ralph 기법](https://ghuntley.com/ralph/)과 [Anthropic의 Claude Code 공식 Ralph Loop 플러그인](https://github.com/anthropics/claude-plugins-official/tree/main/plugins/ralph-loop)(v1.0.1, [Apache-2.0](https://github.com/anthropics/claude-plugins-official/blob/main/plugins/ralph-loop/LICENSE))을 참고했습니다. 이 프로젝트에서는 Python 검사 기록, 도구별 세션 처리, 재시도 한도를 구현했습니다.

[papas-j1](https://github.com/papas-j1)이 관리하며 개발에 OpenAI Codex를 활용했습니다. Anthropic 및 OpenAI와의 제휴나 공식 승인이 없는 커뮤니티 프로젝트입니다.

[Apache License 2.0](LICENSE)을 적용합니다. 출처 표기는 [NOTICE](NOTICE)에서 확인할 수 있습니다.
