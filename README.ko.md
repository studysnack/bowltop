<p align="center"><img src="pictures/banner.gif" alt="bowltop" width="880"></p>

<p align="center"><b>지금 돌아가는 프로그램이 물고기로 헤엄치는 터미널 어항입니다.</b><br>
남아서 도는 것이나 CPU를 다 쓰는 것을 찾아서 끌 수 있습니다.</p>

<p align="center"><a href="README.md">English</a> · <b>한국어</b></p>

<p align="center"><a href="#설치">설치</a> · <a href="#어항에-사는-것들">어항에 사는 것들</a> · <a href="#조작">조작</a> · <a href="#상태-줄-메뉴-막대-트레이의-작은-어항">상태 줄과 트레이</a> · <a href="#어디서-무엇이-되나">어디서 무엇이 되나</a> · <a href="#자주-묻는-것">자주 묻는 것</a></p>

<p align="center">
<a href="https://github.com/studysnack/bowltop/actions/workflows/test.yml"><img src="https://img.shields.io/github/actions/workflow/status/studysnack/bowltop/test.yml?branch=main&style=flat-square&label=tests&labelColor=282c34" alt="테스트"></a>
<a href="https://github.com/studysnack/bowltop/releases/latest"><img src="https://img.shields.io/github/v/release/studysnack/bowltop?style=flat-square&color=8799ab&labelColor=282c34" alt="최신 버전"></a>
<img src="https://img.shields.io/badge/python-3.9%2B-8799ab?style=flat-square&labelColor=282c34" alt="파이썬 3.9 이상">
<img src="https://img.shields.io/badge/macOS%20·%20Linux%20·%20Windows-8799ab?style=flat-square" alt="macOS, 리눅스, 윈도우">
<img src="https://img.shields.io/badge/license-MIT-8799ab?style=flat-square&labelColor=282c34" alt="MIT 라이선스">
</p>

![잊고 있던 개발 서버를 찾아 끄기](pictures/ko/demo.gif)

## 설치

```bash
brew install studysnack/tap/bowltop    # macOS
uv tool install bowltop                # macOS, 리눅스, 윈도우. pipx도 됩니다
```

이제 켜면 됩니다. `bowl`이라고 짧게 쳐도 같습니다.

```bash
bowltop --demo    # 가짜 프로그램으로 연습. 진짜는 건드리지 않음
bowltop           # 진짜 프로그램
```

<details>
<summary><b>우분투, 데비안, 페도라, 로키</b></summary>

우분투:

```bash
sudo add-apt-repository ppa:studysnack/bowltop
sudo apt install bowltop
```

데비안:

```bash
curl -fLO https://github.com/studysnack/bowltop/releases/latest/download/bowltop.deb
sudo apt install ./bowltop.deb
```

페도라와 로키. `copr`를 모르는 명령이라고 하면 먼저 `sudo dnf install 'dnf-command(copr)'`을 치세요.

```bash
sudo dnf copr enable studysnack/bowltop
sudo dnf install bowltop
```

</details>

<details>
<summary><b>윈도우에서 파이썬 없이</b></summary>

