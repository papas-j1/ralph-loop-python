# Ralph Loop Verified

[English](README.md) · [스킬 지침](SKILL.md) · [검증 코드](tests) · [라이선스](LICENSE)

Windows·macOS·Linux용 **OpenAI Codex와 Claude Code**에서 같은 방식으로 작업 결과를 검사하는 스킬입니다. 에이전트가 통과한 검사 항목을 기록합니다. 응답을 종료할 때 미통과 항목이 남아 있으면 종료 훅이 같은 세션에 재시도를 요청합니다.

**v1.1.2 · [검증 범위](#검증-범위)** — 업데이트 후에도 이전 작업의 반복 한도를 지킵니다. 종료 처리 중 취소하면 다른 도구에서도 취소 상태를 읽을 수 있습니다.

```text
명시적 요청 → 검사 항목 정의 → 실행 → 결과 기록 → 종료 시도
                               ↑                     │
                               └─ 미통과 항목 재시도 ─┤
                                                     └─ 통과 또는 중단
```

**verified의 의미**는 마지막 회차에 모든 검사가 통과로 기록됐다는 것입니다. 훅은 기록을 신뢰합니다. 시험을 실제로 실행했는지, 배포가 성공했는지는 별도로 확인해야 합니다. 미완료 상태에서도 반복이 끝날 수 있습니다.

**설치 전 확인** — 이 절차는 Python 단독 설치용입니다. 다른 도구가 이미 Python 훅을 호출하는 경우 중복 등록하지 마세요. 진행 중인 작업을 마친 뒤 갱신하고 두 앱을 다시 시작하세요.

## 자동 설치

**Python 3.12 이상**과 Git이 필요합니다. 외부 Python 패키지를 설치할 필요는 없습니다. [설치 도구](install.py)와 [종료 훅](scripts/stop_gate.py), 변경 예정 경로를 먼저 확인하세요. 스킬 설치 위치와 작업할 프로젝트 바깥에 저장소를 복제합니다. 설치 도구는 파일을 복사하고 기존 설정에 훅을 추가합니다. 훅의 신뢰 여부는 사용자가 결정합니다.

### Windows · PowerShell

```powershell
git clone https://github.com/papas-j1/ralph-loop-python.git
cd ralph-loop-python
python -I -S -B install.py --dry-run
python -I -S -B install.py
```

### macOS와 Linux · 터미널

```sh
git clone https://github.com/papas-j1/ralph-loop-python.git
cd ralph-loop-python
python3 -I -S -B install.py --dry-run
python3 -I -S -B install.py
```

기본값은 **두 도구 모두 현재 사용자 범위에 설치**입니다. 도구별로 사용자 범위와 프로젝트 범위 중 하나만 선택하세요. 아래 예시의 `python`은 macOS와 Linux에서 `python3`로 바꿉니다.

| 목적 | 명령 |
| --- | --- |
| Codex만 설치 | `python -I -S -B install.py --target codex` |
| Claude Code만 설치 | `python -I -S -B install.py --target claude` |
| 기존 프로젝트 한 곳에 설치 | `python -I -S -B install.py --project "프로젝트의 절대 경로"` |
| 갱신 | 복제한 폴더에서 `git pull --ff-only`를 실행하고 처음 설치한 명령을 다시 실행 |
| 제거 | `python -I -S -B install.py uninstall`에 처음 사용한 대상과 범위 옵션 추가 |

모든 명령에 `--dry-run`을 추가해 변경 경로를 미리 볼 수 있습니다. 진행 중인 반복 작업을 먼저 중단하세요. 설치에 사용한 Python의 절대 경로를 훅에 기록하므로 해당 실행 파일을 유지합니다. 다른 컴퓨터에는 설정을 복사하지 말고 새로 설치하세요.

| 도구 | 사용자 기본 경로 | 프로젝트 경로 |
| --- | --- | --- |
| Codex | `~/.codex/skills/ralph-loop`, `~/.codex/hooks.json` | `.agents/skills/ralph-loop`, `.codex/hooks.json` |
| Claude Code | `~/.claude/skills/ralph-loop-verified`, `~/.claude/settings.json` | `.claude/skills/ralph-loop-verified`, `.claude/settings.json` |

사용자 범위에서는 `CODEX_HOME`과 `CLAUDE_CONFIG_DIR`로 지정한 경로를 우선합니다. 표준 JSON 형식의 기존 설정에서 관련 없는 항목을 유지합니다. 원래 파일을 교체하기 전 `~/.ralph-loop-verified/backups/`에 백업합니다. **백업에 민감한 설정이 포함될 수 있으므로 공유하지 마세요.** 프로젝트에 설치하면 절대 경로와 설치 정보가 남으므로 Git에 올릴 파일을 확인하세요.

**이전에 수동 설치했다면** 기존 스킬 폴더, 충돌하는 훅이나 직접 수정한 파일이 있으면 자동 설치가 중단됩니다. 먼저 백업하세요. 예전 Git 복제본은 스킬 폴더 밖으로 옮기고 해당 Ralph 훅 항목만 기존 설정에서 정리한 뒤 설치합니다. 이미 Codex가 정상 동작한다면 Claude Code만 선택해 설치할 수 있습니다.

### Windows Codex 훅 업데이트

기존 설치 도구가 등록한 Python 실행 경로를 따옴표로 감싸면 PowerShell이 이를 문자열로 해석할 수 있습니다. 이 경우 스킬을 활성화해도 첫 응답에서 종료됩니다.

1. 진행 중인 반복을 끝내고 저장소를 복제한 폴더에서 `git pull --ff-only`를 실행합니다.
2. 처음 사용한 설치 명령에 `--dry-run`을 붙여 변경 내용을 확인한 뒤, 같은 명령을 `--dry-run` 없이 실행합니다. `--target`과 `--project`는 원래 설치 범위를 유지합니다.
3. Codex의 **설정 → Hooks** 또는 터미널 내장 명령 `/hooks`에서 `stop_gate.py`를 실행하는 `Stop`, `Interrupt`, `SessionStart`를 검토합니다. `modified`인 훅은 다시 신뢰할 때까지 실행되지 않습니다. 각 경로와 명령이 맞는지 확인하고 세 항목이 모두 활성화된 `trusted` 상태인지 확인합니다.
4. **새 로컬 대화**에서 스킬을 호출하고 [재시도 기록](#검증-범위)을 확인합니다. 설치 도구는 신뢰 설정을 변경하지 않습니다.

수정된 설치 도구는 드라이브 문자로 시작하고 영문자·숫자·점·밑줄·하이픈·경로 구분자만 쓰는 Python 경로에서 실행 파일의 따옴표를 제거합니다. [스크립트 경로의 따옴표](examples/codex-hooks.json)는 유지합니다. 기존 자동 설치 명령과 정확히 일치하는 항목만 이관하며, 중복되거나 직접 편집한 훅은 덮어쓰지 않습니다.

**공백·한글 경로** — 설치 도구가 필요한 경우 Windows의 `cmd.exe /d /c call`로 따옴표 안의 Python을 실행합니다. 공백, 한글, 공백과 괄호를 포함한 경로를 PowerShell과 명령 프롬프트에서 시험했습니다. 셸이 해석하는 `&`, `%`, `!`, `$` 등의 문자가 포함된 경로는 새로 등록하지 않습니다. 설치가 거부되면 단순한 드라이브 경로를 사용하세요.

## 로컬 세션에서 사용하기

신뢰하는 작업 프로젝트에서 새 세션을 열고 스킬과 훅이 로드됐는지 확인합니다. 설치만으로 반복은 시작되지 않습니다. 대상 작업과 한도를 지정해 명시적으로 요청하세요.

### Codex · 데스크톱 앱과 터미널

`Stop`, `Interrupt`, `SessionStart`의 실제 정의를 검토하고 신뢰 여부를 결정합니다. 데스크톱 앱에서 **설정 → 훅** 메뉴를 사용할 수 있으면 해당 메뉴를 엽니다. 터미널에서는 내장 명령 `/hooks`를 사용합니다. 스킬 이름에 접두어가 붙어 있다면 설치한 항목을 선택하세요. [Codex 훅 공식 문서](https://developers.openai.com/codex/hooks/)

```text
$ralph-loop 실패하는 파서 시험을 수정하고 파서 시험과 전체 시험을 검증하세요. 최대 6회로 제한합니다. 게시와 배포는 제외합니다.
```

### Claude Code · 데스크톱 앱 Code 탭과 터미널

같은 프로젝트에서 **로컬** 세션을 엽니다. 프로젝트 신뢰 요청과 등록된 훅을 확인합니다. 자동 완성 목록에 강조된 스킬 이름을 확인한 뒤 Enter를 누르세요. [데스크톱 설정](https://code.claude.com/docs/en/desktop) · [Stop 훅](https://code.claude.com/docs/en/hooks#stop)

```text
/ralph-loop-verified 실패하는 파서 시험을 수정하고 파서 시험과 전체 시험을 검증하세요. 최대 6회로 제한합니다. 게시와 배포는 제외합니다.
```

**한 세션에만 적용하려면** Claude Code용 자동 설치를 생략하고 실행 경로에서 `python`이 Python 3.12 이상인지 확인하세요. 작업 프로젝트에서 `claude --plugin-dir "복제한 ralph-loop-python 폴더의 절대 경로"`로 시작하고 `/codex-ralph:ralph-loop`를 호출합니다. 자동 설치한 Claude 훅과 플러그인을 동시에 사용하지 마세요. Anthropic의 `/ralph-loop`는 별도 플러그인입니다.

Codex는 `CODEX_THREAD_ID` 또는 `CODEX_SESSION_ID`와 `turn_id`를 사용합니다. Claude Code는 `CLAUDE_CODE_SESSION_ID`와 제공된 `prompt_id`로 요청을 구분합니다. Stop 훅은 `additionalContext`로 재시도를 요청합니다. 두 도구 모두 로컬 검사 기록을 사용하며 jq와 완료 문구가 필요하지 않습니다.

## 검증 범위

### v1.1.2 변경 사항과 검증

| 상황 | v1.1.2 동작 |
| --- | --- |
| 구버전 작업 재개 | 작업별 `.budget` 파일이 없으면 같은 프로젝트에 남은 같은 작업의 세션 기록에서 종료 횟수와 최근 미통과 항목을 이어받습니다. 이미 한도를 소진한 작업은 다시 시작할 수 없습니다. |
| 이전 기록 충돌 | 여러 세션의 종료 횟수를 안전하게 합칠 수 없으면 해당 작업의 재개를 거부합니다. 다른 이름의 새 작업은 시작할 수 있습니다. |
| 종료 처리 중 취소 | 세션 잠금과 별도로 취소 상태를 저장합니다. `status`를 먼저 실행하지 않아도 상태 파일에서 `cancelled`를 확인할 수 있습니다. 이전 종료 요청이 새 활성화 상태를 덮어쓰지 않습니다. |

**업데이트 방법** — 진행 중인 작업을 먼저 마치세요. Python 단독 자동 설치본은 복제한 폴더에서 `git pull --ff-only`를 실행하세요. 원래 설치 옵션에 `--dry-run`을 붙여 확인한 뒤 같은 명령에서 `--dry-run`만 빼고 실행하세요. 앱을 다시 시작하고 훅을 확인하세요. 작업 폴더의 `.ralph-loop/`를 유지하세요. 삭제된 기록은 복구할 수 없습니다.

**검증 결과** — Windows와 Python 3.12.10에서 [자동 시험 42건](tests)을 모두 통과했습니다. 기존 36건에 이력 승계와 취소 처리 시험 6건을 추가했습니다. [GitHub Actions](https://github.com/papas-j1/ralph-loop-python/actions/workflows/tests.yml)에서 운영체제별 결과를 확인할 수 있습니다. 아래 실제 대화 기록은 이전 시험 결과입니다.

### v1.1.1 변경 사항과 검증

Windows · Python 3.12.10 · [로컬 자동 시험 36건](tests) 통과 · 실패 0건 · 건너뜀 0건. 임시 사용자 폴더와 모의 세션을 사용했습니다.

**[공개판 bc0185f의 GitHub Actions 결과](https://github.com/papas-j1/ralph-loop-python/actions/runs/50593043952)** — Windows 36건, macOS 33건, Ubuntu 33건이 통과했습니다. macOS와 Ubuntu는 각각 Windows 전용 시험 3건을 건너뛰었습니다. 세 운영체제의 시험은 모의 세션을 사용했습니다.

| 수정 항목 | 확인한 동작 |
| --- | --- |
| 긴 기록 | 63자 검사 이름 80개로 50회차까지 읽고 완료했습니다. 512 KiB를 초과하는 기록은 거부합니다. |
| 중단 | 파일이 잠겨도 해당 활성화의 취소 요청을 남깁니다. 다음 작업에는 적용하지 않습니다. |
| 반복 한도 | 같은 프로젝트의 같은 작업은 세션이나 도구를 바꿔도 종료 횟수와 최근 실패 이력을 유지합니다. Claude Code는 명시적으로 재개한 작업의 첫 요청을 새로 연결합니다. |
| Windows 실행 | 한글·공백 경로에서 훅에 입력이 전달되고 재시도 요청이 반환됐습니다. 구버전 설치본 제거와 수정된 훅 보호도 확인했습니다. |
| 설치 복구 | 설정 저장 실패 시 변경을 되돌리고 새로 만든 빈 폴더만 정리합니다. 기존 설정과 다른 작업의 파일을 보존합니다. |

`.ralph-loop/task-<작업>.budget`에는 종료 시도 이력이 남습니다. 새 작업에는 새 이름을 사용하세요. 한도에 도달한 작업을 다시 실행하려고 기록을 지우지 마세요.

### v1.1.1 · Windows 데스크톱 재시도 확인 · 2026년 12월 20일

**실제 앱 대화** — 공개 v1.1.1 태그와 종료 훅 코드가 다른 로컬 빌드로 시험했습니다. 두 앱을 재시작한 뒤 각각 새 로컬 대화를 열었습니다. 검사 한 항목을 미통과로 남기고, 같은 대화에서 재시도 요청을 받은 뒤에만 통과를 기록했습니다.

| 앱 | 첫 종료 시도 | 자동 재시도 | 작업 기록과 종료 훅의 최종 상태 |
| --- | --- | --- | --- |
| Codex 데스크톱 | 차단 | 1회 | 모두 `verified` |
| Claude 데스크톱 · Code 탭 | 차단 | 1회 | 모두 `verified` |

**[공개 태그 v1.1.1](https://github.com/papas-j1/ralph-loop-python/tree/v1.1.1) 확인** — 태그의 Python 스크립트에 두 앱의 `Stop` 이벤트를 각각 모의 입력했습니다. 두 경우 모두 첫 종료 시도에 `RALPH_RETRY`가 반환됐습니다. 검사 통과를 기록한 뒤 다음 종료 시도에서 작업 기록과 종료 훅이 모두 `verified`로 끝났습니다. 이 시험은 데스크톱 앱을 실행하지 않고 진행했습니다.

### v1.1.0 · Windows 데스크톱 실사용 시험

두 앱의 로컬 대화에서 검사 항목 하나를 의도적으로 미완료 상태로 두었습니다. 첫 응답이 끝나려 할 때 `Stop` 훅이 종료를 차단했습니다. 같은 대화에서 `RALPH_RETRY`를 받은 뒤에만 통과를 기록했습니다.

| 앱 | 시험한 설치 방식 | 관찰 결과 |
| --- | --- | --- |
| Codex 데스크톱 26.1215.4371.0 | 사용자 설치본의 Python 경로 따옴표와 훅 신뢰 상태를 바로잡은 뒤 새 대화에서 확인했습니다. | 재시도 1회 후 작업 기록과 종료 훅 모두 `verified` |
| Claude 데스크톱 19.39161.4.0 · Code 탭 | 프로젝트 전용 훅을 제거하고 사용자 설치본의 `/ralph-loop-verified`를 호출했습니다. | 재시도 1회 후 작업 기록과 종료 훅 모두 `verified` |

**설치 후 확인 방법** — 이미 검사를 통과한 작업은 재시도 없이 끝날 수 있습니다. 재시도 동작을 확인하려면 미통과 항목이 남았을 때 같은 대화에서 `RALPH_RETRY`가 발생했는지 확인하세요. 이번 시험에서는 `.ralph-loop/<작업>.json`에 통과 기록 한 건이 남았고, 해당 세션의 `gate-*.state`에서 `stops`가 1이었습니다. 두 파일의 최종 `state`는 모두 `verified`였습니다.

### v1.1.0 · 자동 시험과 설치 확인

[설치 도구 수정본 e7e0c15의 GitHub Actions 결과](https://github.com/papas-j1/ralph-loop-python/actions/runs/50504353648) · [최근 실행 기록](https://github.com/papas-j1/ralph-loop-python/actions/workflows/tests.yml)

| 실행 환경 | Python | 통과 | 제외 |
| --- | --- | --- | --- |
| Windows | 3.12 | [23건](https://github.com/papas-j1/ralph-loop-python/actions/runs/50504353648/job/155834426559) | 없음 |
| macOS | 3.12 | [22건](https://github.com/papas-j1/ralph-loop-python/actions/runs/50504353648/job/155834427042) | Windows 전용 1건 |
| Linux · Ubuntu | 3.12 | [22건](https://github.com/papas-j1/ralph-loop-python/actions/runs/50504353648/job/155834426979) | Windows 전용 1건 |

공통 시험 22건을 세 운영체제에서 실행하고 Windows 전용 시험 1건을 추가해 **총 67건이 통과**했습니다. Windows 전용 시험은 PowerShell과 명령 프롬프트에서 훅 명령을 실행하고 기존 명령의 이관, 재설치 시 변경 없음, 중복 등록 거부를 확인했습니다. 공통 시험은 모의 세션으로 설치·갱신·충돌 처리·제거, 파일 잠금과 두 도구의 종료 처리를 검사했습니다. macOS와 Linux에서 실제 앱 대화는 시험하지 않았습니다.

- **Windows 설치 시험** — 공개 저장소를 새로 복제한 뒤 임시 사용자 환경에서 변경 미리 보기, 두 도구 설치, 재설치 시 변경 없음, 제거와 반복 제거를 확인했습니다.
- **Windows Claude Code 모의 응답 시험** — 데스크톱에 포함된 엔진 2.1.353의 프로젝트 설치와 터미널 2.1.337의 세션 전용 플러그인에서 각각 두 번 재시도한 뒤 종료했습니다.

이 시험은 로컬에서 재시도와 종료가 동작하는지 확인합니다. 클라우드 실행이나 실제 모델이 임의의 오류를 해결할 수 있는지는 시험 범위에 포함하지 않았습니다.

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

에이전트에 중단을 요청하거나 **작업을 시작한 세션과 폴더**에서 다음 명령을 사용하세요. 아래는 Windows에서 Codex를 사용자 범위에 설치한 예입니다. Claude Code에서는 `$HOME/.claude/skills/ralph-loop-verified/scripts/stop_gate.py`로 경로를 바꿉니다. 프로젝트에 설치했다면 해당 프로젝트의 스킬 경로를 사용합니다. macOS와 Linux에서는 `gate="..."` 형식과 `python3`를 사용합니다. 마지막 명령은 취소할 때만 실행합니다.

```powershell
$gate = "$HOME/.codex/skills/ralph-loop/scripts/stop_gate.py"
python -I -S -B "$gate" status
python -I -S -B "$gate" cancel
```

두 도구의 세션 환경 변수가 모두 존재하면 명령 끝에 `--host codex` 또는 `--host claude`를 지정합니다. 세션 식별자를 임의로 만들지 마세요. active 표시는 로컬 상태만 확인해 줍니다.

## 로컬 기록과 시험

- **각 작업 프로젝트에서** `.ralph-loop/`를 Git 추적 대상에서 제외합니다. 로컬 경로, 요청 식별자, 검사 이력이 남습니다. 두 도구가 같은 작업 식별자를 재사용하지 않도록 합니다. 한 작업의 기록은 한 담당자만 씁니다. 서로 다른 검사 이름을 최대 80개까지 사용합니다. 이름에 비밀값이나 대화 내용을 넣지 마세요.
- 신뢰할 수 있는 폴더에서 사용합니다. 훅은 기록의 진위를 인증하지 않습니다. 훅이 없거나 동작하지 않으면 작업이 일찍 종료될 수 있습니다. 완료 판정 전에 실제 근거를 확인하세요.
- 스킬 폴더에서 아래 첫 명령으로 임시 폴더와 모의 세션을 사용하는 검증을 실행합니다. 모델 계정은 필요하지 않습니다. 두 번째 명령은 선택 사항이며 플러그인 구성을 검사합니다.

```powershell
python -I -S -B -m unittest discover -s tests -v
claude plugin validate . --strict
```

## 출처와 라이선스

[Geoffrey Huntley의 Ralph 기법](https://ghuntley.com/ralph/)과 [Anthropic의 Claude Code 공식 Ralph Loop 플러그인](https://github.com/anthropics/claude-plugins-official/tree/main/plugins/ralph-loop)(v1.0.1, [Apache-2.0](https://github.com/anthropics/claude-plugins-official/blob/main/plugins/ralph-loop/LICENSE))을 참고했습니다. 이 프로젝트에서는 Python 검사 기록, 도구별 세션 처리, 재시도 한도를 구현했습니다.

[papas-j1](https://github.com/papas-j1)이 관리하며 개발에 OpenAI Codex를 활용했습니다. Anthropic 및 OpenAI와의 제휴나 공식 승인이 없는 커뮤니티 프로젝트입니다.

[Apache License 2.0](LICENSE)을 적용합니다. 출처 표기는 [NOTICE](NOTICE)에서 확인할 수 있습니다.
