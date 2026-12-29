# VideoAI

在自己電腦上跑的影片剪輯工具：自動粗剪、上字幕、改錯字、字卡、動畫、插入片段、做封面、輸出成品。免費，影片不會上傳。

## 安裝

需要 Windows 10 或 11、約 25 GB 空間。有 NVIDIA 顯示卡會快很多，沒有也能用。

**方法一：貼一行指令**

按「開始」搜尋 PowerShell 打開，貼上這行，按 Enter：

```powershell
irm https://raw.githubusercontent.com/jacknack901/VideoAI/main/install.ps1 | iex
```

裝好後桌面會出現「VideoAI 工作台」圖示。

**方法二：叫 Claude 安裝**

在自己電腦的 Claude Code 輸入：

```
幫我安裝 VideoAI：https://github.com/jacknack901/VideoAI
```

**選項**：在安裝指令前先貼其中一行。

| 指令 | 作用 |
|---|---|
| `$env:VIDEOAI_DIR = 'D:\VideoAI'` | 裝在別的位置 |
| `$env:VIDEOAI_NO_AI = '1'` | 不裝本機文字 AI，省約 11 GB |

## 更新

打開「VideoAI 工作台」，右上角出現「有新版」時按下去，再按「更新」。程式會自己關掉、更新、重新打開，通常一兩分鐘。

工作台沒有這個按鈕（2026 年 12 月 23 日以前安裝的），先關掉工作台的黑色視窗，再執行一次安裝指令。只要做這一次，之後就能用按鈕更新。

專案、品牌、設定、素材庫都會保留。更新前請先等粗剪和輸出完成。

## 第一次使用

1. 打開桌面的「VideoAI 工作台」。
2. 按「素材庫」，選你放音效和音樂的資料夾。
3. 開始新影片時，可以按「新增品牌」加上自己的 Logo。
4. 想讓 Claude 幫忙粗剪和改字幕，在剪輯器右邊的「Claude」安裝並登入自己的 Claude 帳號。登入後，所有要想、要看圖的功能都用 Claude Opus 5.6（要有可以用 Opus 的付費方案，會用到你方案的額度）。不登入也能用，會改用本機 AI。

## 用另一台電腦剪

主電腦開著，其他電腦用瀏覽器就能剪，不用另外安裝。

1. 在主電腦的工作台按「遠端連線」，設定密碼後開啟。Windows 防火牆詢問時，勾「私人網路」再允許。
2. 在另一台電腦的瀏覽器打開畫面上的網址，輸入密碼。

另一台打不開網址時，在主電腦執行「修復遠端連線.bat」。它會停用擋住 Python 的防火牆規則，並放行 9760 到 9799 給同一個網路和 Tailscale 的電腦。

在外面使用時，兩台都要裝 Tailscale。不要在路由器開放連接埠。同一個網路內的連線沒有加密，請不要在公用 Wi-Fi 直接使用。

## 移除

刪除安裝資料夾（預設在「影片\VideoAI」）和桌面圖示。資料夾裡有你的專案，要留的先搬走。

## 第三方元件

- 字型：饅頭黑體、Noto Sans CJK TC，SIL Open Font License 1.1（見 `fonts/OFL.txt`）
- 動畫：HyperFrames（Apache 2.0）、GSAP（GreenSock 標準授權）
- 安裝時另外下載：FFmpeg、faster-whisper、Ollama、rembg 等，各依其授權
- 選裝：Z-Image、ACE-Step 1.5、MiniMax H3、VoiceStudio。VoiceStudio 預設的 OmniVoice 模型不能商用；MiniMax H3 有地區和營收限制，使用前請看它的授權

## 偵測不到 Claude
這個軟體用的是 **Claude Code**，和 Claude 桌面版是兩個程式。裝過桌面版也要再裝它：剪輯器左邊「AI」→「安裝」，照視窗做就會裝好並登入。需要 Pro、Max 這類付費方案。
