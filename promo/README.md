# 홍보 영상

PlanningHarnessMCP 홍보 영상(78초, 1920x1080, 60fps)의 소스입니다. 서버 패키지에는 들어가지 않습니다.

```bash
npm install
node render.mjs                                      # 소리 없는 out/film.mp4 와 cues.csv
python3 sound.py                                     # 소리를 입힌 out/promo.mp4
node render.mjs --blur 1 --from 20 --to 34 --out part.mp4   # 한 구간만 빠르게 (out/part.mp4)
node render.mjs --stills 14,29,58                    # out/stills/ 에 그 순간의 그림
```

만든 파일은 모두 `out/`에 모이고 git에는 올라가지 않습니다. `--out`에 준 상대 경로도 `out/` 기준입니다.

Playwright(Chromium), ffmpeg, numpy가 있어야 합니다. 기본값은 모션 블러 때문에 프레임마다 8장을 그려 오래 걸립니다. 여러 구간을 `--from`, `--to`로 나눠 동시에 돌린 뒤 이어 붙여도 됩니다.

| 파일 | 내용 |
|---|---|
| `film.js` | 장면과 시간. 문구를 바꾸려면 여기서 고칩니다 |
| `film.css`, `film.html` | 화면 모양 |
| `scenario.json` | 영상이 따라가는 계획 |
| `capture_cards.py` | 그 계획을 실제 승인 페이지로 띄워 카드를 `cards.json`에 저장합니다. 승인 페이지 디자인이 바뀌면 다시 실행합니다 |
| `cues.csv` | 효과음이 들어가는 시각(초). `film.js`에서 나오므로 직접 고치지 않습니다 |
| `sound.py` | 배경음악과 효과음. 전부 계산으로 만들어 외부 음원이 없습니다. `--stems 폴더`를 주면 음악과 효과음을 따로 저장합니다 |

장면 전환과 음악은 120 BPM(한 박 0.5초)에 맞췄습니다. 장면을 옮기면 효과음은 `cues.csv`를 따라가지만, 음악은 `sound.py`의 `music()`에서 함께 옮겨야 합니다.
