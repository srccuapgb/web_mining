# Kế hoạch hoàn thành project — phân công nhóm 10

**Cập nhật 13/12:** PR #1 đã merge. Nhãn gold đã nhận đủ 4 file, đã import và đánh giá xong; RESULTS, REPORT và slide đã có số mới.

**Việc còn lại, cần người làm:**

| # | Việc | Ai |
|---|---|---|
| 1 | **Xác nhận cách điền hai file slot 1 và slot 4** ([DECISIONS.md](DECISIONS.md) D13): phần chung của hai file giống nhau hoàn toàn. Nếu có dùng công cụ/AI để chọn nhãn thì phải ghi trong báo cáo, và một trong hai người nên gán lại độc lập phần chung (100 cặp, 20 story) | Ngọc Anh, Gia Bảo |
| 2 | Điền các chỗ ⟨confirm⟩ trong [REPORT.md](REPORT.md), thêm phần Phase A vào Team contributions | Thuỳ Linh, cả nhóm |
| 3 | Kiểm tra lại bảng D12, nhất là Thanh Niên và VnExpress | Mai Dương |
| 4 | Chỉnh slide theo yêu cầu của môn, thêm ảnh dashboard, tập demo | Gia Bảo |
| 5 | Hỏi giảng viên về định dạng nộp và thời lượng trình bày | Thuỳ Linh |

Các mục bên dưới là kế hoạch ban đầu (11/12).

## 1. Phân công

| Thành viên | Slot gán nhãn | Việc riêng | Phụ trách khi trình bày / hỏi đáp |
|---|:---:|---|---|
| **Phạm Thị Ngọc Anh** | 1 | Giữ database chính: gửi gói gán nhãn, nhận lại và import nhãn, chạy lại đánh giá; điều phối nhóm và merge PR | Tổng quan, RQ1, Step 3 (gán nhãn, edge model) |
| **Trần Mai Dương** | 2 | Rà soát kết quả tra cứu cơ quan chủ quản và Znews ↔ Tiền Phong ([DECISIONS.md](DECISIONS.md) D12, đã làm sẵn); đọc lại đoạn RQ3 | Step 1–2 (thu thập, xử lý văn bản, credit) |
| **Vũ Thuỳ Linh** | 3 | Biên tập [REPORT.md](REPORT.md): văn phong, xác nhận mục Team contributions (đã có bản nháp); tổng hợp góp ý của nhóm về [DECISIONS.md](DECISIONS.md) | Step 4a (cây lan truyền, PageRank/HITS, cộng đồng) – RQ2, RQ3 |
| **Phạm Gia Bảo** | 4 | Hoàn thiện slide (bản nháp 14 slide đã có: [presentation/phase_b_presentation.pptx](presentation/phase_b_presentation.pptx)) và kịch bản demo dashboard; chụp ảnh màn hình dashboard | Step 4b–5 (cascade, thí nghiệm nhiễu, dashboard) – RQ4, demo |

Ai cũng gán nhãn (khoảng 6 giờ mỗi người). Việc riêng của mỗi người khoảng 2–3 giờ, nên khối lượng
xấp xỉ nhau. Mỗi người nên đọc kỹ doc của phần mình phụ trách trong [docs/steps/](steps/) để trả lời câu hỏi.

## 2. Lịch đề xuất (điều chỉnh theo hạn nộp thực tế)

| Đợt | Thời gian | Việc | Ai |
|---|---|---|---|
| 0 | 12/12 | Gửi gói gán nhãn; mọi người cài môi trường và chạy thử app | Ngọc Anh → cả nhóm |
| 1 | 12/12 – 14/12 | **Gán nhãn gold** (hạn gửi lại file: hết 14/12). Song song: việc riêng | cả nhóm |
| 2 | 15/12 | Import nhãn, tính κ, chạy lại pipeline với nhãn người; cập nhật số trong RESULTS/REPORT | Ngọc Anh |
| 3 | 15/12 – 16/12 | Hoàn thiện báo cáo và slide với số cuối; merge PR vào `main` | Linh, Bảo, cả nhóm duyệt |
| 4 | 17/12 | Tập thuyết trình + demo, mỗi người phần của mình, hỏi đáp chéo | cả nhóm |

