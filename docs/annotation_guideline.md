# Hướng dẫn gán nhãn (Phase B)

Tài liệu này dùng cho cả người gán nhãn (`human:<tên>`) và tác tử/LLM (`agent:<tên>`).
Công cụ: `streamlit run app/label_app.py`. Nhãn lưu vào bảng `labels` và `story_origin` (xem `docs/DATA_CONTRACT.md`).

## 1. Gán nhãn cặp bài (pair mode)

Mỗi cặp gồm bài **A** (đăng trước, bên trái) và bài **B** (đăng sau, bên phải), thuộc hai tòa soạn khác nhau.
Câu hỏi: **B có được làm ra từ A (chép, sửa, viết lại) hay chỉ là đưa tin độc lập?**
Ứng dụng **không hiển thị** điểm cosine/overlap để tránh thiên lệch. Hãy đọc cả hai bài trước khi chọn.

| Nhãn | Định nghĩa | Dấu hiệu quyết định |
|---|---|---|
| `verbatim` | Chép nguyên văn phần lớn | ≥ 50% câu của B trùng gần như từng chữ với A (chỉ khác dấu câu, tên tòa soạn, ảnh). |
| `near` | Bản sao có chỉnh sửa | Nhiều đoạn/câu trùng nguyên văn (thường ≥ 3 câu dài), nhưng B đổi tít, cắt/thêm đoạn, đảo thứ tự. |
| `rewrite` | Viết lại dựa trên A | Ít câu trùng nguyên văn, nhưng B theo **cùng cấu trúc, cùng trình tự ý, cùng chi tiết riêng** của A (số liệu lẻ, trích dẫn y hệt, cùng nhân vật phụ, cùng câu kết) mà nguồn độc lập khó có. Phải có **bằng chứng phụ thuộc**. |
| `same_event` | Đưa tin độc lập cùng sự kiện | Cùng sự kiện nhưng khác góc, khác nguồn phỏng vấn, khác chi tiết; hoặc cả hai cùng dựa vào một nguồn chung (xem mục 2). |
| `unrelated` | Khác sự kiện | Chỉ giống chủ đề chung (cùng là tin giá vàng, tin bão nhưng khác ngày/khác cơn bão...). |

**derived** = `verbatim` + `near` + `rewrite`. Đây là lớp dương trong mọi đánh giá.

Quy tắc khi phân vân:
1. Phân vân `rewrite` / `same_event` → chọn **`same_event`** (thận trọng, không buộc tội chép).
2. Phân vân `verbatim` / `near` → chọn `near`. Phân vân `near` / `rewrite` → đếm câu trùng nguyên văn: ≥ 3 câu dài → `near`.
3. Bài B ghi "Theo A" / "Nguồn: A" và nội dung khớp → derived (mức tùy lượng trùng). Ghi nguồn **không** làm cặp thành `same_event`.
4. Không dựa vào thời gian đăng để chọn nhãn; A luôn là bài đăng trước. Nếu thấy rõ **A mới là bài chép B**
   (giờ đăng sai), vẫn gán nhãn mức sao chép và ghi chú `reverse` trong ô ghi chú.
5. Tin rất ngắn (< 80 từ, ví dụ thông báo kết quả xổ số, tỷ giá): chỉ gán derived khi câu chữ trùng gần như toàn bộ.

### Ví dụ

- **verbatim** — A: "Chiều 20/11, UBND TP Hà Nội tổ chức họp báo công bố quyết định thành lập phường Hoàn Kiếm mới..."; B lặp lại toàn bộ 6 đoạn, chỉ đổi tít thành "Hà Nội công bố quyết định lập phường Hoàn Kiếm".
- **near** — B giữ nguyên 4 đoạn đầu của A, bỏ 2 đoạn cuối, thêm một câu "Trước đó, như báo đã đưa tin...".
- **rewrite** — A: "Ông Nguyễn Văn Hùng (52 tuổi, ngụ xã Tân Phú) cho biết nước lên nhanh lúc 3h sáng, gia đình kịp đưa 12 con bò lên đê." B: "Lúc khoảng 3 giờ sáng, nước dâng rất nhanh, ông Hùng (52 tuổi) phải lùa 12 con bò lên đê." → cùng nhân vật, cùng số liệu lẻ, cùng trình tự; B không có phỏng vấn riêng.
- **same_event** — A và B cùng đưa tin bão số 15 đổ bộ Khánh Hòa; A phỏng vấn người dân Nha Trang, B trích số liệu của Ban Chỉ đạo phòng chống thiên tai, không có chi tiết riêng nào của A xuất hiện trong B.
- **unrelated** — A: "Giá vàng SJC tăng 1 triệu đồng/lượng ngày 21/11"; B: "Giá vàng nhẫn giảm mạnh phiên 24/11".

