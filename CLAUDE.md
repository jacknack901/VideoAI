# 給 Claude 的說明

## 使用者要求安裝或更新 VideoAI 時
只支援 Windows。
1. 先告訴使用者會裝什麼：Python 3.12、FFmpeg、VideoAI（約 12 GB），以及本機文字 AI Ollama（約 11 GB，可以不裝）。問要不要裝本機文字 AI、要裝在哪裡（預設「影片\VideoAI」）。
2. 用 PowerShell 執行下面的指令。會花 10 分鐘以上，請在背景執行並定期看輸出。

```powershell
$env:VIDEOAI_NO_START = '1'      # 裝好再請使用者自己打開
# $env:VIDEOAI_NO_AI = '1'       # 使用者不要本機文字 AI 時
# $env:VIDEOAI_DIR = 'D:\VideoAI'
irm https://raw.githubusercontent.com/jacknack901/VideoAI/main/install.ps1 | iex
```

3. 失敗時看最後的訊息，修好後重新執行同一個指令，它會接續。動畫工具的紀錄在 `tools\install.log`，測試結果在 `install_report.txt`。
4. 完成後，請使用者打開桌面的「VideoAI 工作台」。不要代替使用者登入 Claude 或輸入密碼。

更新用同一個指令。已經裝好的只會換程式和補套件，不會重新下載模型；更新前請使用者先關掉工作台的黑色視窗。使用者也可以自己在工作台按「有新版」更新。

更新不會動到 `projects`、`brands`、`config`、`素材庫`。

