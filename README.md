# Actions Expert Tracker

Theo dõi picks của expert trên Action Network (NFL, NCAAF, NBA), chấm theo tỉ số và line từ
ESPN miễn phí (dữ liệu cũ có The Odds API) và phân tích:

- **Consensus** — khi đa số expert chọn cùng một side, side đó thắng bao nhiêu %, đánh theo hay đánh ngược có lời.
- **Expert** — thành tích và thói quen chọn side (favorite/underdog, nhà/khách, over/under) của từng expert.

Dashboard: https://trapradar.pages.dev/

Phiên Claude trên cloud được đọc mọi trang công khai cần cho việc phân tích (Action Network, dashboard này,
ESPN…). Điện thoại ở nhà vẫn là nơi thu và đăng dữ liệu; cloud không đăng site. Khi mở dashboard, bộ đếm
`gc.zgo.at` bị chặn để không tính vào lượt truy cập. Trang công khai nào cũng được đọc và quét thoải mái, từ máy nào cũng được (điện thoại, máy ở nhà, server thuê, cloud); trang nào chủ động chặn (403, captcha) thì báo và đổi nguồn hoặc đổi máy, không phá cơ chế chặn.

Mục **Đang đá & chờ kết quả** lấy điểm trực tiếp từ scoreboard công khai của ESPN mỗi **5 giây**
khi trang đang mở, độc lập với lịch quét/đăng website 5 phút. Hiển thị đội cầm banh, down & distance,
vị trí banh, đồng hồ/hiệp và điểm từng hiệp khi ESPN có dữ liệu. Trang giữ điểm lần trước nếu lỗi,
thử lại chậm dần và ngừng lấy khi bị ẩn. Nhịp lấy 5 giây không bảo đảm độ trễ 5 giây của nguồn.
Với NFL/NCAAF, sân minh họa (phối cảnh, nền màu hai đội) lấy current drive của ESPN tối đa mỗi **10 giây**, gồm vị trí banh, đoạn drive đã đi từ điểm bắt đầu,
vạch first down, số yard và play gần nhất; phần này tự ẩn khi ESPN không có play-by-play.
Ngay dưới bảng điểm/sân live, mỗi trận giữ nguyên tín hiệu, tin tức, chuyên gia spread/winner,
thời tiết và thông tin quyết định đã có trước giờ đá; phần này đóng sẵn, bấm “Thông tin trước trận” để mở.
Tỉ số cuối trên trình duyệt chờ lượt chấm của hệ thống trước khi vào thống kê.
Nút **?** ở đầu trang: gõ câu hỏi (hoặc chọn câu hỏi nhanh) để mở Claude với câu hỏi và tóm tắt dữ liệu trang điền sẵn
(trận đang đá, kèo hôm nay/ngày mai, Cách của bạn); cùng nội dung được chép vào bộ nhớ tạm để dán nếu app mở chưa điền.
Khi trang đang mở, trận đang có kèo nào có **touchdown, field goal (vào/trượt), interception hoặc fumble mất banh**
thì hiện cảnh báo toàn màn hình có pháo hoa màu đội, tỉ số và kèo của bạn (xanh = có lợi, đỏ = bất lợi), kêu “ting”
sau khi đã chạm trang một lần và rung trên Android (iPhone không cho trang web rung); chạm để tắt, tự tắt sau 4 giây.
Vào **red zone** thì chỉ hiện một dòng nhỏ trên cùng trong 3 giây. Chỉ báo play xảy ra khi trang đang mở, mỗi play một lần.
Halftime có đồng hồ **ước tính** từ mốc `End of Half` hiệp 2 của ESPN: mùa thường NFL 13 phút,
NCAAF 20 phút. Đồng hồ chạy theo thời gian thực, dừng khi ESPN báo hiệp 3; quá mốc dự kiến thì
hiện “chờ 3rd”. Thiếu mốc kết thúc hiệp 2 hoặc ngoài mùa thường thì chỉ hiện trạng thái halftime.
Trong giờ nghỉ, thẻ live hiện thêm **line hiệp 2** (2nd Half Spread hai đội và 2nd Half Total) của DraftKings lấy từ ESPN
(`sports.core.api.espn.com`, odds “DraftKings - Live Odds” → propBets), làm mới tối đa mỗi phút; vào hiệp 3 là ẩn.
Nguồn thời lượng: [NFL Rule 4-1-3](https://operations.nfl.com/game-operations-logistics/preparation-safety/game-and-stadium-prep),
[NCAA Rule 3-2-1-b](https://ncaaorg.s3.amazonaws.com/championships/sports/football/rules/PRMFB_RulesBook.pdf).

## Server thuê là máy chính, S21 dự phòng

Từ 01/01/2027 có thể chạy hai máy thu thập: một server Linux thuê (Ubuntu 24.04) làm máy chính và S21 làm dự phòng.

1. Trên server: `sudo apt-get install -y git && git clone https://github.com/hnguyen76/actions-tracker.git ~/actions-tracker`
   rồi `bash ~/actions-tracker/scripts/server_setup.sh`. Script cài Python/Node, đổi giờ máy sang US/Eastern, tạo khóa
   SSH và in ra những mục còn thiếu.
2. Làm theo từng dòng `THIEU`: thêm deploy key (có quyền ghi) vào repo, điền `CLOUDFLARE_API_TOKEN` và
   `CLOUDFLARE_ACCOUNT_ID` vào `.server_env`, chép `.telegram_bot_token`, `.telegram_chat_id` (và tùy chọn `.odds_api_key`,
   `data/private/`) từ S21 sang. Các file này không bao giờ được commit.
3. `bash scripts/server_setup.sh check` cho tới khi không còn mục thiếu, rồi `bash scripts/server_setup.sh start`.
4. Trên S21 (Termux), một lần: `echo standby > ~/actions-tracker/.machine_role`.

Server báo "còn sống" mỗi 4 phút qua nhánh phụ `heartbeat`. Khi server im lặng quá 20 phút, S21 tự thu thập và đăng site,
báo một dòng Telegram; khi server chạy lại S21 tự về dự phòng. Tắt server: `bash scripts/server_setup.sh stop`.
Đăng nhập nhà cái (bookscan) và ảnh Fliff vẫn ở trên S21.

## Cập nhật dữ liệu

Bấm shortcut **Actions - Cap nhat** trên Desktop **ít nhất mỗi ngày** (trang picks chỉ hiện picks vài ngày gần nhất).
Nút này lấy picks mới, chấm kết quả, xuất `reports/actions_report.xlsx`, dựng `site/index.html`, lưu dữ liệu/code
trên GitHub rồi upload trực tiếp website lên Cloudflare Pages. Dashboard không còn phục vụ từ GitHub Pages.

Mỗi thiết bị được phép publish cần setup Cloudflare một lần (không lưu token trong repo):

```bash
pkg install -y nodejs-lts   # chỉ cần trên Termux nếu chưa có Node.js
python scripts/publish_site.py --setup
```

Trên S21, publisher dùng Wrangler 2 được pin riêng vì Wrangler 4 yêu cầu binary `workerd` mà Android/Termux
không hỗ trợ. Trang OAuth mở trong browser của điện thoại và quay lại callback `localhost` của Termux.

Sau setup, `auto_update.sh` tự đưa bản build mới lên `https://trapradar.pages.dev/`.

Mặc định lấy điểm và line ESPN, không dùng credit The Odds API. Nếu chủ động chạy `run --odds-api`,
đặt key trong `.odds_api_key` ở thư mục repo (đã gitignore) hoặc biến môi trường `ODDS_API_KEY`;
các lượt gọi tùy chọn đó mới dùng credit theo gói API.

Trong **Kèo sắp tới**, cột **Tin tức** sau **Vì sao** tóm tắt có lợi/bất lợi cho từng đội NFL/NCAAF,
chỉ ở các kèo tô vàng (từ 8 expert trên cùng market). Tin có link nguồn, tối đa 2 ý mỗi nhóm;
không có tin xác minh thì để trống. Các lần cập nhật trực tuyến tự làm mới tin công khai từ RotoWire,
có cache 1 giờ và bỏ tin đã quá hạn. Có thể bổ sung tin đã kiểm chứng từ PFF, 247Sports và NFL.com.

Cột **Chuyên gia chọn winner** bên cạnh **Tin tức** hiển thị winner của các chuyên gia truyền thông,
có số người chọn mỗi đội, danh sách tên và link nguồn. Chỉ lấy **Straight Up / đội thắng trận**;
các picks ATS không được đổi thành winner. Cùng một chuyên gia/trận chỉ tính một lần dù bài được đăng lại.
Nguồn tự động là CBS Sports và NFL.com; có thể bổ sung picks College GameDay/Yahoo đã xác minh.
Các lượt chọn này có bộ đếm riêng với expert Action Network, chỉ ở trận NFL/NCAAF tô vàng.
Cùng cột cũng có trong bảng **Cách của bạn — Thứ 2–6 theo đám đông, Thứ 7–CN đánh ngược**
ở tab **Quy tắc**, dùng dữ liệu đã xác minh của các trận sắp đá tương ứng.

Cột **Chuyên gia chọn spread** giữ picks ATS riêng với winner và gom thêm các bài có tên tác giả
từ Covers, Sporting News, SportsBettingDime và NBC Sports, cùng bảng CBS hiện có. Mỗi chuyên gia/trận
chỉ tính một lần; giữ nguyên đội và line của từng người, kèm nguồn. Không chuyển tỉ số dự đoán thành ATS,
không tính props, total, kèo hiệp hoặc picks của mô hình AI vào số chuyên gia. Nguồn tự làm mới khi quét,
có cache 1 giờ; thiếu bài ATS xác minh thì không tạo picks.

Tab **Biểu đồ cả mùa** xem NFL và NCAAF từ tuần 1 đến dữ liệu đã thu, chia **Thứ 2–6** và
**Thứ 7–CN**, với ngưỡng đồng thuận 75%. **Over/Under** và **kèo đội (Spread/Moneyline)**
có biểu đồ và bảng chi tiết riêng trong từng tuần, xếp từ tuần 1. Có bộ lọc tuần, giải,
market và phân trang biểu đồ; số thắng/thua/hòa tính riêng theo tuần, nhóm kèo và nhóm ngày,
bao gồm mọi trang đang lọc. Nguồn là picks trên thẻ By Game lịch sử,
không phải số expert duy nhất của dữ liệu live. Tuần mới nhất có thể chưa đủ trận;
tab hiển thị phạm vi thực tế của từng giải.

Chạy riêng phần tin và picks chuyên gia, rồi dựng lại dashboard; không dùng credit The Odds API:

```bash
.venv/Scripts/python -m actions_tracker news
```

Tạo lại shortcut: `powershell -ExecutionPolicy Bypass -File scripts/install_shortcut.ps1`

### Tổng kết pick qua Telegram trên S21

Từ 23:55 giờ miền Đông Mỹ (ET), lượt đồng bộ hoặc quét tiếp theo gửi tổng kết theo ngày bắt đầu trận.
Bot dùng cùng cuộc trò chuyện Telegram đã cấu hình cho cảnh báo trước trận. Nếu chưa gửi được, máy thử
lại trong các lượt sau đến trưa hôm sau. Khi bản đầu có pick đang chờ, máy kiểm tra để gửi thêm một bản
chốt sau khi có đủ kết quả, đến trước kỳ tổng kết kế tiếp.

Mỗi thị trường tính một lần cho mỗi trận và mỗi giai đoạn. Báo cáo tách pick đã khóa của **Cách của bạn**
và pick 2H đang áp dụng. Pick chỉ theo dõi, chưa xác minh hoặc chỉnh sau giờ bắt đầu không tính vào tổng.
Tỷ lệ thắng bằng số thắng chia cho tổng thắng và thua. Hòa kèo và chờ kết quả được ghi riêng.
Bot đọc dữ liệu site trên máy và lưu trạng thái gửi trong `.git/actions-pick-recap.json`.

### Lịch đấu và tỷ lệ công chúng trên S21

**Kèo hôm nay** liệt kê NBA, NCAAF (FBS, FCS và các trận Division II/III có lịch trên ESPN) và NFL theo ngày ở miền Đông Hoa Kỳ, kể cả khi chưa có expert pick. Mở một trận để xem biểu đồ bet split cho spread, total và moneyline, số pick và unit mỗi phía, cùng cầu thủ top 10 ESPN theo từng chỉ số. Chỉ những trận đáp ứng quy tắc phát kèo mới có mức cược.

S21 đối chiếu lịch ESPN với trận trên Action. Lượt quét lấy DraftKings, Yahoo Sports, Covers, Circa, ScoresAndOdds và FOX Sports theo giải. WagerTalk có thêm total cho NBA và NFL. Nguồn và thị trường có thể thay đổi theo trận. Mỗi thanh cho biết đó là vé, tiền, picks hay Fliff Coins. Trong khung lịch quét tin qua đêm, lượt đầu tiên chạy được mỗi giờ ET sẽ quét cả lịch, picks, bet split và top 10. Các lượt còn lại tiếp tục cập nhật tin.

Lượt quét NFL cũng kiểm tra các nguồn sau. Mở **Research** để xem lịch sử, thời điểm và liên kết của từng nguồn. Tỷ lệ của các nguồn có thể dựa trên những nhóm người khác nhau hoặc chồng lấp.

| Nguồn | Dữ liệu S21 lưu |
|---|---|
| [Covers](https://contests.covers.com/consensus/topconsensus/nfl/overall) | % và số lượt chọn của tất cả người chơi King of Covers cho spread và total. Lượt chọn cộng dồn qua các lần đổi line. |
| [VSiN – Circa Sports](https://data.vsin.com/nfl/betting-splits/?source=CIRCA&sport=NFL&display=card) | % vé và % tiền ở những trận Circa hiển thị trong bảng miễn phí. |
| [ScoresAndOdds](https://www.scoresandodds.com/nfl/consensus-picks) | % vé và % tiền từ các sportsbook trong mẫu của trang. |
| [WagerTalk](https://www.wagertalk.com/odds) | % vé và % tiền của total có nhãn Over/Under. Dấu * là tỷ lệ tính từ phía đối diện. Trang không nêu sportsbook cung cấp mẫu. |
| [Sports Betting Dime](https://www.sportsbettingdime.com/nfl/public-betting-trends/) | Các bài được liên kết trên bảng NFL có bảng số liệu hoặc danh sách ghi rõ tỷ lệ vé và tiền của cả hai phía trước trận. Giờ cập nhật của bài được lưu riêng với giờ điện thoại đọc bài. |

#### Fliff Summary

Trong Fliff, mở trận NFL → **Summary** và chụp từng thẻ **Moneyline**, **Point Spread** hoặc **Total Score** trước giờ đấu. Giữ nguyên tiêu đề hai đội và hai hàng **% of Picks**, **% of Coins**. Tỷ lệ Coins tính theo đồng chơi của Fliff.

Chuẩn bị một lần trong Termux. Nếu Android hỏi, cấp quyền truy cập bộ nhớ cho Termux.

```bash
pkg install tesseract python-pillow
termux-setup-storage
mkdir -p ~/storage/downloads/Fliff
```

Chép ảnh vào **Download/Fliff**, giữ tên gốc của Samsung, ví dụ `Screenshot_20261207_181801_Fliff.jpg`. Lượt cập nhật picks kế tiếp sẽ đọc ảnh, ghép hai đội và giờ chụp với lịch NFL, rồi chuyển ảnh đã nhập sang thư mục con `imported`. Giờ trên tên ảnh được hiểu theo múi giờ Android của S21. Để nhập ngay một ảnh chuyển từ điện thoại khác, chỉ định giờ chụp kèm múi giờ, ví dụ:

```bash
cd ~/actions-tracker
PYTHONPATH=src python -m actions_tracker.fliff_screen --at 2026-12-07T18:18:00-05:00 ~/storage/downloads/Fliff/photo.jpg
```

### WagerHub — lịch sử tài khoản riêng tư trên S21

Collector WagerHub chỉ dùng để đọc và phân tích các bảng **History / Settled / Transactions**. Code chặn
trang xác nhận/đặt cược và các trang nạp, rút hoặc chuyển tiền; chỉ POST đúng form đăng nhập, mọi trang tài khoản
khác đều dùng GET. Credentials và lịch sử chi tiết chỉ nằm trong vùng riêng của Termux, quyền file `600`, tại
`.wagerhub_credentials.json` và `data/private/`; cả hai đã gitignore và không được đưa lên dashboard public.

Setup một lần trên S21 (nhập password trực tiếp trong Termux, không gửi qua chat):

```bash
cd ~/actions-tracker
git pull
PYTHONPATH=src python -m actions_tracker wagerhub-setup
```

Đọc lại và in thống kê W-L-P, win rate, net/ROI khi bảng nguồn có đủ cột:

```bash
cd ~/actions-tracker
PYTHONPATH=src python -m actions_tracker wagerhub-collect
```

Nếu giao diện tài khoản dùng tên trang/cột khác, lần setup vẫn lưu `data/private/wagerhub_discovery.json`
(chỉ đường dẫn không có query string và tên cột, không chứa password/cookie) để hoàn thiện parser. Không tự thêm
collector vào cron trước khi lần chạy tay đầu tiên đăng nhập và đọc đúng bảng.

### SBOBET — live soccer riêng tư trên S21

SBOBET thường yêu cầu CAPTCHA và phiên đăng nhập động, nên collector không lưu password và không vượt CAPTCHA.
Sau khi chủ tài khoản đăng nhập hợp lệ, lệnh setup nhận Cookie header của phiên, kiểm tra trang betting rồi lưu
cục bộ tại `.sbobet_session.json` với quyền `600`. Collector chỉ dùng GET, chặn bet slip, đặt cược và nạp/rút tiền;
kết quả nằm trong `data/private/sbobet_live.json` và không được đưa lên GitHub.

```bash
cd ~/actions-tracker
git pull
PYTHONPATH=src python -m actions_tracker sbobet-setup
PYTHONPATH=src python -m actions_tracker sbobet-collect
```

Khi phiên hết hạn hoặc SBOBET yêu cầu CAPTCHA, collector dừng và yêu cầu tạo lại phiên thay vì tự động vượt qua.

## Chạy tay / phát triển

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -e ".[dev]"
.venv/Scripts/python -m actions_tracker run              # lấy dữ liệu thật
.venv/Scripts/python -m actions_tracker run --offline tests/fixtures --db /tmp/t.db   # dùng dữ liệu mẫu
.venv/Scripts/python -m pytest
node --test tests/frontend/live_scores.test.cjs          # bộ lấy điểm trực tiếp trên trình duyệt
```

Thiết kế: `docs/superpowers/specs/2026-11-09-actions-expert-tracker-design.md`
