<p align="center"><img src="pictures/banner.gif" alt="bowltop" width="880"></p>

<p align="center"><b>지금 돌아가는 프로그램이 물고기로 헤엄치는 터미널 어항입니다.</b><br>
남아서 도는 것이나 CPU를 다 쓰는 것을 찾아서 끌 수 있습니다.</p>

<p align="center"><a href="README.md">English</a> · <b>한국어</b></p>

<p align="center">
<a href="https://github.com/studysnack/bowltop/actions/workflows/test.yml"><img src="https://img.shields.io/github/actions/workflow/status/studysnack/bowltop/test.yml?branch=main&style=flat-square&label=tests&labelColor=282c34" alt="테스트"></a>
<img src="https://img.shields.io/badge/python-3.9%2B-8799ab?style=flat-square&labelColor=282c34" alt="파이썬 3.9 이상">
<img src="https://img.shields.io/badge/macOS%20·%20Linux%20·%20Windows-8799ab?style=flat-square" alt="macOS, 리눅스, 윈도우">
<img src="https://img.shields.io/badge/license-MIT-8799ab?style=flat-square&labelColor=282c34" alt="MIT 라이선스">
</p>

![잊고 있던 개발 서버를 찾아 끄기](pictures/ko/demo.gif)

## 설치

**macOS**

```bash
brew install studysnack/tap/bowltop
```

**우분투**

```bash
sudo add-apt-repository ppa:studysnack/bowltop
sudo apt install bowltop
```

**데비안**

```bash
curl -fLO https://github.com/studysnack/bowltop/releases/download/v0.1.2/bowltop_0.1.2_all.deb
sudo apt install ./bowltop_0.1.2_all.deb
```

**페도라, 로키**

```bash
sudo dnf copr enable studysnack/bowltop
sudo dnf install bowltop
```

`copr`를 모르는 명령이라고 하면 먼저 `sudo dnf install 'dnf-command(copr)'`을 치세요.

