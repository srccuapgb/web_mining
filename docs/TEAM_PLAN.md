# Kế hoạch hoàn thành project — phân công nhóm 10

Phần code, dữ liệu và kết quả trên toàn bộ crawl đã xong (PR #1). Phần còn lại cần người làm:
**gán nhãn gold**, kiểm chứng một số thông tin, hoàn thiện báo cáo và chuẩn bị thuyết trình.

## 1. Phân công

| Thành viên | Slot gán nhãn | Việc riêng | Phụ trách khi trình bày / hỏi đáp |
|---|:---:|---|---|
| **Phạm Thị Ngọc Anh** | 1 | Giữ database chính: gửi gói gán nhãn, nhận lại và import nhãn, chạy lại đánh giá; điều phối nhóm và merge PR | Tổng quan, RQ1, Step 3 (gán nhãn, edge model) |
| **Trần Mai Dương** | 2 | Chuẩn hoá `owner_group` trong `config/outlets.yaml`; kiểm tra quan hệ Znews ↔ Tiền Phong; viết đoạn diễn giải RQ3 | Step 1–2 (thu thập, xử lý văn bản, credit) |
| **Vũ Thuỳ Linh** | 3 | Biên tập [REPORT.md](REPORT.md): văn phong, mục Team contributions; tổng hợp góp ý của nhóm về [DECISIONS.md](DECISIONS.md) | Step 4a (cây lan truyền, PageRank/HITS, cộng đồng) – RQ2, RQ3 |
| **Phạm Gia Bảo** | 4 | Làm slide và kịch bản demo dashboard; chụp ảnh màn hình dashboard cho slide | Step 4b–5 (cascade, thí nghiệm nhiễu, dashboard) – RQ4, demo |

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

Mỗi người commit **bằng tài khoản của mình** lên nhánh `phase-b` (PR #1 tự cập nhật):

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
1. Nhận `label_package.db` từ Ngọc Anh qua Drive/Zalo của nhóm (không đưa lên GitHub).
2. `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`
3. `NEWS_DB=<đường dẫn>/label_package.db GOLD_DIR=labels/gold .venv/bin/streamlit run app/label_app.py`
4. Nhập tên (ví dụ `Ngoc Anh`), gán hàng đợi `overlap` trước, rồi `slot:<số của bạn>`, cho cả cặp bài và story.
5. Không bàn đáp án với nhau. Xong thì gửi lại file, đổi tên thành `label_package_<tên>.db`.

### 4.2 Giữ database và chạy lại đánh giá — Ngọc Anh
```bash
# gửi đi: data/gold/label_package.db (một bản cho mỗi người, kể cả bản thân)
# nhận lại: chép 4 file vào data/gold/returned/
python analysis/label_package.py import data/gold/returned/*.db --dry-run   # kiểm tra: mỗi file ~150 cặp, ~35 story
python analysis/label_package.py import data/gold/returned/*.db
python analysis/agreement.py report          # κ người–người (overlap) và người–LLM
python analysis/agreement.py adjudicate      # nhãn chốt theo đa số
python analysis/agreement.py scores          # AUC/F1 các đặc trưng trên nhãn người
ORIGIN_ANNOTATORS="human:*" bash scripts/run_pipeline.sh
```
Sau đó cập nhật các số có đánh dấu ⟨prov⟩ trong [REPORT.md](REPORT.md) và bảng RQ1/RQ2 trong [RESULTS.md](RESULTS.md)
(có thể nhờ trợ lý code làm bước này), commit và push. Cuối cùng merge PR #1 khi cả nhóm đã duyệt.

### 4.3 Chuẩn hoá owner_group — Mai Dương
Vấn đề: hiện mỗi tòa soạn có một chuỗi `owner_group` riêng, nên so sánh cộng đồng với nhóm chủ quản (NMI/ARI) vô nghĩa.
1. Với từng tòa soạn trong `config/outlets.yaml` (các dòng có `# verify`), tra **cơ quan chủ quản hiện tại**
   (năm 2026, sau đợt sắp xếp bộ ngành 2025) trên trang "Giới thiệu" / chân trang của báo. Ghi nguồn tra cứu.
2. Chọn **một mức nhóm** dùng cho phân tích và ghi rõ trong DECISIONS (thêm mục **D12**). Gợi ý, cần kiểm chứng:
   - *Hãng tin và đài quốc gia*: vietnamplus (TTXVN), vtv, vov;
   - *Báo của tổ chức Đảng / đoàn thể*: tuoitre, thanhnien;
   - *Báo thuộc bộ, ngành*: dantri, vietnamnet, vnexpress;
   - *Hội, hiệp hội*: znews.
3. Viết **cùng một chuỗi** cho các tòa soạn cùng nhóm; bỏ chú thích `# verify` khi đã kiểm chứng.
4. Znews ↔ Tiền Phong: Znews ghi nguồn Tiền Phong 218 lần. Kiểm tra (trang giới thiệu, chân trang, tin tức) xem hai
   báo có quan hệ sở hữu hay hợp tác nội dung không; ghi kết luận một câu vào D12.
5. Commit `config/outlets.yaml` và `docs/DECISIONS.md`. Ngọc Anh chạy:
   `python analysis/backfill_sitemap.py stats && python analysis/link_analysis.py --out data/results`
   rồi cập nhật bảng RQ3 trong RESULTS (cột NMI/ARI).
6. Viết 1–2 đoạn diễn giải RQ3 cho REPORT mục 6 (cộng đồng có trùng nhóm chủ quản không, vì sao).

### 4.4 Biên tập báo cáo — Thuỳ Linh
1. Đọc [REPORT.md](REPORT.md) từ đầu đến cuối; sửa văn phong, thống nhất thuật ngữ (dùng "text propagation", không dùng "copying").
2. Điền mục **Team contributions** theo bảng phân công ở trên và phần đã làm ở Phase A.
3. Thu góp ý của cả nhóm về D1–D11 trong [DECISIONS.md](DECISIONS.md) (đồng ý / sửa), ghi lại ở cuối file.
4. Hỏi giảng viên/đề bài về định dạng nộp (PDF, số trang, template). Nếu cần PDF: chuyển Markdown → Word/PDF bằng
   pandoc hoặc dán vào template của môn.
5. Sau đợt 2, thay các số ⟨prov⟩ (nếu Ngọc Anh chưa làm) và bỏ chữ "draft" ở đầu báo cáo.

### 4.5 Slide và demo — Gia Bảo
1. Khung slide gợi ý (12–15 slide): vấn đề → RQ1–RQ4 → dữ liệu → pipeline (dùng sơ đồ trong [OVERVIEW.md](OVERVIEW.md))
   → edge model → cây lan truyền (1 ví dụ story) → mạng tòa soạn → cộng đồng → cascade → thí nghiệm nhiễu
   → hạn chế → kết luận. Hình có sẵn trong [docs/figures/](figures/).
2. Demo dashboard chạy trên máy Ngọc Anh (máy có database):
   `streamlit run app/dashboard.py`. Chọn sẵn 2 story minh hoạ: một story bắt nguồn từ TTXVN, một story bắt nguồn từ
   một báo; chụp màn hình dự phòng phòng khi demo lỗi.
3. Kịch bản demo 3 phút: Tổng quan → Câu chuyện (cây lan truyền) → So sánh cặp bài (câu trùng được tô) → Mạng lưới.
4. Phân slide cho từng người theo cột "Phụ trách khi trình bày".

## 5. Câu hỏi thường gặp khi bảo vệ (mỗi người chuẩn bị phần của mình)

| Câu hỏi | Trả lời ngắn | Ai |
|---|---|---|
| Vì sao không dùng "ai đăng trước"? | Giờ đăng lệch vài phút, và nguồn gốc thường là TTXVN/thông cáo chứ không phải báo đăng đầu; xem RQ2 | Bảo |
| Cạnh có nghĩa là "chép bài" không? | Không: là "lan truyền văn bản"; không phân biệt được chép trực tiếp với cùng lấy thông cáo (D9) | Ngọc Anh |
| Nhãn LLM có đáng tin không? | Chỉ dùng tạm; κ cao vì cùng một mô hình; kết quả cuối dùng nhãn người gán mù | Ngọc Anh |
| Vì sao không dùng GNN? | Đồ thị tòa soạn chỉ 9 nút; đặc trưng cặp bài đã được edge model dùng hết | Linh |
| Crawl có hợp lệ không? | Tuân thủ robots.txt (VOV 20 s), giãn cách, không công bố nội dung bài | Dương |
