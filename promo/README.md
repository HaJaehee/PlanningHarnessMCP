# 홍보 영상

PlanningHarnessMCP 홍보 영상(76초, 1920x1080, 60fps, 무음)의 소스입니다. 서버 패키지에는 들어가지 않습니다.

```bash
npm install
node render.mjs                                      # film.mp4 와 cues.csv
node render.mjs --blur 1 --from 20 --to 34 --out part.mp4   # 한 구간만 빠르게
node render.mjs --stills 14,29,58                    # stills/ 에 그 순간의 그림
```

Playwright(Chromium)와 ffmpeg가 있어야 합니다. 기본값은 모션 블러 때문에 프레임마다 8장을 그려 오래 걸립니다. 여러 구간을 `--from`, `--to`로 나눠 동시에 돌린 뒤 이어 붙여도 됩니다.

| 파일 | 내용 |
|---|---|
| `film.js` | 장면과 시간. 문구를 바꾸려면 여기서 고칩니다 |
| `film.css`, `film.html` | 화면 모양 |
| `scenario.json` | 영상이 따라가는 계획 |
| `capture_cards.py` | 그 계획을 실제 승인 페이지로 띄워 카드를 `cards.json`에 저장합니다. 승인 페이지 디자인이 바뀌면 다시 실행합니다 |
| `cues.csv` | 효과음을 넣을 시각(초) |

장면 전환은 120 BPM(한 박 0.5초)에 맞췄습니다. 배경음악도 120 BPM이면 박자가 맞습니다.
