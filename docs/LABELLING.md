# Hướng dẫn gán nhãn gold (dành cho thành viên nhóm)

Mục tiêu: tạo bộ nhãn **của người, gán mù** để đánh giá edge model và việc tìm nguồn gốc story.
Hiện các kết quả trên dữ liệu thật vẫn dựa trên nhãn tạm do LLM gán (xem [DECISIONS.md](DECISIONS.md) D3),
nên đây là bước quan trọng nhất còn lại của project.

## Mỗi người làm gì

| Phần | Số lượng mỗi người | Ước tính thời gian |
|---|---|---|
| Cặp bài, hàng đợi `overlap` (cả 4 người cùng gán, để tính κ) | 100 cặp | ~2,5 giờ |
| Cặp bài, hàng đợi `slot:<số của bạn>` | 50 cặp | ~1,25 giờ |
| Story, hàng đợi `overlap` | 20 story | ~1,5 giờ |
| Story, hàng đợi `slot:<số của bạn>` | 15 story | ~1 giờ |

Tổng cộng khoảng **6 giờ mỗi người**, có thể chia làm nhiều buổi vì app tự lưu sau mỗi nhãn.
Story trung bình có 10 bài (từ 3 đến 47 bài); với story dài, chỉ cần đọc kỹ các bài đăng sớm nhất và các dòng ghi nguồn.
Danh sách mẫu (chỉ URL) nằm trong [labels/gold/](../labels/gold/).

Phân công slot (xem thêm [TEAM_PLAN.md](TEAM_PLAN.md)):

| Slot | Thành viên |
|---|---|
| 1 | Phạm Thị Ngọc Anh |
| 2 | Trần Mai Dương |
| 3 | Vũ Thuỳ Linh |
| 4 | Phạm Gia Bảo |

## Các bước

1. **Lấy code**: `git clone` repo rồi `git checkout phase-b`. Danh sách mẫu đã có sẵn trong `labels/gold/`.
   **Nhận file** `label_package.db` (khoảng 10 MB) từ người giữ database chính **qua kênh riêng của nhóm** (Drive/Zalo).
   File chứa nội dung bài báo nên **không được đưa lên GitHub hay chia sẻ công khai**.
2. **Cài môi trường** (một lần), từ thư mục gốc của repo:
   ```bash
   python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
   ```
3. **Mở app**:
   ```bash
   NEWS_DB=/đường/dẫn/label_package.db GOLD_DIR=labels/gold .venv/bin/streamlit run app/label_app.py
   ```
   Trên Windows (PowerShell): `$env:NEWS_DB="..."; $env:GOLD_DIR="labels/gold"; .venv\Scripts\streamlit run app/label_app.py`
4. **Nhập tên** ở thanh bên (ví dụ `Ngoc Anh`, app tự đổi thành `human:ngoc_anh`). Mỗi người dùng một tên cố định trong mọi buổi.
5. **Gán nhãn cặp bài**: chọn hàng đợi `overlap` trước, xong rồi đến `slot:<số của bạn>`.
   Đọc cả hai bài rồi chọn nhãn theo [annotation_guideline.md](annotation_guideline.md). Tóm tắt:
   - `verbatim` / `near` / `rewrite`: B được làm ra từ A (chép nguyên văn / chép có sửa / viết lại theo A);
   - `same_event`: cùng sự kiện nhưng đưa tin độc lập;
   - `unrelated`: khác sự kiện;
   - tick **"Nguồn chung (common source)"** nếu cả hai dường như cùng lấy từ một thông cáo, bản tin TTXVN hay bài phát biểu.
   Khi phân vân giữa `rewrite` và `same_event` thì chọn `same_event`.
6. **Gán nhãn story**: chọn bài gốc, hoặc nguồn ngoài `EXT:<nguồn>`, hoặc `unclear` nếu các bài đưa tin độc lập.
7. **Không trao đổi đáp án** với nhau trong lúc gán, nhất là ở hàng đợi `overlap`, vì cần đo độ đồng thuận độc lập.
8. **Gửi lại** file `label_package.db` đã gán, đổi tên thành `label_package_<tên>.db`, qua kênh riêng.

## Người giữ database chính

```bash
python analysis/sample_gold.py                                   # 300 cặp + 80 story -> data/gold/
python analysis/label_package.py make                            # -> data/gold/label_package.db, cập nhật snapshot story
# ... nhận lại file của 4 người vào data/gold/returned/ ...
python analysis/label_package.py import data/gold/returned/*.db --dry-run
python analysis/label_package.py import data/gold/returned/*.db
python analysis/agreement.py report                              # κ giữa người–người và người–LLM
python analysis/agreement.py adjudicate                          # nhãn chốt cho các cặp overlap (đa số)
python analysis/agreement.py scores                              # AUC/F1 của các đặc trưng trên nhãn người
ORIGIN_ANNOTATORS="human:*" bash scripts/run_pipeline.sh         # fit + đánh giá lại trên nhãn người
```

`import` khớp cặp bài theo URL và story theo mức trùng bài (Jaccard ≥ 0.5), nên vẫn đúng khi database chính
đã chạy lại pipeline sau lúc đóng gói. Chạy `import` nhiều lần không tạo nhãn trùng.
