# rule-city · 규칙으로 도시 짓기

AI 로 한양을 지으면서 배운 것을 누구나 쓸 수 있게 묶었습니다. **규칙은 문서에 적고, 지켰는지는 코드가 검사합니다.** 유튜브 「소재민의 미래사고」 영상에서 드리기로 한 자료입니다.

![규칙으로 지은 마을](images/city.jpg)

## 무엇이 들어 있나

| 이름 | 내용 |
|---|---|
| [`guidebook.html`](guidebook.html) | 그림으로 보는 가이드북. 내려받아 브라우저로 엽니다 |
| [`rule-city/SKILL.md`](rule-city/SKILL.md) | AI 에게 먼저 읽히는 문서 |
| [`rule-city/references`](rule-city/references) | 땅과 길, 집, 재질, 배치, 먼 풍경, 검사 규칙 |
| [`rule-city/scripts`](rule-city/scripts) | 마을을 짓고, 검사하고, 브라우저로 보여 주는 파이썬 코드 |

## 바로 해 보기

GitHub의 Code → Download ZIP으로 내려받아 압축을 푼 뒤, README.md가 있는 폴더에서 터미널을 엽니다.
파이썬 3.9 이상이 필요합니다. `python --version`으로 확인하세요. 맥에서는 아래 명령의 `python` 대신 `python3` 을 씁니다.
파이썬 설치 후에는 추가 패키지나 인터넷 연결이 필요 없습니다.

```
python rule-city/scripts/plan_city.py --out city.json --seed 7
python rule-city/scripts/gate.py city.json
python rule-city/scripts/view.py city.json
```

생긴 `city.html` 을 WebGL2를 지원하는 최신 브라우저로 열면 마을을 둘러볼 수 있습니다.
검사에서 막힘(종료 코드 1)이 나와도 마지막 명령을 따로 실행하면 문제 위치를 빨간 핀으로 볼 수 있습니다.
`--seed` 숫자를 바꾸면 다른 마을이 나옵니다. 도시 또는 규칙을 바꾸면 검사와 HTML 생성을 다시 실행하세요.
`gate.py --only`는 일부 검사만 실행하며 전체 통과가 아닙니다. 사용자 지정 규칙을 검사에 썼다면 `view.py`에도 같은 `--rules` 파일을 지정하세요.
기존 버전의 report.json은 새 검사로 갱신해야 합니다.

## 하드 게이트

AI 가 "다 했습니다"라고 해도 믿지 않고 직접 잽니다. 뜬 집, 끊긴 길, 막힌 문, 바둑판처럼 늘어선 배치, 복제한 듯 똑같은 집을 잡아내고, 하나라도 걸리면 다음 단계로 넘어가지 않습니다.

![걸린 곳에 빨간 핀이 선다](images/pins.jpg)

## AI 에게 가르치기

| 쓰는 도구 | 방법 |
|---|---|
| 클로드 코드 | `rule-city` 폴더를 프로젝트의 `.claude/skills/rule-city` 로 복사 |
| 코덱스 | 프로젝트에 복사하고 `AGENTS.md` 에 "도시를 지을 때는 rule-city/SKILL.md 를 먼저 읽는다" 한 줄 추가 |
| 그 밖의 AI | `SKILL.md` 를 먼저 보여 주고, 그 안의 표에서 필요한 문서만 더 보여 주기 |

## 알아 둘 점

- 조선 시대 마을이 예시입니다. `rule-city/scripts/rules.json` 의 값을 바꾸면 다른 동네가 됩니다.
- 영상에 나온 한양 모형과 구매한 에셋은 들어 있지 않습니다. 생성기가 만드는 집은 배치를 확인하는 단순한 모형입니다.
- 블렌더 5.2 로 불러오는 것은 확인했습니다. 언리얼로 불러오는 방법은 적어 두었지만 아직 시험하지 못했습니다.

## 라이선스

[MIT](LICENSE). 자유롭게 쓰고 고치셔도 됩니다.