## 2. Nguồn chung (TTXVN, thông cáo báo chí, cổng thông tin chính phủ)

Nhiều bài cùng chép một nguồn chung: tin TTXVN/Vietnamplus, thông cáo của bộ ngành, cổng TTĐT Chính phủ, Reuters/AFP.
Hai bài như vậy giống nhau nhưng **không** có nghĩa B chép A.

- Nếu **B rõ ràng dùng câu chữ / cấu trúc riêng của A** (ví dụ phần A tự viết thêm ngoài thông cáo, tít riêng của A,
  lỗi chính tả của A, đoạn mở đầu A tự viết) → gán nhãn derived theo mức (`verbatim`/`near`/`rewrite`),
  **kể cả khi A ghi nguồn TTXVN**. Nếu đồng thời có nguồn chung, vẫn tích ô *common source*.
- Nếu cả hai **chỉ tái hiện cùng một thông cáo / bản tin TTXVN** và không có dấu hiệu B dùng A
  (phần trùng chỉ là phần của nguồn chung, mỗi bài có phần riêng khác nhau) → gán **`same_event`** và
  **tích ô `common source`**, ghi tên nguồn vào ghi chú (ví dụ `ttxvn`, `chinhphu.vn`, `bo-y-te`).
- Không chắc phần trùng là của nguồn chung hay của A → `same_event` + `common source` + ghi chú `unsure`.

Ô *common source* được lưu trong cột `note` dưới dạng thẻ `[common_source:<nguồn>]`.

## 3. Gán nguồn gốc câu chuyện (story-origin mode)

Một *story* là nhóm bài của nhiều tòa soạn về cùng một tin. Ứng dụng liệt kê các bài theo thời gian, kèm các
ghi nguồn đã phát hiện ("Theo TTXVN", "Nguồn: Bộ Công an"...). Chọn **một** nguồn gốc:

- **Bài gốc (URL)**: bài sớm nhất chứa **phần tác nghiệp gốc** — phỏng vấn riêng, ảnh/clip riêng, số liệu độc quyền,
  có mặt tại hiện trường — và các bài sau dùng lại chi tiết đó.
- **`EXT:<id>`**: khi tin xuất phát từ nguồn ngoài hệ thống: `EXT:ttxvn` (TTXVN/Vietnamplus khi phát lại bản tin TTXVN),
  `EXT:chinhphu` (cổng TTĐT Chính phủ, thông cáo bộ ngành), `EXT:reuters`, `EXT:afp`, `EXT:bocongan`, `EXT:other`...
  Chọn EXT khi bài sớm nhất cũng ghi nguồn đó, hoặc nội dung rõ ràng là thông cáo/bản tin hãng.
- **`unclear`**: các bài là đưa tin độc lập (sự kiện công khai, họp báo nhiều báo cùng dự) không có bài nào là gốc.

Thứ tự ưu tiên bằng chứng: (1) ghi nguồn tường minh ("Theo báo X", "Nguồn: TTXVN"); (2) chi tiết độc quyền chỉ có ở
một bài và các bài sau dùng lại; (3) thời gian đăng (sớm nhất). Thời gian một mình **không đủ**: bài đăng sớm nhất
có thể cũng chép thông cáo. Ghi lý do ngắn gọn vào ô ghi chú (ví dụ "B, C ghi Theo TTXVN; A là Vietnamplus").

## 4. Quy trình làm việc

1. Mở ứng dụng, nhập tên (tự thêm tiền tố `human:`), chọn hàng đợi: *overlap* (tất cả mọi người cùng làm, để tính
   đồng thuận) rồi *slot k* (phần riêng của mình).
2. Không thảo luận với người khác trong khi gán nhãn tập overlap. Không mở bảng điểm/đặc trưng.
3. Chỉ sau khi đã lưu nhãn mới bật "Hiện câu trùng" để tự kiểm tra; nếu đổi ý, gán lại (nhãn mới ghi đè nhãn cũ của mình).
4. Bất đồng sẽ được phân xử bằng `python analysis/agreement.py adjudicate`; người phân xử dùng tên `human:adjudicator`.

Nhãn của 199 cặp cũ (`human:legacy`) **không mù** (người gán đã thấy overlap5), chỉ dùng để huấn luyện/tham khảo,
không dùng làm tập kiểm tra.