## 改程式時
### 程式
| 檔案 | 用途 |
|---|---|
| hub.py、editor/hub.html | 工作台 |
| roughcut.py | 語音辨識、粗剪、final_spans（決定最後播哪些片段） |
| subtitles.py | 字幕斷行與 ASS |
| proofread.py、fuzzy.py | 錯字、專有名詞、同音比對 |
| assets.py | 素材、去背、建議 |
| finish.py | 輸出成品，--short <id> 輸出精華短片 |
| studio.py | 風格、配樂、精華、檢查 |
| claude_pack.py | 「交給 Claude」的匯出、解析、套用、還原 |
| claude_call.py | 從軟體呼叫 Claude：背景執行 claude -p（拿掉 API 金鑰；找圖時開搜尋，封面和「想怎麼改」可以讀那個資料夾裡的圖，其他只傳文字），帳號 2 用 ~/.claude-videoai-2 |
| agent.py | 讓 Claude 自己動手：背景開 claude -p --restricted（只能讀寫那個資料夾、不能執行指令），用 MCP 接上這裡給的工具，它自己試、看、改到好。精華（reel._hands）、想怎麼改和粗剪、字卡、全部一次做（edit_ai._hands、JOBS）、封面（cover_ai._hands）都走這裡。talk 有值是接著同一段對話（talk.py），多開 WebSearch。工具在剪輯器裡執行，超過 110 秒先回「還在做」，叫它用 wait 接著等（Claude Code 等超過兩分鐘會自己往下做）。Claude Code 太舊會丟 Unsupported，改用原本一問一答的方法，兩條路都要能用。新的 AI 功能優先用這個做，工具要回報「結果」和「可以用 Read 看的圖」 |
| autocut.py | 照風格剪主影片（使用者要的是這個，不是精華）。job.json 的 style 有值（auto 或代號）時，roughcut.py 匯入完就用 headless 在背景開剪輯器跑任務 style，跟 AI 分頁的「照我的風格剪」一樣。直式：reel.make(main=True) 剪好 → lay 攤到主時間軸：edl_final.json 的 seq（照順序播的原片範圍）、seq_on（剪好當下留著的字）、mute、zoom，字變字卡（hl 是重點色）、畫面變素材。橫式：edit_ai 的全部一次做。有 seq 時片段由 roughcut.seq_spans 算（跟 seq_on 比，刪的扣掉、補的接回），同一秒原片只能出現一次。存 edl 時一定要保留這四個欄位（editor_server.SEQ）。預覽的靜音在 ai.js voiceTick，推近在 studioTick |
| longcut.py | 長片（素材 6 段以上、不是直式）的剪法，autocut 之前先問 fits：watch 每支看五格（躺著的 turn 只改檔頭旋轉、不重壓，放 work\\turn）→ gather 把直式的收進素材欄、不進長片 → notes 讀原片資料夾的筆記和圖 → missed 重聽有聲音卻沒有字的地方（說錯重講常藏在這裡）→ Claude 寫大綱和鏡頭清單（FORMAT，存 work\\long\\plan.json）→ knit（只剪掉不到 .9 秒停頓的接回去）→ check（6～18 分鐘、同一秒不重複、直式不能用、句子對齊到字）→ 看成品、把 spoken（成品講的話）唸一次、看 unused（完全沒用到的素材、講了沒放的話，以前漏掉過整個更衣室）→ apply 排到時間軸。字卡分重點（key：金色大字加音效）和一般（白字）。_split 是 2～3 格並排滑進來（over 的 split）。smooth 把接點修順：蓋上的畫面離接點不到半秒就移到接上，沒蓋住的跳接隔段推近（zoom），apply 最後一定會跑。placements 的 anim_in、anim_out 是 none 時輸出直接切，不可以淡入（後面的人會透出來跳一下）。/api/claude_run 的 long_apply 直接套用寫好的 plan.json，不問 Claude |
| polish.py | 剪完的收尾，都在本機算。tighten 看音量收停頓（超過 .9 秒收成 .5；半秒左右的停頓不要剪，剪太碎站長說聽起來不順，只動有 seq 的），recheck 用 ears.cut_audio 整支重聽、跟字幕用拼音逐字比（兩種聽法都一樣才算），mend 把重聽發現的重複和口誤交給 Claude 判斷，cut_out 剪在停頓上（剪掉的字旁邊要還留著一份才准剪），再聽一次，變差就退回；check_all 是重聽加修，tell 是給使用者看的話。longcut 剪完一定會跑；手動是任務 polish（檢查剪接的按鈕）。手動剪字之後也要跑一次：剪掉的常常是真的字（變、呢），看字幕看不出來 |
| steady.py | 量畫面晃不晃：一格一格比整個畫面的移動和旋轉，扣掉慢慢移的，剩下的是抖（JIT）和甩（SWING），記在 work\\shake。Claude 看的是靜止的總覽圖，看不出晃，所以 longcut 會把 calm（穩的秒數）寫進提示，check 會擋掉 shaky 超過 1.15 的實景和 over；改三次還有就 drop_shaky。講話的不擋。門檻是用站長說晃的兩支訂的 |
| bilingual.py | 英文字幕：make 請 Claude 照意思重新斷行＋翻譯（中文的字不准改，對不上就重問），apply 用 difflib 對回每個字 → subs.json 的 _breaks、_joins、_en（{開頭的字: {zh, en}}）、_en_on。中文改過（zh 不同）那行就不顯示英文，missing 只補那幾行。大小和位置在 subtitles.EN，預覽（#ovlE）和輸出（write_ass 的 En）共用。只放在主影片 |
| ears.py | Claude 的耳朵：listen 重新聽原片一段（temperature 一定要 0，不然會整段亂編，用站長的真聲音比過；幾種聽法並列給 Claude 判斷，另開程式跑 Whisper，結果記在 work\ears）、cut_audio 聽成品、write 把那幾秒的逐字稿換掉（句子編號會重編，state、seq_on、corrections 一起搬）、holes 匯入時自動補聽。phrases.json 會變，剪輯器用 auto_sync 重讀 |
| 想怎麼改的工具（edit_ai._hands） | look、footage、source 看；listen、transcript 聽和改字；apply 指令；shots 整支鏡頭清單重排（autocut.set_shots，存成 seq）；versions、go_back、reset。reset 用這次對話開始時的 snapshot，不靠硬碟備份。備份要有 _ok 或 edl_final.json 才算完整（claude_pack._stack），刪備份一律走 _drop |
| styles.py | 剪輯風格（config\styles.json，使用者自己的，不進公開版）。learn：measure 量每一刀、sheet 拼總覽（用 FFmpeg 取圖，OpenCV 讀不到 AV1）→ Claude 寫成 guide。project 挑這支影片用哪一種，記在 work\style.json。edit_text 給粗剪、字卡、全部一次做、想怎麼改；text 給 reel.make(style=…) |
| 照風格剪成片（reel.py） | make 的 style 有值時走這條：parts 可以是 {"clip","s","e","mute","zoom"} 直接挑原始鏡頭，texts 是自己寫的字幕（記原片時間），gfx 用 part 或 at，beat 是對拍（_beats）。存在 shorts.json 的 cut、mute、zoom、texts。tidy 用 raw（不拿掉短鏡頭），framing、exposed 用 near=20（換鏡頭不算跳接），reel.js 的 reFrm、reMute 要一起改。只有 agent 這條路，舊的 Claude Code 不能用 |
| 快速和慢慢做（claude_call.fast） | config\claude.json 的 speed：auto（預設）是對話和改封面走 talk.py、一鍵按鈕走快速；quick 全部快速；deep 全部慢慢做。舊設定裡的 fast 當作 auto。快速：claude_call.see 把圖直接附在訊息裡，一次寫完 → 套用 → 看一次修一次（edit_ai.run_fast、reel._hands 的 quick、cover_ai._fast 三張同時）。Claude 要聽、要看原片就回 ```need，軟體查好再問一次；換鏡頭用 ```shots、改逐字稿 ```script、記喜好 ```remember。deep 才走 agent.py。慢的原因是來回次數，不是模型：新功能先做快速版，能一次給的圖和資料就一次給。工具回傳的圖由 agent.pics 直接附上 |
| talk.py | 對話跟在 Claude 對話裡一樣：一支影片是同一段對話（claude -p --session-id 開、--resume 接），代號在 work\claude\talk.json。換帳號時 bring 把紀錄（projects\*\<代號>.jsonl）帶到另一個帳號的資料夾；接不回（agent.Lost）或讀到 FULL 那麼長就開新的一段，帶著 chat.json、筆記.md、別支影片說過的話（elsewhere）。接著說的時候只傳 news（資料跟上次的差別），規則不重送。書桌是 work\claude\desk，cwd 固定在這裡，不可以改（對話紀錄跟資料夾綁在一起）。run_code 執行它寫的 Python，一定先過 editor_server.code_gate（畫面 clAllow，/api/claude_allow，遠端不能按），不可以改成預設允許。add_file 走 media.take_in。封面工具 cover_open、cover_draw…直接在對話裡畫，封面頁的「請 Claude 改這張」也走這裡（edit_ai.run 的 cover）。它做不到的事：先來這裡或 media.py 加工具 |
| review.py、editor/review.js | 檢查剪接：剪掉的、可能還要剪的、停太久的，在本機算分數（score ≥ .6 才列進「要你看的」），Claude 粗剪時寫的理由和 ? 拿不準的行在 claude\why.json（sig 對不上就不用）。看過的在 work\review.json |
| learn.py | 使用者改過 AI 剪接的地方。基準是 work\ai_base.json（AI 存過 edl 之後，使用者第一次存檔前記下），差別就是 lessons；text 放進每個剪接提示；時間軸上剪的（cuts、extra）也算；things 記 AI 放的字卡和畫面原本的樣子（work\ai_items.json），被拿掉、改字就是教訓，AI 要改之前 claude_pack.backup 會先收起來；said 是他跟 Claude 說過的話（chat.json）。distill 在輸出成品時請 Claude 歸納成規則存進 taste，跟現在做法相反的舊規則會改寫。AI 改 edl_final.json 時 _saved_by 一定不可以寫 "transcript editor"，不然會把 AI 做的當成使用者的 |
| teaser.py | 開頭預告：一次問三種剪法（work\teaser.json），用 insert 標記（teaser 欄）放最前面，字幕畫在切好的小影片上。輸出時 ready 用原片重做（美顏、調色、B 站簡體），一定要在切正片之前叫 |
| voicecut.py、editor/sound.js 的 JV | 預覽播的人聲：make 從 proxy.mp4 把片段接成一整條 wav（接點交疊和輸出的 roughcut._joined 一樣，存 work\_voicecut），/api/voicecut 做、/voicecut?k= 播。有這一條時主影片靜音、畫面跟著 JV.el 的時間走（jvTick），還沒做好、看原始素材、試聽單句時才用主影片自己的聲音。gains 把每段原片的講話音量拉平（最多加 6、減 4 dB），預覽和輸出共用。改接法要兩邊一起改，改完用同一段比對（應該差 0 毫秒、0 dB） |
| editor/mobile.js、mobile.css | 手機版面，跟電腦版同一頁、同一套剪接和存檔（mobile.js 最後載入，手機才加上 html.mob，樣式每一條都以 .mob 開頭，不影響電腦）。分頁 MV：txt 剪片（自己畫的一行一句，改字走 saveCap、剪走 dropWords）、cl、tl、more，panel 是原本左邊的分頁。電腦版新增分頁會自動出現在「更多」。?m=1 強制手機版、?m=0 電腦版。時間軸：滑是捲動，點才是選取（擋掉原本的 pointerdown，放開時再補送），選到的才能拖。iPhone 的 volume 不能改，配樂和人聲改走 WebAudio；聲音要手指點過才能播（first、kick）。輸入框一定要 16px 以上，不然 iPhone 會放大。工作台的手機樣式在 hub.html 最後一段 @media，方塊圖是 /api/qr |
| sfx.py、editor/sound.js | 音效整理：合輯照整秒切出來的檔案，前面有空白、頭尾混到隔壁檔案。build 做一份乾淨的（config\sfx，index.json），lead 是要提早多少重音才會落在標記上。所有要播或混音效的地方都要用 sfx.get(檔案)（輸出）、/asset?fx=1（預覽），不可以直接用原檔。時間軸播放是 snxTick，用成品時間算，不可以用原片時間比大小（照風格剪的影片是跳著播的）。改算法 VER 加 1 |
| taste.py | 剪輯師的喜好（config\taste.json，* 是每個品牌）。Claude 用 remember 工具自己記，使用者在「設定」看和改。提示裡都要加 taste.text(品牌) |
| brain.py | 軟體裡要想、要看圖的事都走這裡，只用真的 Claude（Opus 5.6）。裝了 Claude Code 就不可以退回本機 AI 或用規則頂替：沒登入、用量到上限、出錯都丟 NoClaude，呼叫的地方不要吞掉，讓使用者看到原因。完全沒裝 Claude Code 的人才用本機 Ollama。proofread.ask、assets.ask_vision、studio.ask_json 會先問它。要用 AI 的功能開頭叫 brain.need()。新功能要用 AI 就呼叫這些，不要直接叫 Ollama |
| motion.py | B 畫面動畫：num、rank、bars、list |
| cover.py | 封面與封面風格字卡。版型在 TPLS、render_tpl（spec.tpl），主標的空格是換行，spec.num 是天價數字，spec.more 是其他商品 |
| eyes.py | Claude 的眼睛：用電腦本來就有的 Edge 或 Chrome 在背景開網頁截圖（自己講 DevTools 協定，不用另外裝）。safe_html 會拿掉 HTML 裡的程式碼和外部網址，film 把 CSS 動畫一格一格拍成透明 WebM |
| cover_ai.py | Claude 設計封面：gather 準備圖（畫面、去背、商品、插入片段）→ make 設計 3 張 → _polish 看成品再修。revise 是「請 Claude 改這張」。每張在 work\covers\ai\<代號>，spec.ai=True，字在 spec.texts（元素的 data-t）。revise（請 Claude 改這張）：他的話放最前面和最後面，帶著這張一路以來說過的（spec.asks），先拆成清單再改，改完只檢查「他說的做到了沒」（VERIFY），不可以再加「藝術總監」式的第二輪，以前就是這樣把他要的改回去。結果在 spec.reply、spec.done。圖不夠時 Claude 回 ```need 要秒數 |
| cover_pics.py | 封面的圖：times 從他的話裡找秒數（成品時間，跟剪輯器時間軸一樣），shot 抓那一秒的原畫質＋去背（person，兩個模型合起來）＋沒有人的背景（plate，固定鏡頭才有），beautify 是照片版美顏，sheet 是整支影片總覽，ref 是他附的圖（covers\ref）。他指定的畫面一定要用到，沒用到會被軟體抓出來 |
| media.py | 聲音和影像的小工具，Claude 和介面共用：take 從影片只取聲音（跳過開頭沒聲音的地方、可以指定成品第幾秒進來，前面直接補安靜），hear、tell 聽出拍子和變大聲的地方給 Claude 看，spot 把成品秒數換成原片位置，craft 做回答裡的 ```ffmpeg 區塊（args 只准讀指定的素材，新增參數要想過能不能讀到別的檔案），text 是放進提示的規則。指令 B 是配樂、T 是只取聲音，C A P H Z I 可以寫 @成品秒數（有 shots 時等鏡頭排好才放，見 edit_ai._do 的 late）。Claude 說「做不到」通常是缺工具：先來這裡補，不要只改提示 |
| edit_ai.py | 「想怎麼改」：Look 在背景打開剪輯器拍畫面（HOOK 會擋掉所有存檔），run 是看 → 改 → 套用 → 檢查改過的地方，最多再修一次。對話記在 work\claude\chat.json。登入 Claude 後每一句都走這裡，不再先用關鍵字規則 |
| cover_pro.py | 專業風封面版型（實拍不模糊、平塗色塊、不加框和白邊）。新增：寫 t_代號(X)，再加 NAMES、DEF。底色在 PAL，spec.pal |
| automarks.py、brand_id.py、learn.py | 品牌標籤、品牌判斷、學習 |
| ai_tools.py | 本機 AI 工具的安裝、啟動、呼叫：HyperFrames、ComfyUI（Z-Image、ACE-Step 1.5、MiniMax H3）、VoiceStudio |
| aigen.py | 專案端：排隊製作圖片、影片、配樂、動畫、配音，輸出時換聲音（voice_filters） |
| hyper.py、hf_templates | HyperFrames 動畫範本。anim.js（綜藝）和 anim_pro.js（專業）是畫面和動作，預覽和輸出共用。專業的代號要列在 hyper.PRO |
| music.py | 一鍵配樂：index 在本機聽每首的快慢強弱（記在 config\music_index.json），plan 請 Claude 分章節選曲（沒登入用 local），再用 dj.arrange 排成接得順的歌單；timeline、place 把章節換算成成品時間 |
| dj.py | DJ 混音：study 抓拍子、重拍、調性、可重播的位置（記在 config\dj_index.json，改算法要把 VER 加 1），layout 排換歌點和變速，render 混成一條 work\mix\<代號>.m4a。預覽（/api/mix、/mixfile）和輸出（finish.py）都用這一條，代號由內容算出來，一樣就不重混 |
| posts.py | 發佈文案：各平台的標題、內文、標籤、章節。字數和標籤上限在 PLAT，寫法在 RULES（平台改規定時改這裡）。結果在 work\post.json，固定內容在 config\post.json（依品牌）。介面在 ai.js 的 PO。B 站是 bl：全部簡體（cover.sc），標籤分開貼，cmt 是置頂留言（章節放這裡），zone 是建議分區，LEAD、ABS、BAIT_SC 是導流、絕對字眼、騙互動的檢查，畫面是 ai.js 的 poBili |
| reel.py | 一鍵精華短影音：Claude 挑句子、排順序、設計每張畫面（HTML）→ look 量排版 → film 拍成透明動畫（只拍前 1.4 秒，之後停住）→ finish.py --short <id> --preview 出試片 → Claude 看試片再修 → 排進輸出。每支在 work\reels\<代號>，清單在 shorts.json（reel 是真，parts 是好幾段原片時間）。總長 58 秒內（YouTube 規定超過 1 分鐘又收到音樂版權聲明會被封鎖）。_gaze 找人沒看鏡頭的句子（work\reel_face.json），那些地方一定要蓋住。finish.py 看到 reel 就不用長片的字卡、素材、插入、片頭和結尾卡，layers 疊畫面，結尾引導是 _ins_cta.mp4 |
| 精華的接點（reel.py） | tidy：沒字的碎片拿掉、只剪掉一點停頓的接回去、畫面拉到接點上（以前會閃出上一段的尾巴 0.1～0.2 秒）。exposed 找人露出來的跳接。framing：看得到人的連續一段用同一個位置，跳接才推近。track：用 yunet 一秒看 6 格，裁切跟著人走。layers：滿版畫面 SLIDE 秒滑進滑出，在接點前就蓋好。前端 reel.js 的 reFrm、reSlide、reAt 要一起改 |
| reel_edit.py、editor/reel.js | 精華短影音的編輯器（左邊「精華」→ 編輯），都在本機算，不用 AI。open_ 把 shorts.json 的 parts 攤成一句一句（cur 是現在用的範圍、words 是整句的字），save 存回 shorts.json 和 plan.json 並記 edited（第一次改之前的樣子在 orig.json），畫面等輸出時才拍（finish.py 呼叫 ready，拍過的不重拍），做好記 fresh。sync 把改過的結果換回行號和 trim，之後請 Claude 改才接得上。前端的畫面是 sandbox iframe，時間用動畫的 currentTime 控制；位置和大小寫在元素的 translate、scale。字幕改字只存在這支的 fix |
| bili.py | 輸出 B 站版影片：finish.py --bili（--both 是原版做完接著做 B 站版），成品是 output\B站版_*.mp4，不動原版。begin() 把 cover.LOC.sc 設成 "c"，之後字卡、動畫都用簡體字型，只換字不換詞。帳號圖示、結尾卡、IG 圖片預設不放，選擇記在 config\bili.json（依品牌）。只在 B 站版剪掉的話記在 work\bili.json 的 skip（原片時間，輸出時加進 edl 的 cuts），ads 是 Claude 找到的導流段落（find）。動畫重做成簡體放在 work\motion\bili。新增會畫字的功能時，文字要過 cover.loc，字型要有簡體的 |
| B 站封面 | layout 是 bili：cover.render 一次出 16:9 和 4:3（檔名多 _43，cover.pair43）。版型兩張各自排版，Claude 設計的是從中間裁，規則在 cover_ai 的 BILI、SAFE。畫的時候 cover.LOC.sc 是真，字型換成 cover_pro.FONTS_SC、eyes.FONT_SC（原本的粗明、饅頭黑、手寫都缺簡體字），版型裡寫死的字用 cover.loc 轉 |
| color.py | 調色：風格在 LOOKS（一行一種）；PACK 是別人調好的色彩表，順序對應 fx\looks.bin，授權在 fx\LICENSES.txt（CC BY-SA 4.0，來源要留著），每種算成 33 格色彩表。預覽（/lut）和輸出（work\_look.cube）用同一份。suggest 看畫面推薦，fix 自動校正，都不用 AI。使用者的 .cube 在素材庫\LUT，代號 u:檔名 |
| beauty.py | 美顏、美型、美妝：項目在 KEYS（分 skin、shape、make 三類，最小值 -100 的可以往兩邊調），顏色在 COLORS，一鍵在 PRESETS。track 用 fx\yunet.onnx 找臉、fx\facemesh.onnx 抓 478 點，一秒 30 次，記在 work\faces.json 和 faces.bin（改算法 VER 加 1）。shapes 是遮罩、brushes 是變形、shade 是顏色，render 直接從原片切有臉的片段，切和美顏一次做完，結果留在 work\segs_face（沒有臉的由 roughcut.render 照平常切）。y4 是補掉小黑點的小圖（closing，紅色那層反過來），nose 遮罩是留給鼻孔和鼻翼的 |
| native/beauty_fast.c | 美顏的快速版（shade、加回去和變形），編成 fx\beauty_fast.dll，beauty.lib() 載入。載不進來或沒有 AVX2 就用 beauty.py 的 numpy 版。公式要跟 beauty.py、fx.js 一起改，改完執行 python native/build.py（要 pip install ziglang）。VIDEOAI_SLOW_BEAUTY=1 強制用慢速版，拿來比對 |
| appwin.py、editor/app.js | 獨立視窗：用 Edge 或 Chrome 的 --app 開，設定放在 LOCALAPPDATA\\VideoAI\\window，VIDEOAI_TAB=1 改用一般分頁。app.js 工作台和剪輯器共用：右鍵選單 vaMenu（內容由各畫面的 vaCtx(e) 給）、擋掉瀏覽器自己的快速鍵、外面的連結走 /api/open_url 用平常的瀏覽器開。打字的框留系統的右鍵選單 |
| editor/bin.js、binlib.py | 素材欄 #bin：在「我的素材」分頁時住在分頁裡，其他分頁時住在 #dock（bPos 搬家）。拖出去的內容在 window.DRAGB，種類 a 素材、l 素材庫、s 音效、m 配樂，放下走 binDrop。原本的素材卡片（.acard）只在「改名、說明、去背」時出現一張（binEdit）。素材庫的檔案由 /api/asset_lib 放一份進專案 |
| 時間軸換順序（bin.js 的 mvStart、clipMove） | 換完存成 edl_final.json 的 seq（editor_server.set_order，/api/order），seq_on 是當下留著的每個字，insert_after 和 extra 清掉、cuts 留著。同一秒原片只能出現一次。/api/order 的 back 用來復原 |
| 左右鏡像 | studio.json 的 flip [[c,s,e]]（原片秒數），輸出是 studio.flip_filter，預覽在 studioTick。只套主影片，精華不套 |
| findfile.py | 把影片拖進工作台時，用檔名、大小、時間找出原本的位置 |
| frame.py | 成品是直的還是橫的（tall、kind），所有地方都問這裡，不可以看 clips[0]。選長片一定是 16:9。橫直混拍時每段素材用 fit 放進同一個畫面：直的放進橫式是完整顯示、左右模糊補滿，橫的放進直式是裁成滿版。工作檔（proxy.json 的 frame）、輸出（roughcut.render）、預告都用它；美顏先放進畫面再做（beauty.render 的 src），臉的位置才對得上 |
| 手機影片的旋轉和 HDR | 方向寫在檔案的旋轉裡，clips.json 的 w、h 一律是轉好之後的，rot 是原本記的度數（ffprobe 的 rotation）。CPU 解碼會自己轉，顯示卡整張留在顯示卡裡的路不會轉：要 -noautorotate 加 frame.turn。hdr 是 iPhone 的 HLG，frame.fit 最後會轉成一般顏色。舊專案由 roughcut.fix_rot 補（只補旋轉，不改顏色） |
| pieces.py | 最後合成分段同時做：在片段接點切開，每段先算好幾格，做完無損接起來。聲音另外做一條。失敗時 finish.py 改回一次做完。VIDEOAI_PIECES=1 強制一次做完，拿來比對（每一格都要一樣） |
| editor/fx.js | 調色和美顏的即時預覽（WebGL2，蓋在 #v 上的 #fx）和介面。faceMasks、faceBrushes、face shader 對應 beauty.py 的 shapes、brushes、shade，公式要一起改 |
| sakuga.py、editor/sakuga.js | 素材的「動畫片段」：用 Sakugabooru 公開 API 搜尋（/tag.json、/post.json），使用者挑一支、選秒數才下載，存進素材庫\動畫片段（來源記在來源.json）。中文作品名對照在 NAMES。不要讓 Claude 去抓這個網站（robots.txt 不收），不做批次下載，只顯示 rating:s |
| anime_name.py | 中文動畫名 → 官方英文名、羅馬拼音、日文名：對照表（sakuga.NAMES）→ 中文維基百科找日文名 → AniList 核對 → 最後才問 Claude，答案也要 AniList 對得上。結果記在 config\anime_names.json。只查使用者打的，不做大量下載 |
| safe.py | 短影音安全範圍（1080×1920：上 288、下 672、左 120、右 192）。直式影片的字幕、字卡、圖片、動畫、固定圖示都用它。editor/fixed.js 的 SAFE、safeBox、safeEdge 要一起改 |
| fixed.py、editor/fixed.js | 固定圖示（角落的 Logo、帳號）。每支都放的記在 brand.json 的 fixed（沒有時沿用舊的 logo、overlays），只有這支的記在 work\fixed.json，off 是這支不放的。位置是角落＋離邊的距離，單位都是畫面寬度；fiCss 和 fixed.overlay 要一起改 |
| 品牌結尾（automarks.endmark、ctamark） | 長片自動加，每個品牌自己的。結尾影片是 brands\\<品牌>\\ 的 endcard.long（要是影片），變成 marks.json 的 insert（id 是 endcard，end 是真：永遠在最後面，不看 c、t，每個算插入時間的地方都要認 end）。按鈕動畫是 endcard.cta {file, match, lead}（透明 webm，聲音已經在裡面），放在最後一分鐘最後一次講到「訂閱」的地方，placements 的 source 是 brand。使用者刪掉就不再加。YouTube 片尾最長 20 秒，影片空位要留給站方的元素，不可以放字。B 站版跟著「結尾卡」一起拿掉 |
| onejob.py | 同一支影片一次只輸出一個（work\_export.lock，程式結束自己放開）；edited 是最後修改時間，用來判斷成品是不是舊的。輸出不卡住的東西也在這裡：awake（不讓電腦睡著）、run（ffmpeg 超時就停）、Progress（整體進度）、found（找到別的程式開的輸出） |
| insert.py | 插入片段：迷因、動畫、圖片。上網抓、迷因庫、點子（do_ideas）、輸出（render_clip） |
| cards.py | 特殊字卡（s_ 開頭）的畫法。新增樣式要同時改 cards.STYLES 和 index.html 的 STY_ZH |
| pick.py | 長影片選片段：縮圖、鏡頭、波形、辨識說話內容、切片段 |
| vcut.py | 影片去背（key 綠幕純色、person 真人 RVM、object 和 anime ISNet）。用另一個程式跑，顯示卡版 onnxruntime 裝在 tools\ort_gpu，模型在 models\vcut。結果是透明 webm，在 work\asset_cut。讀素材檔案要先過 vcut.live()，去背過的會多 cutv。介面是 ai.js 的 vcRow、vcSet |
| bgmskip.py | 背景音樂避開的地方。ranges 算成品時間的範圍（插入和蓋上去的影片有聲音、studio.json 的 bgm_mute），filt 給 ffmpeg，預覽是 ai.js 的 bsRanges、bsGate，要一起改。heard 量素材有沒有聲音，記在 work\bgm_skip.json。scan 用 fx\music.onnx（CED-tiny）找原片的音樂，只在使用者按按鈕時跑。lifts、lift_filt 是反過來：現場聲音關掉 2 秒以上的段落音樂放大 LIFT 倍（studio.json 的 bgm_lift），預覽是 ai.js 的 bsLifts、bsLift |
| quick.py | 讓剪輯器順的部分：狀態快取（cached）、去背圖小圖、超過 760p 影片的預覽小影片（work\asset_pv，網址加 pv=1）。輸出一律用原檔。每個請求都會跑到的地方不要直接查硬碟或 AI 狀態 |
| editor/ui.css、ui.js、layout.js | 版面。左邊在 ui.js 的 GROUPS，照剪片順序：開始（代號是 ai）、剪接、字幕、素材、字卡、聲音、畫面、精華、發佈、設定。新功能加進對應那一步的 t，不要加到最外層，也不要再堆回「開始」。右邊是 layout.js 的「Claude｜內容設定」，對話（askIn、askOut、clBox）固定在右邊，不在 studioPane 裡。renderClaude 產生的東西由 layout.js 分到右邊、開始、設定。「開始」的進度在 homeRows，加了新步驟要補一列。顏色、按鈕、間距的規則寫在 ui.css 開頭 |
| editor/ai.js | 上面這些功能的介面（素材的 AI 產生、動畫、配音、AI 作曲），在 index.html 之後載入 |