## 3. Hướng dẫn chung về git

Mỗi người commit **bằng tài khoản của mình** lên nhánh `phase-b` (PR #1 đã merge, thay đổi mới cần PR mới vào `main`):

```bash
git clone https://github.com/srccuapgb/web_mining.git && cd web_mining
git checkout phase-b
git pull --rebase            # luôn chạy trước khi bắt đầu và trước khi push
# ... sửa file ...
git add <file> && git commit -m "Mô tả ngắn" && git push
```

Mỗi người sửa file khác nhau (bảng phân công ở trên) nên gần như không có xung đột.
**Không commit** `data/`, file `.db`, file gán nhãn hay slide bài giảng — `.gitignore` đã chặn các thư mục này.

## 4. Hướng dẫn từng việc

### 4.1 Gán nhãn gold — cả nhóm
Làm theo [LABELLING.md](LABELLING.md). Tóm tắt:
1. Nhận 2 file của mình từ Ngọc Anh qua Drive/Zalo của nhóm (không đưa lên GitHub):
   `nhan_gold_<tên>.xlsx` (điền nhãn) và `doc_bai_<tên>.html` (đọc bài). Không cần cài Python.
2. Mở file Excel (hoặc Google Sheets/Numbers), đọc sheet `Huong dan`.
3. Điền các ô màu vàng: cột NHÃN trong sheet `Cap bai`, cột NGUỒN GỐC ở các dòng xanh trong sheet `Story`.
4. Không bàn đáp án với nhau. Xong thì gửi lại chính file `nhan_gold_<tên>.xlsx`.

### 4.2 Giữ database và chạy lại đánh giá — Ngọc Anh
```bash
# gửi đi: data/gold/to_send/nhan_gold_<tên>.xlsx + doc_bai_<tên>.html (analysis/label_sheet.py make)
# nhận lại: chép 4 file Excel vào data/gold/returned/ rồi chuyển sang .db
for f in data/gold/returned/*.xlsx; do python analysis/label_sheet.py to-db "$f"; done
python analysis/label_package.py import data/gold/returned/*.db --dry-run   # kiểm tra: mỗi file ~150 cặp, ~35 story
python analysis/label_package.py import data/gold/returned/*.db
python analysis/agreement.py report          # κ người–người (overlap) và người–LLM
python analysis/agreement.py adjudicate      # nhãn chốt theo đa số
python analysis/agreement.py scores          # AUC/F1 các đặc trưng trên nhãn người
bash scripts/run_pipeline.sh                 # mặc định dùng nhãn human:*, gồm gold_eval.py
```
Đã làm xong ngày 13/12, gồm cả cập nhật số trong [REPORT.md](REPORT.md) và [RESULTS.md](RESULTS.md).

### 4.3 Rà soát nhóm chủ quản — Mai Dương
Phần tra cứu đã làm xong (ngày 11/12): cơ quan chủ quản lấy từ chân trang của từng báo, ghi trong `config/outlets.yaml`
(trường `governing_body`, kèm nguồn) và [DECISIONS.md](DECISIONS.md) mục **D12**. Việc của bạn là kiểm tra lại:
1. Mở chân trang từng báo, đối chiếu với bảng D12. Thanh Niên và VnExpress không ghi cơ quan chủ quản ở chân trang,
   nên cần tìm thêm một nguồn chính thức (trang "Giới thiệu", giấy phép hoạt động, quyết định của cơ quan chủ quản).
2. Xem cách chia 4 nhóm (`national_state_media`, `party_youth_press`, `ministry_press`, `association_press`) có hợp lý
   không, nhất là Tuổi Trẻ (Cơ quan Báo và Phát thanh, Truyền hình TP.HCM) và Znews (Hội Xuất bản Việt Nam).
3. Mở 2–3 bài Znews có dòng "Tên/Tiền Phong" ở cuối để xác nhận đây là bài đăng lại có link "Xem bài gốc".
4. Nếu cần sửa, sửa `config/outlets.yaml` và D12, commit, rồi nhờ Ngọc Anh chạy
   `python analysis/backfill_sitemap.py stats && python analysis/link_analysis.py --out data/results`.
5. Đọc lại đoạn RQ3 trong [RESULTS.md](RESULTS.md) và REPORT mục 6; chuẩn bị trả lời câu hỏi
   "cộng đồng có theo cơ quan chủ quản không?".

### 4.4 Biên tập báo cáo — Thuỳ Linh
1. Đọc [REPORT.md](REPORT.md) từ đầu đến cuối; sửa văn phong, thống nhất thuật ngữ (dùng "text propagation", không dùng "copying").
2. Điền mục **Team contributions** theo bảng phân công ở trên và phần đã làm ở Phase A.
3. Thu góp ý của cả nhóm về D1–D13 trong [DECISIONS.md](DECISIONS.md) (đồng ý / sửa), ghi lại ở cuối file.
4. Hỏi giảng viên/đề bài về định dạng nộp (PDF, số trang, template). Nếu cần PDF: chuyển Markdown → Word/PDF bằng
   pandoc hoặc dán vào template của môn.
5. Điền các chỗ ⟨confirm⟩ và bỏ chữ "draft" ở đầu báo cáo.

### 4.5 Slide và demo — Gia Bảo
1. Bản nháp 14 slide (tiếng Anh, số liệu cuối, biểu đồ PowerPoint gốc, speaker notes ghi người trình bày) đã có ở
   [presentation/phase_b_presentation.pptx](presentation/phase_b_presentation.pptx). Việc của bạn: đọc lại, chỉnh theo yêu cầu
   của môn (số phút, template nếu có), thêm 1–2 ảnh chụp dashboard.
2. Demo dashboard chạy trên máy Ngọc Anh (máy có database): `streamlit run app/dashboard.py`. Chọn sẵn 2 story
   minh hoạ: một story bắt nguồn từ TTXVN, một story bắt nguồn từ một báo; chụp màn hình dự phòng phòng khi demo lỗi.
3. Kịch bản demo 3 phút: Tổng quan → Câu chuyện (cây lan truyền) → So sánh cặp bài (câu trùng được tô) → Mạng lưới.
4. Slide 5, 6, 12, 13 đã cập nhật theo nhãn gold (13/12).

## 5. Câu hỏi thường gặp khi bảo vệ (mỗi người chuẩn bị phần của mình)

| Câu hỏi | Trả lời ngắn | Ai |
|---|---|---|
| Vì sao không dùng "ai đăng trước"? | Giờ đăng lệch vài phút, và nguồn gốc thường là TTXVN/thông cáo chứ không phải báo đăng đầu; xem RQ2 | Bảo |
| Cạnh có nghĩa là "chép bài" không? | Không: là "lan truyền văn bản"; không phân biệt được chép trực tiếp với cùng lấy thông cáo (D9) | Ngọc Anh |
| Nhãn LLM có đáng tin không? | Chỉ dùng để huấn luyện; κ cao vì cùng một mô hình; đánh giá dùng bộ gold của nhóm (D13) | Ngọc Anh |
| Vì sao Acc@1 trên dữ liệu thật chỉ 0.16? | Trần là 0.21: 34/43 nguồn gốc là thông cáo không có trong đồ thị. Trong 9 story có nguồn gốc trong đồ thị, thuật toán đúng 7 | Bảo |
| Vì sao không dùng GNN? | Đồ thị tòa soạn chỉ 9 nút; đặc trưng cặp bài đã được edge model dùng hết | Linh |
| Crawl có hợp lệ không? | Tuân thủ robots.txt (VOV 20 s), giãn cách, không công bố nội dung bài | Dương |
