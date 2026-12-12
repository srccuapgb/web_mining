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

## Các bước (cách chính: file Excel)

1. **Nhận 2 file** của mình từ Ngọc Anh **qua kênh riêng của nhóm** (Drive/Zalo):
   - `nhan_gold_<tên>.xlsx`: file để điền nhãn. Mở bằng Excel, Google Sheets, Numbers hoặc LibreOffice.
   - `doc_bai_<tên>.html`: nội dung bài để đọc, mở bằng trình duyệt. Số "Cặp STT" và "Story S…" khớp với file Excel.

   Hai file chứa nội dung bài báo nên **không được đưa lên GitHub hay chia sẻ công khai**. Không cần cài Python.
2. **Sheet `Huong dan`**: đọc cách làm và định nghĩa nhãn. Không sửa ô B2 (tên người gán).
3. **Sheet `Cap bai`**: mỗi dòng là một cặp, A đăng trước và B đăng sau. Chọn **NHÃN** ở cột B (dropdown) theo
   [annotation_guideline.md](annotation_guideline.md). Tóm tắt:
   - `verbatim` / `near` / `rewrite`: B được làm ra từ A (chép nguyên văn / chép có sửa / viết lại theo A);
   - `same_event`: cùng sự kiện nhưng đưa tin độc lập;
   - `unrelated`: khác sự kiện.

   Nếu cả hai dường như cùng lấy từ một thông cáo, bản tin TTXVN hay bài phát biểu, chọn `có` ở cột
   **Nguồn chung** và ghi tên nguồn (ttxvn, chinhphu, bo-y-te…). Khi phân vân giữa `rewrite` và `same_event` thì chọn `same_event`.
   Các dòng đầu là phần chung (overlap, cả 4 người cùng gán), sau đó là phần riêng của mình.
4. **Sheet `Story`**: mỗi story bắt đầu bằng một dòng xanh, các bài bên dưới xếp theo thời gian đăng và được đánh số.
   Ở dòng xanh, chọn **NGUỒN GỐC**: số thứ tự của bài gốc, hoặc `EXT:<nguồn>` nếu mọi bài lấy từ nguồn ngoài, hoặc
   `unclear` nếu các bài đưa tin độc lập. Nguồn ngoài không có trong dropdown thì ghi vào cột **EXT khác** (ví dụ `EXT:bocongan`).
5. **Chỉ điền các ô màu vàng.** Không xoá, đổi tên hay sắp xếp lại cột/dòng (các cột `pair_id`, `story_id`, `Link` dùng để ghép nhãn).
6. **Không trao đổi đáp án** với nhau trong lúc gán, nhất là phần overlap, vì cần đo độ đồng thuận độc lập.
7. **Gửi lại** chính file `nhan_gold_<tên>.xlsx` qua kênh riêng. Dùng Google Sheets thì tải về bằng
   *File → Tải xuống → Microsoft Excel (.xlsx)*.

Cách cũ vẫn dùng được nếu ai muốn: app Streamlit với file `label_package.db`
(`NEWS_DB=<file .db> GOLD_DIR=labels/gold .venv/bin/streamlit run app/label_app.py`), rồi gửi lại file `.db`.

## Người giữ database chính

```bash
python analysis/sample_gold.py                                   # 300 cặp + 80 story -> data/gold/
python analysis/label_package.py make                            # -> data/gold/label_package.db, cập nhật snapshot story
python analysis/label_sheet.py make --annotator 1=ngoc_anh 2=mai_duong 3=thuy_linh 4=gia_bao   # -> data/gold/to_send/
# ... nhận lại file Excel của 4 người vào data/gold/returned/, chuyển từng file sang .db ...
python analysis/label_sheet.py check data/gold/returned/*.xlsx   # phần overlap có file nào trùng nhau (chép) không?
for f in data/gold/returned/*.xlsx; do python analysis/label_sheet.py to-db "$f"; done   # in ra ô còn trống/sai
#   --slot-only: bỏ phần overlap của một file bị trùng; --annotator <tên>: dùng khi ô B2 bị sửa
python analysis/label_package.py import data/gold/returned/*.db --dry-run
python analysis/label_package.py import data/gold/returned/*.db
python analysis/agreement.py report                              # κ giữa người–người và người–LLM
python analysis/agreement.py adjudicate                          # nhãn chốt cho các cặp overlap (đa số)
python analysis/agreement.py scores                              # AUC/F1 của các đặc trưng trên nhãn người
bash scripts/run_pipeline.sh                                     # chạy lại, gồm gold_eval.py (đánh giá trên nhãn người)
```

`import` khớp cặp bài theo URL và story theo mức trùng bài (Jaccard ≥ 0.5), nên vẫn đúng khi database chính
đã chạy lại pipeline sau lúc đóng gói. Chạy `import` nhiều lần không tạo nhãn trùng.