## 遠端連線（remote.py、editor/remote.js）
- 工作台和剪輯器只聽 127.0.0.1。打開遠端連線後，remote.py 另外開有密碼的入口：本機連接埠 +1000（工作台 9760、剪輯器 9765 起），只收區域網路和 Tailscale 的位址。
- 會在主電腦開視窗的 API 都列在 remote.BLOCK，新增這類功能要加進去，並在 remote.js 給遠端的替代做法。
- 設定在 config\\remote.json（密碼只存雜湊），上傳的影片在 uploads\\日期。
- 同一支影片一次只有一個畫面能編輯：editor_server.presence。stale：離開時別的畫面改過，回來要先重新載入（409 或 stale）。外部程式要改剪接時先 take，改完至少再等 5 秒才 leave。舊畫面的存檔會收到 409。

## 給別人用的版本
- python build_dist.py 輸出資料夾 GitHub帳號 倉庫名：產生不含個人資料的版本，最後會列出掃到的個人字眼，要是空的才能發佈。
- 發佈位置：https://github.com/jacknack901/VideoAI（公開，main 分支）。要先經使用者同意才能推送。
- setup_all.py 是安裝和更新程式，dist_src 是 install.ps1、README、CLAUDE.md 的原稿。
- update.py：工作台右上角「檢查更新／有新版」。比對自己的 version.json 和 GitHub 上的，按更新會關掉工作台、下載 main.zip、跑 setup_all.py（已裝好的只換程式和補套件）、再打開。發佈前把這次的內容寫在 dist_src\changes.txt 最上面的「== 這次」。
- 素材庫位置用 studio.library_root()，不要寫死 H 槽。品牌可以在工作台新增。