**윈도우**: [Releases](https://github.com/studysnack/bowltop/releases/latest)에서 zip을 받아 풀고, 터미널에서 `bowltop.exe`를 켭니다. 파이썬이 없어도 됩니다.

**uv나 pipx**: 세 운영체제에서 모두 됩니다. 파이썬 3.9 이상이 필요하고, 없으면 uv가 알아서 받습니다.

```bash
uv tool install bowltop    # 또는 pipx install bowltop
```

이제 켜면 됩니다. `bowl`이라고 짧게 쳐도 같습니다.

```bash
bowltop --demo    # 가짜 프로그램으로 연습. 진짜는 건드리지 않음
bowltop           # 진짜 프로그램
```

<details>
<summary>설치하지 않고 써 보기</summary>

[uv](https://docs.astral.sh/uv/)가 있으면 한 줄이면 됩니다.

```bash
uvx bowltop --demo
```

uv가 없으면 파이썬 3.9 이상만 있으면 됩니다. 윈도우에서는 `python3` 대신 `py`라고 치세요.

```bash
git clone https://github.com/studysnack/bowltop && cd bowltop
python3 bowltop.py --demo
```

</details>

## 이럴 때 쓰세요

| 궁금한 것 | 이렇게 |
|---|---|
| 컴퓨터가 왜 느리지? | `w`가 이유와 프로그램을 짚어 줍니다 |
| 3000번 포트를 누가 쓰지? | `/`를 누르고 `3000` |
| 켜 두고 잊은 것이 있나? | `x`를 누르면 고아, 잊은 서버, 계속 바쁜 것이 맨 위에 나옵니다 |
| 아까 팬을 돌린 범인은? | `r`로 지난 시간을 봅니다 |
| 빌드가 끝났나? | 골라서 `b`를 누르면 끝날 때 알려 줍니다 |
| 물고기가 너무 많다면? | `o`로 한 프로그램과 그 아래만 봅니다 |

## 읽는 법

클수록 메모리를 많이 쓰고, 주황색일수록 CPU를 많이 씁니다. 같은 앱은 떼로 다닙니다. 수면은 최근 CPU 그래프이고, 모래의 높이는 디스크가 찬 정도입니다.

<table>
<tr>
<td align="center" width="33%"><img src="pictures/fish/fish.gif" width="96" alt="물고기"><br><b>물고기</b><br>보통 프로그램</td>
<td align="center" width="33%"><img src="pictures/fish/crab.gif" width="96" alt="게"><br><b>게</b><br>포트를 연 서버</td>
<td align="center" width="33%"><img src="pictures/fish/whale.gif" width="96" alt="고래"><br><b>고래</b><br>Docker나 가상 머신</td>
</tr>
<tr>
<td align="center" width="33%"><img src="pictures/fish/snail.gif" width="96" alt="달팽이"><br><b>달팽이</b><br>셸</td>
<td align="center" width="33%"><img src="pictures/fish/jelly.gif" width="96" alt="해파리"><br><b>해파리</b><br>시스템의 것</td>
<td align="center" width="33%"><img src="pictures/fish/busy.gif" width="96" alt="주황색 물고기"><br><b>주황색</b><br>CPU를 많이 쓰는 중</td>
</tr>
</table>

문제는 물고기의 생김새로 나타납니다.

<table>
<tr>
<td align="center" width="33%"><img src="pictures/fish/orphan.gif" width="96" alt="등불을 든 물고기"><br><b>고아</b><br>띄운 프로그램이 먼저 꺼져서 혼자 남음</td>
<td align="center" width="33%"><img src="pictures/fish/stopped.gif" width="96" alt="얼음에 갇힌 물고기"><br><b>멈춤</b><br><code>f</code>나 <code>Ctrl+Z</code>로 멈춘 것</td>
<td align="center" width="33%"><img src="pictures/fish/nonstop.gif" width="96" alt="땀 흘리는 물고기"><br><b>계속 바쁨</b><br>5분 넘게 쉬지 않음</td>
</tr>
<tr>
<td align="center" width="33%"><img src="pictures/fish/slow.gif" width="96" alt="거북이"><br><b>느리게</b><br>뒤로 밀려나 도는 중</td>
<td align="center" width="33%"><img src="pictures/fish/waiting.gif" width="96" alt="복어"><br><b>기다림</b><br>대개 디스크</td>
<td align="center" width="33%"><img src="pictures/fish/zombie.gif" width="96" alt="물고기 뼈"><br><b>좀비</b><br>끝났는데 부모가 치우지 않음</td>
</tr>
</table>

이름 옆에 노란 `+1.2GB`가 보이면 1분 사이에 메모리가 그만큼 늘었고 아직 늘고 있다는 뜻입니다.

## 왜 느릴까

`w`를 누르면 무엇이 모자라는지, 누가 쓰는지, 어떻게 하면 되는지 알려 줍니다.

![느린 이유와 그 프로그램](pictures/ko/why.png)

## 이것만 보기

물고기를 고르고 `o`를 누르거나, `o`를 먼저 누르고 이름, 포트, 폴더를 적습니다. 켤 때부터 정할 수도 있습니다. `bowltop --only claude,node`, 지금 폴더만 보려면 `--only .`입니다.

아직 안 켠 이름도 됩니다. 기다렸다가 켜지면 보여 주고, 끝나면 얼마나 걸렸는지와 지난번보다 빨라졌는지 알려 줍니다.

![빌드만 지켜보기](pictures/ko/only.gif)

## 지난 시간 보기

어항을 켜 두었다면 `r`로 여섯 시간 전까지의 어항을 다시 볼 수 있습니다. `Tab`은 바빴던 때로 바로 갑니다. 파일로 남기지 않아서 어항을 끄면 사라집니다.

![바빴던 때로 돌아가기](pictures/ko/rewind.gif)

## 끄면 진짜로 꺼집니다

- 늘 먼저 묻고, 기본 선택은 **끄지 않기**입니다.
- 처음에는 종료를 부탁합니다. 안 꺼져서 `x`를 다시 눌렀을 때만 강제로 끕니다. 윈도우에서 창이 없는 프로그램은 부탁할 방법이 없어서 바로 꺼집니다.
- 시스템, 다른 사용자, 어항이 떠 있는 터미널은 건드릴 수 없습니다.
- 끄기 직전에 PID가 아직 같은 프로그램의 것인지 다시 확인합니다.
- 멈추거나 느리게 해 둔 채로 창이 닫히면 어항이 원래대로 되돌립니다.

## 사생활

아무것도 컴퓨터 밖으로 나가지 않습니다. 인터넷에 접속하지 않고, 사용 기록을 모으지 않으며, 본 것은 끌 때까지 메모리에만 둡니다. 다른 프로그램에 묻는 것은 이 컴퓨터의 Docker에게 컨테이너 이름을 묻는 것뿐입니다. Codex는 `~/.codex/sessions`에 남기는 세션 기록의 끝에서 토큰과 한도 숫자만 읽고 대화는 읽지 않습니다. 상태 줄 어항은 작은 파일 하나를 두고(맥은 임시 폴더, 리눅스는 `/run/user`나 `~/.cache/bowltop`), 물고기 자리와 받은 문맥·한도 숫자를 적어 둡니다.

## 조작

마우스로 물고기, 목록의 줄, 아래쪽 안내를 눌러도 되고, 한글 자판인 채로 눌러도 됩니다. `?`를 누르면 모두 나옵니다.

| 키 | |
|---|---|
| 방향키, `Tab`, 클릭 | 물고기 고르기 |
| `/` | 이름, 포트, PID, 폴더로 찾기. `고아`, `인터넷`, `디스크`, `배터리` 같은 말도 됨 |
| `w` `o` `t` | 왜 느릴까, 이것만 보기, 가계도 |
| `r` `d` | 지난 시간 보기, 끝난 프로그램 |
| `x` `s` `f` | 끄기, 느리게, 잠깐 멈추기 (`s`와 `f`는 다시 누르면 되돌아감) |
| `b` `c` | 끝나면 알림, 폴더와 명령 복사 |
| `+` `-` `n` `v` | 물고기 많이 적게, 이름 숨기기, 글자 숨기기 |

<details>
<summary>도움말 화면</summary>

![도움말 화면](pictures/ko/guide.png)

</details>

<details>
<summary>명령줄 옵션</summary>

| 옵션 | |
|---|---|
| `--why` | 왜 느린지 글로만 알려 주고 끝냄 |
| `--photo` | 지금 모습 한 장만 찍고 끝냄 |
| `--saver` | 화면 보호기. 물고기만 보이고 아무 키나 누르면 끝남 |
| `--lang ko` | 화면의 말. `ko`나 `en`. 안 적으면 시스템 언어 |
| `--dots braille` | 물고기가 네모로 깨져 보일 때 |
| `--no-mouse` | 마우스를 터미널에 맡기기. 글자를 끌어서 고를 때 |
| `--every 5`, `--fps 8` | 덜 자주 그리기. 기본값으로는 애플 M5에서 코어 하나의 7%쯤(`ps`처럼 따로 부르는 것은 뺀 값) |

</details>

## 맥에서만 되는 작은 어항

`--line claude`는 Claude Code 상태 줄에 두 줄짜리 어항을 넣습니다. 물 높이는 남은 문맥이고, 클로드가 돌리는 명령이 물고기로 지나갑니다. 빼려면 `--line claude off`입니다. macOS와 리눅스에서 됩니다. 처음 켤 때 그 컴퓨터에서 만들기 때문에 리눅스에는 `gcc`가 있어야 합니다.

`--line agy`, `--line copilot`, `--line qwen`은 Antigravity CLI, Copilot CLI, Qwen Code에 같은 어항을 넣습니다. 돌리는 명령은 아직 안 보입니다. 각 도구의 설명대로 만들었습니다. 리눅스의 진짜 Qwen Code에서 그림이 나오는 것은 봤지만, 셋 다 맥에서는 아직 켜 보지 않았습니다.

큰 어항에서도 숫자가 보입니다. AI를 고르거나 `/`를 누르고 `ai`를 치면 남은 문맥과 쓴 한도가 나옵니다. 터미널에서 켠 Codex는 바로 되고, 나머지는 위의 상태 줄 어항을 켜야 합니다.

![상태 줄 어항, 다섯 배 빠르게](pictures/ko/line.gif)

`--bar`는 메뉴 막대에 작은 어항을 띄웁니다. 물 높이는 쓰고 있는 메모리이고, 물고기는 CPU를 가장 많이 쓰는 앱 셋입니다.

<img src="pictures/bar.png" width="560" alt="메뉴 막대 어항. 어두운 막대와 밝은 막대">

둘 다 처음 쓸 때 만들어지고, Xcode 명령줄 도구가 필요합니다.

## 어디서 무엇이 되나

| | macOS | 리눅스 | 윈도우 |
|---|:-:|:-:|:-:|
| CPU, 메모리, 포트, 폴더 | ✓ | ✓ | ✓ |
| 끄기, 느리게, 멈추기, 고아 찾기 | ✓ | ✓ | ✓ |
| Docker 컨테이너 | ✓ | ✓ | – |
| 디스크 사용 | ✓ | ✓ | 아직 확인 못 함 |
| 인터넷, GPU, 전력, 소리와 마이크 | ✓ | – | – |
| AI 상태 줄 | ✓ | ✓ | – |
| 메뉴 막대 | ✓ | – | – |

**어디까지 돌려 봤나**

- **macOS**: 날마다 씁니다.
- **리눅스**: 우분투에서 테스트가 통과했고, 실제 화면은 데비안과 알파인 컨테이너에서 돌렸습니다. 데스크톱에서는 아직입니다.
- **윈도우**: Windows Server 2025에서 테스트가 통과했습니다. 실제 화면은 Wine에서만 봤고 **진짜 윈도우 PC에서는 아직입니다.** 써 보셨다면 어땠는지 알려 주세요.

리눅스에서는 느리게 한 것을 되돌리는 데 대개 관리자 권한이 필요해서, 느리게 하기 전에 먼저 묻습니다.

Ghostty 1.2부터가 가장 곱고, 그다음은 iTerm 3.7부터입니다. 다른 터미널에서는 이 글의 화면 그림처럼 더 큼직한 네모로 나옵니다.

## 개발

```bash
python3 -m unittest                                    # 직접 띄운 프로세스만 건드림
uv run tools/shot.py 화면.png 120x32 --keys "tab x"     # 화면을 그림으로
```

문제나 바라는 점은 [이슈](https://github.com/studysnack/bowltop/issues)로 알려 주세요. 코드를 고치려면 [`CONTRIBUTING.md`](CONTRIBUTING.md)와 [`AGENTS.md`](AGENTS.md)(둘 다 영어)를, 버전마다 바뀐 점은 [`CHANGELOG.md`](CHANGELOG.md)를 보세요.

[MIT 라이선스](LICENSE)