[Releases](https://github.com/studysnack/bowltop/releases/latest)에서 zip을 받아 풀고, 터미널에서 `bowltop.exe`를 켭니다.

</details>

<details>
<summary><b>설치하지 않고 써 보기</b></summary>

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
| 컴퓨터가 왜 느리지? | <kbd>w</kbd>가 이유와 프로그램을 짚어 줍니다 |
| 3000번 포트를 누가 쓰지? | `bowl 3000`이나 `bowl localhost:3000`이라고 치거나, <kbd>/</kbd>를 누르고 `3000` |
| 켜 두고 잊은 것이 있나? | <kbd>x</kbd>를 누르면 고아, 잊은 서버, 계속 바쁜 것이 맨 위에 나옵니다 |
| 어항을 열지 않고 알 수 없나? | `bowltop --bar`를 켜 두면 시계 옆에 떠 있다가, 남은 서버가 있으면 노란 불을 켭니다 |
| 아까 팬을 돌린 범인은? | <kbd>r</kbd>로 지난 시간을 봅니다 |
| 빌드가 끝났나? | 골라서 <kbd>b</kbd>를 누르면 끝날 때 알려 줍니다 |
| 물고기가 너무 많다면? | <kbd>o</kbd>로 한 프로그램과 그 아래만 봅니다 |

## 어항에 사는 것들

<table>
<tr>
<td align="center" width="25%"><img src="pictures/fish/fish.gif" width="130" alt="물고기"><br><b>물고기</b><br>보통 프로그램</td>
<td align="center" width="25%"><img src="pictures/fish/octopus.gif" width="130" alt="문어"><br><b>문어</b><br>Claude Code 같은 AI</td>
<td align="center" width="25%"><img src="pictures/fish/crab.gif" width="130" alt="게"><br><b>게</b><br>포트를 연 서버</td>
<td align="center" width="25%"><img src="pictures/fish/seahorse.gif" width="130" alt="해마"><br><b>해마</b><br>데이터베이스</td>
</tr>
<tr>
<td align="center" width="25%"><img src="pictures/fish/whale.gif" width="130" alt="고래"><br><b>고래</b><br>Docker나 가상 머신</td>
<td align="center" width="25%"><img src="pictures/fish/snail.gif" width="130" alt="달팽이"><br><b>달팽이</b><br>셸</td>
<td align="center" width="25%"><img src="pictures/fish/jelly.gif" width="130" alt="해파리"><br><b>해파리</b><br>시스템의 것</td>
<td align="center" width="25%"><img src="pictures/fish/shell.gif" width="130" alt="조개"><br><b>조개</b><br>오래 걸린 작업이 끝난 자리</td>
</tr>
</table>

**클수록** 메모리를 많이 쓰고, **주황색일수록** CPU를 많이 씁니다. 같은 앱은 떼로 다닙니다. 수면은 최근 CPU 그래프이고, 모래의 높이는 디스크가 찬 정도입니다.

### 지금 어떤 상태인지

<table>
<tr>
<td align="center" width="25%"><img src="pictures/fish/busy.gif" width="130" alt="주황색 물고기"><br><b>바쁨</b><br>CPU를 많이 쓰는 중</td>
<td align="center" width="25%"><img src="pictures/fish/nonstop.gif" width="130" alt="땀 흘리는 물고기"><br><b>계속 바쁨</b><br>5분 넘게 쉬지 않음</td>
<td align="center" width="25%"><img src="pictures/fish/orphan.gif" width="130" alt="등불을 든 물고기"><br><b>고아</b><br>띄운 프로그램이 먼저 꺼짐</td>
<td align="center" width="25%"><img src="pictures/fish/stopped.gif" width="130" alt="얼음에 갇힌 물고기"><br><b>멈춤</b><br><kbd>f</kbd>나 <kbd>Ctrl+Z</kbd>로 멈춘 것</td>
</tr>
<tr>
<td align="center" width="25%"><img src="pictures/fish/slow.gif" width="130" alt="거북이"><br><b>느리게</b><br>우선순위를 낮춰 도는 중</td>
<td align="center" width="25%"><img src="pictures/fish/waiting.gif" width="130" alt="복어"><br><b>기다림</b><br>대개 디스크</td>
<td align="center" width="25%"><img src="pictures/fish/zombie.gif" width="130" alt="물고기 뼈"><br><b>좀비</b><br>끝났는데 치워지지 않음</td>
<td align="center" width="25%"><img src="pictures/fish/awake.gif" width="130" alt="커피잔을 둔 물고기"><br><b>절전 막는 중</b><br>컴퓨터가 잠들지 않게 함</td>
</tr>
</table>

이름 옆에 노란 `+1.2GB`가 보이면 1분 사이에 메모리가 그만큼 늘었고 아직 늘고 있다는 뜻입니다.

## 왜 느릴까

<kbd>w</kbd>를 누르면 무엇이 모자라는지, 누가 쓰는지, 어떻게 하면 되는지 알려 줍니다.

![느린 이유와 그 프로그램](pictures/ko/why.png)

## 이것만 보기

물고기를 고르고 <kbd>o</kbd>를 누르거나, <kbd>o</kbd>를 먼저 누르고 이름, 포트, 폴더를 적습니다. 켤 때부터 정할 수도 있습니다. `bowltop --only claude,node`, 지금 폴더만 보려면 `--only .`입니다.

아직 안 켠 이름도 됩니다. 기다렸다가 켜지면 보여 주고, 끝나면 얼마나 걸렸는지와 지난번보다 빨라졌는지 알려 줍니다.

![빌드만 지켜보기](pictures/ko/only.gif)

## 지난 시간 보기

어항을 켜 두었다면 <kbd>r</kbd>로 여섯 시간 전까지의 어항을 다시 볼 수 있습니다. <kbd>Tab</kbd>은 바빴던 때로 바로 가고, <kbd>w</kbd>는 그때 왜 느렸는지 알려 줍니다. 파일로 남기지 않아서 어항을 끄면 사라집니다.

![바빴던 때로 돌아가기](pictures/ko/rewind.gif)

## 끄면 진짜로 꺼집니다

- 늘 먼저 묻고, 기본 선택은 **끄지 않기**입니다.
- 처음에는 종료를 부탁합니다. 안 꺼져서 <kbd>x</kbd>를 다시 눌렀을 때만 강제로 끕니다. 윈도우에서 창이 없는 프로그램은 부탁할 방법이 없어서 바로 꺼집니다.
- 시스템, 다른 사용자, 어항이 떠 있는 터미널은 건드릴 수 없습니다.
- 끄기 직전에 PID가 아직 같은 프로그램의 것인지 다시 확인합니다.
- 잘못 껐다면 <kbd>d</kbd>에서 고르고 <kbd>c</kbd>를 누르세요. 다시 켤 폴더와 명령이 복사됩니다.
- 멈추거나 느리게 해 둔 채로 창이 닫히면 어항이 원래대로 되돌립니다.

## 개인정보

**아무것도 컴퓨터 밖으로 나가지 않습니다.** 인터넷에 접속하지 않고, 사용 기록을 모으지 않으며, 본 것은 끌 때까지 메모리에만 둡니다. 프로세스를 읽는 것 말고 하는 일은 다섯입니다.

- 이 컴퓨터의 Docker에게 컨테이너 이름을 묻습니다.
- Codex가 `~/.codex/sessions`에 남기는 세션 기록의 끝에서 토큰과 한도 숫자만 읽습니다. 대화는 읽지 않습니다.
- 상태 줄 어항은 물고기 자리와 받은 context·한도 숫자를 작은 파일 하나에 적어 둡니다. 맥은 임시 폴더, 리눅스는 `/run/user`나 `~/.cache/bowltop`, 윈도우는 `%LOCALAPPDATA%\bowltop`입니다.
- 리눅스에서 `--udp`를 켰을 때만, 작은 도우미가 패킷의 주소, 포트, 길이를 보고 포트마다 몇 바이트인지 셉니다. 내용은 읽지 않습니다.
- 윈도우에서 `--awake`를 켰을 때만, 예약 작업이 `powercfg /requests`의 답을 `C:\Program Files\bowltop awake`에 적어 둡니다.

## 조작

마우스로 물고기, 목록의 줄, 아래쪽 안내를 눌러도 되고, 한글 키보드인 채로 눌러도 됩니다. <kbd>?</kbd>를 누르면 모두 나옵니다.

| 키 | |
|---|---|
| 방향키, <kbd>Tab</kbd>, 클릭 | 물고기 고르기 |
| <kbd>/</kbd> | 이름, 포트, PID, 폴더로 찾기. `고아`, `서버`, `메모리`, `인터넷`, `배터리` 같은 말도 됨 |
| <kbd>w</kbd> <kbd>o</kbd> <kbd>t</kbd> | 왜 느릴까, 이것만 보기, 프로세스 트리 |
| <kbd>r</kbd> <kbd>d</kbd> | 지난 시간 보기, 끝난 프로그램 |
| <kbd>x</kbd> <kbd>s</kbd> <kbd>f</kbd> | 끄기, 느리게, 잠깐 멈추기 (<kbd>s</kbd>와 <kbd>f</kbd>는 다시 누르면 되돌아감) |
| <kbd>b</kbd> <kbd>c</kbd> | 끝나면 알림, 폴더와 명령 복사 |
| 서버에서 <kbd>Enter</kbd> | 브라우저로 열기. ssh로 접속했다면 주소를 복사 |
| <kbd>+</kbd> <kbd>-</kbd> <kbd>n</kbd> <kbd>v</kbd> | 물고기 많이 적게, 이름 숨기기, 글자 숨기기 |
| <kbd>m</kbd>이나 빈 물 클릭 | 먹이 주기. 가까운 물고기가 와서 먹음 |

<details>
<summary>도움말 화면</summary>

![도움말 화면](pictures/ko/guide.png)

</details>

<details>
<summary>명령줄 옵션</summary>

| 옵션 | |
|---|---|
| `bowl 3000` | 켜자마자 찾기. 이름, 포트, 주소, PID, 폴더. `bowl node \| cat`처럼 이어 붙이면 글로만 나옴 |
| `--why` | 왜 느린지 글로만 알려 주고 끝냄 |
| `--photo` | 지금 모습 한 장만 찍고 끝냄 |
| `--saver` | 화면 보호기. 물고기만 보이고 아무 키나 누르면 끝남 |
| `--lang ko` | 화면 언어. `ko`나 `en`. 안 적으면 시스템 언어 |
| `--dots braille` | 물고기가 네모로 깨져 보일 때 |
| `--theme light` | 글자가 흐려서 안 보일 때. `light`나 `dark`. 안 적으면 터미널에 물어봄 |
| `--no-mouse` | 마우스를 터미널에 맡기기. 글자를 드래그해서 선택할 때 |
| `--every 5`, `--fps 8` | 덜 자주 그리기 |

</details>

## 상태 줄, 메뉴 막대, 트레이의 작은 어항

`--line claude`는 Claude Code 상태 줄에 두 줄짜리 어항을 넣습니다. 큰 물고기가 클로드이고 바쁠수록 주황색이 됩니다. 물 높이는 남은 context입니다. 클로드가 돌리는 명령은 작은 물고기, 포트를 연 서버는 게로 나타납니다. 빼려면 `--line claude off`입니다. macOS와 리눅스에서는 처음 켤 때 그 컴퓨터에서 만들기 때문에 리눅스에는 `gcc`가 있어야 합니다. 윈도우에서는 `uv tool install bowltop`이나 zip으로 설치하면 만들어진 것이 들어 있습니다. 윈도우에서는 Claude Code로만 확인했고, 아래의 다른 AI로는 아직 해 보지 않았습니다.

`--line agy`, `--line copilot`, `--line qwen`은 Antigravity CLI, Copilot CLI, Qwen Code에 같은 어항을 넣습니다. 돌리는 명령은 아직 안 보입니다. 각 도구의 설명대로 만들었습니다. 리눅스의 진짜 Qwen Code에서 그림이 나오는 것은 봤지만, 셋 다 맥에서는 아직 켜 보지 않았습니다.

큰 어항에서도 숫자가 보입니다. AI를 고르거나 <kbd>/</kbd>를 누르고 `ai`를 치면 남은 context와 쓴 한도가 나옵니다. 터미널에서 켠 Codex는 바로 되고, 나머지는 위의 상태 줄 어항을 켜야 합니다.

![상태 줄 어항, 다섯 배 빠르게](pictures/ko/line.gif)

`--bar`는 맥에서는 메뉴 막대에, 리눅스와 윈도우에서는 시계 옆 트레이에 작은 어항을 띄웁니다. 물 높이는 쓰고 있는 메모리이고, 물고기는 CPU를 가장 많이 쓰는 앱입니다. 맥에는 셋, 트레이에는 하나가 나옵니다. 터미널을 닫아도 남아 있습니다.

<img src="pictures/bar.png" width="560" alt="메뉴 막대 어항. 어두운 막대와 밝은 막대">

**노란 불은 남은 서버가 있다는 뜻입니다.** 띄운 프로그램은 꺼졌는데 혼자 계속 도는 서버입니다. 어항을 누르면 포트, 폴더, 켜진 지 얼마나 됐는지가 나오고, 브라우저로 열거나 끌 수 있습니다. 메뉴에는 가장 바쁜 앱도 나옵니다.

치우려면 메뉴 맨 아래의 '치우기'를 누릅니다. 리눅스와 윈도우에서는 `--bar off`로도 됩니다. 윈도우에서는 bowltop을 업그레이드하기 전에 먼저 치우세요. GNOME은 AppIndicator 확장이 있어야 트레이 아이콘이 보이고, 우분투에는 들어 있습니다.

맥에서는 `--line`과 `--bar` 모두 처음 쓸 때 Xcode 명령줄 도구가 필요합니다.

## 어디서 무엇이 되나

| | macOS | 리눅스 | 윈도우 |
|---|:-:|:-:|:-:|
| CPU, 메모리, 포트, 폴더 | ✓ | ✓ | ✓ |
| 끄기, 느리게, 멈추기, 고아 찾기 | ✓ | ✓ | ✓ |
| Docker 컨테이너 | ✓ | ✓ | ✓ |
| 알림 | ✓ | ✓ | ✓ |
| 디스크 사용 | ✓ | ✓ | ✓ |
| 인터넷 | ✓ | ✓ (기본 TCP, UDP는 `--udp`) | ✓ |
| 소리와 마이크 | ✓ | △ (가상 장치에서만 검증) | ✓ |
| GPU | ✓ | △ (실제 하드웨어 미검증) | ✓ |
| 절전을 막는 프로그램 | ✓ | ✓ | ✓ (`--awake`를 켜면) |
| 전력 | ✓ | – (CPU 전체 값만, 그것도 관리자에게만 알려 줌) | ✓ (윈도우 11, 어림값) |
| AI 상태 줄 | ✓ | ✓ | ✓ |
| 메뉴 막대나 트레이 | ✓ | △ (가상 화면에서만 검증) | ✓ |

✓ 지원 · △ 구현됨, 검증 예정 · – 미지원

**어디까지 돌려 봤나**

- **macOS**: bowltop을 개발하면서 날마다 쓰는 환경입니다(애플 M5 맥, macOS 27, 맥 기본 터미널). macOS 26에서도 테스트가 통과했습니다. 인텔 맥에서는 아직 써 보지 못했습니다.
- **리눅스**: 우분투에서 테스트가 통과했습니다. 실제 화면은 Xfce 데스크톱의 GNOME 터미널, Konsole, Xfce 터미널과 데비안, 알파인 컨테이너에서 봤습니다. 트레이는 GNOME, KDE Plasma, Xfce에서 써 봤습니다. 데스크톱은 모두 PC가 아니라 가상 화면에 띄운 것입니다.
- **윈도우**: 윈도우 11 PC의 Windows Terminal과 옛 콘솔 창에서 써 봤습니다. 트레이도 같은 PC에서 써 봤습니다. Windows Server 2025에서도 테스트가 통과했습니다.

리눅스의 인터넷 사용은 TCP만 셉니다. 영상 통화, 게임, 일부 브라우저 통신(HTTP/3)은 나오지 않습니다. 이것까지 세려면 `bowltop --udp`를 치세요. 작은 도우미를 만들고(`gcc` 필요) 직접 칠 `sudo setcap` 한 줄을 보여 줍니다. 그 권한은 bowltop이 아니라 도우미만 받습니다. `bowltop --udp off`로 지웁니다.

윈도우는 무엇이 절전을 막는지 관리자에게만 알려 줍니다. 보려면 `bowltop --awake`를 치고 한 번 허락하세요. 윈도우의 `powercfg /requests`만 실행하는 예약 작업이 생깁니다. bowltop은 아무 권한도 받지 않습니다. 윈도우가 프로그램의 경로만 알려 주므로, 같은 `python.exe`로 도는 스크립트가 여럿이면 아무 데도 표시하지 않습니다. `bowltop --awake off`로 지우고, bowltop을 지우기 전에도 먼저 치세요.

윈도우에서 프로그램별 전력은 `약 40W`처럼 나오는 어림값입니다. 윈도우 11이 알려 주는 CPU 전체 전력을 CPU 사용량대로 나눈 것입니다. CPU 사용량이 조금 오르내린 뒤부터 나오고, 가상 머신처럼 CPU가 알려 주지 않는 곳에서는 나오지 않습니다.

리눅스에서는 느리게 한 것을 되돌리는 데 대개 관리자 권한이 필요해서, 느리게 하기 전에 먼저 묻습니다.

Ghostty 1.2부터가 가장 곱고, 그다음은 iTerm 3.7부터입니다. 다른 터미널에서는 이 글의 화면 그림처럼 더 큼직한 네모로 나옵니다. 맨 위 그림과 동물마다 있는 작은 그림은 가장 고운 모양입니다.

## 자주 묻는 것

**어항 때문에 느려지지는 않나요?** 애플 M5에서 코어 하나의 7%쯤 씁니다. `ps`처럼 따로 부르는 것은 뺀 값입니다. `--every 5 --fps 8`을 붙이면 더 가벼워집니다.

**물고기가 깨진 네모로 보여요.** 터미널 글꼴에 그 글자가 없어서 그렇습니다. `--dots quarter`로 켜 보고, 그래도 깨지면 `--dots braille`로 켜세요.

**작업 관리자 대신 써도 되나요?** 느린 것, 잊은 것, 멈춘 것을 찾는 데는 됩니다. 모든 프로세스의 숫자를 표로 보고 싶다면 프로세스 목록을 보여 주는 도구가 낫습니다.

**왜 다 안 보이나요?** 볼 만한 것만 창 크기에 맞게 나옵니다. 나머지도 <kbd>/</kbd>로 찾을 수 있고, <kbd>+</kbd>를 누르면 더 나옵니다.

**어떻게 지우나요?** 상태 줄 어항을 켰다면 먼저 `bowltop --line claude off`를 치세요. 메뉴 막대나 트레이에 작은 어항이 있으면 그 메뉴에서 치웁니다. 그다음 `brew uninstall bowltop`이나 `uv tool uninstall bowltop`처럼 설치한 방법으로 지웁니다. `--line`과 `--bar`가 만든 것은 맥은 `~/Library/Application Support/bowltop`, 리눅스는 `~/.local/share/bowltop`, 윈도우는 `%LOCALAPPDATA%\bowltop`에 있고, 폴더째 지워도 됩니다.

## 개발

```bash
python3 -m unittest                                    # 직접 띄운 프로세스만 건드림
uv run tools/shot.py 화면.png 120x32 --keys "tab x"     # 화면을 그림으로
```

문제나 바라는 점은 [이슈](https://github.com/studysnack/bowltop/issues)로 알려 주세요. 코드를 고치려면 [`CONTRIBUTING.md`](CONTRIBUTING.md)와 [`AGENTS.md`](AGENTS.md)(둘 다 영어)를, 버전마다 바뀐 점은 [`CHANGELOG.md`](CHANGELOG.md)를 보세요.

[MIT 라이선스](LICENSE)