## 資料（work 資料夾）
- phrases.json：逐字稿，每個字有 c（第幾段素材）、s、e、t。
- edl_final.json：state（字的去留）、insert_after（句子順序）、extra（補回）、cuts（時間軸剪掉的範圍，最後才扣）、splits（切開的位置）、nocut。
- corrections.json：改字，優先順序 memory < glossary < ai < manual。
- subs.json：字幕行設定，_breaks 與 _joins 是手動斷行。
- studio.json：look 風格、adj 微調（amt 是風格強度）、beauty 美顏（項目見 beauty.KEYS，who 是 all 或 main）、punch、bgm…
- marks.json：字卡、音效、標籤、片頭。placements.json：素材位置。
- claude\out.txt：放進 Claude 的回答，剪輯器會自動讀出來等使用者按套用。claude\undo：每次套用前的備份，最多 10 步。
- config\claude.json：選用的帳號與思考程度。config\claude_usage.json：用量紀錄。
- marks.json 的 kind=insert：主影片停住播一段（key 是素材、ss 從第幾秒、dur、vol、sfx）。finish.py 把主體切開後用 concat 接起來。時間軸畫的是成品時間（插入會把後面往後推）：index.html 的 e2d、d2e、nowD、seekD 換算，存檔的 c、t 和 et 仍然只算主影片。播放狀態在 INS。標記的 o 是插入片段的先後（插在同一個位置時用），移動一律走 insMove。
- 從電腦拖檔案進來走 importAll → /api/asset_upload（圖片影片進素材資料夾，聲音進素材庫的「我的音效」「BGM\我的音樂」）。拖到時間軸走 dropAim、dropPut：影片軌是 insAdd，其他軌是 coverAdd。同一個素材蓋第二次會另外記一份（assets.json 的 dup_of，檔案在 work\asset_dup，清單不顯示）。raw 是還沒讓 AI 看過的素材。
- placements.json 的 vol、duck：蓋在畫面上的影片原音，和講話聲音剩多少。
- work\ai\src_<id>：選片段用的長影片來源（同名檔案是原檔，資料夾是分析結果），使用者可以在插入視窗刪除。
- YouTube 網址不做直接下載（違反 YouTube 條款），由使用者自己存檔再丟進來。
- 加字卡的入口都走 ai.js 的 openCard（打字後當場選一般、特殊字卡或動畫）。新增動畫：anim.js 加畫法、hyper.T 加欄位、hf_templates 放縮圖 t_<代號>.webp。
- placements.json 的 hide_sub：字幕改成動畫時，藏起那句字幕。
- voice.json：配音。mode 是 replace（換掉 c、s 到 e 的原音）或 over（旁白）。聲音檔在 work\voice。
- ai\list.json：AI 產生、還沒放進影片的圖片和影片。放上去之後會複製到素材資料夾。
- studio.json 的 bgm_skip（總開關，預設開）、bgm_mute [{id,c,s,e,auto}]（原片秒數，auto 是找出來的）。marks、placements 的 bgm=on 是這一段照樣播。
- assets.json 的 vcut：影片去背 {on, mode, used, file}，path 仍是原檔。cutv 是畫面透明但有原音、能選從第幾秒的影片，跟 alpha（動畫）不同。
- assets.json 裡 alpha 是透明動畫（輸出要用 libvpx-vp9 解碼），hf 是動畫的範本和文字，claude 表示 Claude 做的。
- config\ai_tools.json：工具裝在哪個磁碟（dir）、各品牌用的聲音。安裝紀錄是該資料夾的 install.log，ComfyUI 紀錄是 comfy.log。
- ai_music：AI 配樂，路徑以「AI配樂\」開頭，用 studio.sound_path 換成真正位置。
- claude_pack.TASKS 定義每個按鈕（rough、fix、first、card、short、full、ask）要送的規則和允許的指令。新增指令要同時改 RULE、parse、apply。ask 另外會送「時間軸」清單（on_timeline，順序存在 claude\items_order.json），X、E、M 用那個編號刪、改、移；Z 是音效、I 是插入。N（缺圖）在 ask 會併進 needs.json，結果框（clResult、needBox2）補一張圖就放到每一處。
- webimg.py：ask 裡的 N 會上網找圖。Claude 開 WebSearch、WebFetch 列候選網址，這裡下載（另外免費查 Wikimedia Commons），拼成總覽圖讓 Claude 用 Read 挑，存進素材庫\網路圖片（同名不再找，@重找 例外）。結果在 claude\web.json，套用時 _take_web 把 N 變成 P。真人照片不找。
- studio.json 的 bgm_segs：分章節配樂 [{id,c,t,p,name,mood,alts}]，每段播到下一段開始，第一段一定從頭，p 空的是刻意不放。有值時不看 bgm；只設定 bgm 會清掉它。播的是 dj.py 混好的那一條：index.html 的 mixPoll 會等混好再換上，bgSegs、bgNow 只用來畫時間軸和分頁。介面在 ai.js 的 mx 開頭。
- 推薦選擇題：任務 pick 讓 Claude 出題，save_quiz 檢查後存 claude\quiz.json（items、ans、done），介面在 ai.js 的 QZ。選完用任務 picked 套用：不問 Claude，直接把選好的指令走 ask 的 parse、apply，N 才會上網找圖。位置算法 style_of 和 ai.js 的 qzBox 要一起改。
- 選擇題的格式在 claude_pack.PICK_OPT：做法和音效（S 行）最後一欄是「%分數 理由」。音效用編號，清單在 claude\sfx_order.json（只會往後加，編號不變），@ 欄寫 音23，套用時 snd_path 換成檔案。答案 ans 有 op 的是使用者自己挑的，o 是選第幾個做法。more_quiz 是「再給我更多」，新做法加在後面，畫面照分數排。
- ask 另外有這些指令：H（自己設計動畫，HTML 放在 ```html 名字 區塊，原始碼存在素材的 html 欄）、J（整支的設定，名稱在 claude_pack._sets）、V（音量）、O（調換句子順序，寫進 insert_after）、K（字幕顏色）。
- 模型只有一個：claude_call.MODEL（claude-opus-5-6），介面不能換。env() 把 Claude Code 背後用的小模型也指到同一個。每次真正用到的模型記在 config\claude_usage.json 的 real。思考程度可以選，預設中等。
- 按取消會呼叫 claude_call.stop，真的結束那個程式。字卡和動畫、全部一次做、推薦選擇題也會先看畫面（edit_ai.see）。
- finish.py 的 bfps 是主體的格數（原片），fps 是成品的格數，兩個可以不同（60 格原片輸出 30 格）。算主體的時間一定用 bfps，插入點用 en / bfps * fps 換算，不然畫面會變慢動作。
- A 可以用 hyper.T 的所有代號，欄位照 T 的順序（anim_list）。
- ask 的 C、A、P、N、E 最後一欄可以寫 @位置 動畫 大小 秒數 音效（extras、style_of）。
- config\claude.json 的 effort 是思考程度。

## 注意
- 站長的規定：軟體裡的 AI 一律是真的 Claude，不用假的。模擬的回答只能拿來測程式會不會壞，不能當成「AI 做得好不好」的驗收，回報時要分清楚。要在他的電腦上實際跑之前先問，他說不用就不要跑。
- 找 Claude Code：claude_call.places 列出所有可能的位置，works 真的執行 --version 確認。桌面版的 Claude.exe（WindowsApps、AnthropicClaude）不可以執行，會跳出桌面版。安裝視窗是 install 寫出來的 config\install_claude.ps1，紀錄在 config\claude_install.log。`python claude_call.py` 會印出找到什麼，排查用。
- 輸出的時間：roughcut.render 每段的格數從累計時間算（檔名的 _f 是格數），聲音另外接成 PCM 再壓，不可以改回一段一段相接，否則每剪一刀都會累積誤差，字幕和聲音越來越對不上。
- 成品先寫成 output\_輸出中_*.mp4，做好才換名。輸出進度印「進度 N% 說明」（onejob.Progress，每一步占多少在 finish.py 的 pro），介面只看這行。新增會跑很久的步驟一定要加進去，不然進度條會停住，使用者以為當掉。
- iPhone HDR 和橫直混拍的片段要用 CPU 轉色、排版（4K 一秒約 25 格），roughcut.render 的 pre 會先把這些全部切好（同時 3 段，calm 時 2 段）並報進度，美顏再拿切好的來做。以前是美顏裡一段一段切、沒有進度，畫面停在 1% 十幾分鐘，站長以為當掉。onejob.run 給 on 就會回報第幾格，3 分鐘沒動會停掉。
- 最後的 studio.qc 是影片存好之後才看的：畫面在顯示卡裡縮小再搬出來，有進度（tick）和時間上限，看不完就略過，不可以讓使用者等。
- 輸出時開的 ffmpeg 都要接 stdin=DEVNULL，並且要有時間上限或「多久沒動就停」。顯示卡編碼失敗或停住會自動改用 CPU。美顏用好幾個程式一起算（beauty.render），3 分鐘沒動會重開，還不行的段落用原本的畫面。
- 原片格數比成品多時，主體一開始就切成成品的格數（bfps）。主體最多切到原片的大小，要放大是最後合成時才放。
- 成品放哪裡一律問 studio.outdir(專案)，不要寫死專案的 output：使用者可以在輸出視窗選位置（config\output.json 的 dir，每支影片共用），成品放在 <那個資料夾>\<專案名稱>；硬碟沒接上就退回專案的 output。找以前的成品用 studio.outdirs（兩個地方都看）。逐字稿 srt 和剪輯對照表仍在專案的 output。遠端下載走 remote.where。
- 輸出規格在 config\output.json（size 4k/1080/auto、fps 60/30/auto，全部影片共用），讀 studio.out_size()，不要另外寫死 1080 或 30。沒選過是 auto：照品牌的 canvas、fps。站長這台是 4K 60。
- 剪接點聽起來生硬有兩個原因：接點前後沒有換氣（polish.breathe 會從旁邊的停頓拿一點回來，湊到 .18 秒），還有環境聲在接點斷掉（roughcut._joined 讓每個接點前後 .03 秒交疊，輸出才有，預覽沒有）。剪掉的字要接在停頓上，不可以接在字上；重複講的話留講得順的那一次，不一定是第一次。
- Windows 一行指令最多 32767 個字（超過是 WinError 206「檔名或副檔名太長」）。素材多的長片合成指令會到四萬多字，finish.encode 都先過 onejob.fit：太長就把濾鏡寫進檔案。新增很長的 ffmpeg 指令也要用它。ffprobe 的 csv 輸出有時尾巴會多一個逗號，比對前要去掉。成品可能在別的磁碟，不可以直接 os.path.relpath。
- 顯示卡編碼由 roughcut.hw() 判斷，結果和失敗原因在 config\hw.json；編碼參數一律用 venc_for()。FFmpeg 新版會要求較新的 NVIDIA 驅動。
- Windows 上 numpy 一直產生大陣列會慢好幾倍：美顏用 buf() 重複使用記憶體，shade 一次只算 48 列。改完看 work\beauty_time.txt（每格的等讀、計算、等寫）。
- beauty.paint 直接改 YUV：上色在 512 格以內算「差多少」再加回去，4K 才不會慢。
- 工作台刪除影片是搬到 projects\_已刪除。
- LS（va2_ 開頭的 localStorage）的名字不可以重複用。欄寬是 w_panel、w_side、w_tl，side 是右邊的分頁；以前兩個都叫 side，欄寬變成文字，整個版面垮掉。
- 介面不要用表情符號，圖示用 IC 的線條圖。黃色只給主要按鈕、選到的東西和播放頭。動畫清單的分類在 ai.js 的 ANC，新動畫要加進去。
- 短影音字幕規則在 subtitles.style_for("short")：字寬 6.5%、最多 10 字、一行；fit 會縮小太寬的那一行（字幕行的 k）。libass 的字級要除以 subtitles.LINE 才等於網頁的字級。
- roughcut.fix_times：辨識偶爾把一句話擠在零點幾秒，看音量把時間攤回去；fix_phrases 讓舊專案打開時也修。短影音字幕遇到換鏡頭（原片跳超過 4 秒）一定斷行，在 subtitles._flows 的 scene。
- 輸出的音量：先用 studio.level 量整段，再加固定的 dB 和 ST.LIMIT。不要用 loudnorm 的即時模式，它會在停頓時把底噪拉大。
- finish.py 插入片段的切點用格數（trim=start_frame），格數用 fr() 算，跟 roughcut.render 一樣。用秒數切會漏出 1、2 格。插入片段的聲音要剪到跟畫面一樣長。
- 主體不接成大檔：roughcut.render(split=True) 回傳 concat.txt、聲音檔、片段清單，finish.py 直接讀 concat.txt。finish.py 新增會改變格數的濾鏡時，pieces.jobs 也要跟著改。
- 站長這台是 i7-13700K，但記憶體 DDR4-2400 只有 16 GB/s，一個程式就能用滿。4K 的速度看的是「搬幾次畫面」，不是開幾個程式。套色彩表（lut3d）每格要搬三百多 MB，是最後合成最慢的一步。
- 美顏的快速路徑在 beauty.one 的 roi：rd 用 cuvid 只解出臉的範圍，wr 用 overlay_cuda 貼回去，整張畫面不出顯示卡。FFmpeg 要先用 setparams 把色彩標記寫成一樣，不然會自動插一個轉換就失敗。顯示卡記憶體塞滿會慢上百倍，所以 render 先開 2 個、量完再放行其他的（sem）。VIDEOAI_ROI=cpu 可以在沒有顯示卡的電腦測這條路。
- 讀 concat.txt 一定要加 -reinit_filter 0，不然片段的色彩標記不同時濾鏡會重建，setpts 的 N 歸零，整段掉格。pieces.make 會核對每段的格數。
- 顯示卡解碼的畫面會補到 32 的倍數（4K 變 2176 高），多的是綠色。beauty.trim 每段做完都核對大小、寫進檔頭裁掉；studio.qc 會檢查四邊有沒有綠線。
- 輸出到一半電腦當掉：onejob.start 開始時寫 work\_running.json，正常結束（或取消）由 done 拿掉。下次輸出時記號還在，就查 Windows 的事件紀錄（_events：41 斷電、1001 藍色當機、WHEA、ffmpeg 閃退），有的話打開 config\output.json 的 calm：只用六成核心、優先順序放低、最多分 2 段合成、美顏最多 4 個程式。站長這台 2026-12-24 滿載時藍色當機過（0x1E），所以是開著的。
- 查輸出哪裡慢：在 work 放一個有內容的 _profile 檔，紀錄在 beauty_time.txt、beauty_prof.txt、graph.txt。寫紀錄一律用 beauty.note（寫不進去就跳過）。
- 預覽的插入：主影片播到片段結尾由 tick 呼叫 insHit，不可以先跳到下一段。insVid 先載好下兩個插入，insShow 等畫面真的出來才蓋上去，insDone 等主影片轉到下一段才拿掉。
- 合成的片段要跟原片同一套顏色：ffmpeg 轉 JPG 再用 OpenCV 讀，BT.709 會被當成 BT.601，畫面會偏綠。接點前後的平均顏色要量過。
- 美顏和調色只套在主影片。合成的開門片段（同一個人、同一個鏡頭）要先用專案的 studio.json 美顏設定處理過再插入（beauty.track、beauty.one），不然接點會變臉。使用者改了美顏就要重做。
- 特效合成用的原畫質片段：/api/ai_make 的 kind=own，p={c,s,e,name}，切到 work\ai\own_*.mp4，不動原檔。
- 位置以畫面比例記錄。預覽（index.html）和輸出（finish.py）的預設位置、動畫公式要一起改，兩邊才會一致。
- 改了 editor_server.py，使用者要按「立即更新剪輯器」才生效；其他多數檔案會自動重新載入。
- proofread.COMMON 是到處都會出現的字，不可以拿來整支替換；兩個字的更正要改過兩次以上才自動套用（以前「是什→死神」把「這是什麼」改成「這死神麼」）。
- 素材 assets.json：專案「素材」資料夾以外的檔案要有 motion、dup_of 或 ext 其中一個，剪輯器才載得到（editor_server.assets_state）。dup_of 不列在素材欄，ext 會列。
- /api/listen 加 cut:1 是聽剪好的（成品秒數），剪完用它確認有沒有剪到字。辨識的字時間會差 0.1～0.3 秒，手動剪字要用 clipN.wav 的音量找最小聲的地方。
- 預覽算「播了幾秒」一律用 ovAt(ovNow(t), 開始)（成品時間），不可以用原片時間相減，過接點會跳。同時好幾張字卡：#ovlT 加 .ovX。
- 預覽蓋上去的畫面：ai.js 的 ovMk 做元素、ovSoon 先載好接下來 6 秒的，有畫面才加 .ok 顯示。不可以先放黑底再載入，會閃黑。
- 存 JSON 一律用 dump_json 或 studio._write（寫完才換檔），避免剪輯器讀到一半的檔案。
- 改了 hub.py，要關掉工作台的黑色視窗重開 VideoAI.bat。
- 改程式前先讀電腦上的最新版本，不要用舊的副本覆蓋。
- 不要改動使用者的原始影片。

## 還沒做
- 主影片的慢動作和加速。
- OmniVoice（VoiceStudio 預設模型）不允許商用，介面會優先選 VoxCPM2 或 Qwen3-TTS。MiniMax H3 建議 64GB 記憶體，標示為實驗性質。
