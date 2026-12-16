# Phân công nhóm 10 và việc trước khi nộp

**Cập nhật 13/12:** nhãn gold đã import, edge model huấn luyện lại trên nhãn của nhóm (D14), pipeline đã chạy lại.
Sản phẩm nộp: [report/Group10_Finalreport.pdf](../report/Group10_Finalreport.pdf) và
[presentation/Group10_Slide.pdf](presentation/Group10_Slide.pdf).

## Phân công

| Thành viên | Phần phụ trách | Trình bày / hỏi đáp |
|---|---|---|
| **Phạm Thị Ngọc Anh** | Thu thập dữ liệu, xử lý văn bản, trích nguồn ghi, dữ liệu cơ quan chủ quản | Tổng quan, edge model (RQ1) |
| **Trần Mai Dương** | Edge model, thiết kế đánh giá, điều phối | Dữ liệu, độ tương đồng văn bản |
| **Vũ Thuỳ Linh** | Cây lan truyền, link analysis, phát hiện cộng đồng | Cây lan truyền, PageRank/HITS, cộng đồng (RQ2, RQ3) |
| **Phạm Gia Bảo** | Cascade, thí nghiệm nhiễu, dashboard, bản trình bày | Cascade, thí nghiệm nhiễu, demo (RQ4) |

Cả bốn người cùng gán nhãn và viết báo cáo, mỗi người 25%.

## Việc còn lại

| Việc | Ai |
|---|---|
| Đọc báo cáo và slide, sửa nếu có chỗ chưa đúng, nhất là bảng phân công | cả nhóm |
| Xem lại bảng D12; Tuổi Trẻ nay thuộc cơ quan của Thành ủy TP.HCM (không ảnh hưởng số liệu) | Mai Dương |
| Tập trình bày 10 phút theo [presentation/DEMO_SCRIPT.md](presentation/DEMO_SCRIPT.md) | cả nhóm |
| Duyệt và merge PR từ `phase-b` vào `main` trước khi nộp, vì báo cáo dẫn link tới repo | cả nhóm |

Commit bằng tài khoản của mình lên `phase-b` (`git pull --rebase` trước khi push). Không commit `data/`, file `.db`,
file gán nhãn hay slide bài giảng.

## Câu hỏi thường gặp khi bảo vệ

| Câu hỏi | Trả lời ngắn | Ai |
|---|---|---|
| Vì sao không dùng "ai đăng trước"? | Nguồn gốc thường là TTXVN hoặc thông cáo, không phải báo đăng đầu; giờ đăng lại có nhiễu. Trên dữ liệu tổng hợp, Acc@1 của cách này giảm từ 0.67 xuống 0.39 khi nhiễu 60 phút | Bảo |
| Cạnh có nghĩa là "chép bài" không? | Không, là "lan truyền văn bản": không phân biệt được lấy trực tiếp với cùng dùng một thông cáo (D9). Chỉ khoảng 19% cặp có p ≥ 0.5 là B viết lại từ A | Ngọc Anh |
| Edge model có hơn cosine không? | Không hơn rõ rệt: 0.849 so với 0.838, khoảng tin cậy chồng nhau. Lợi ích là một xác suất dùng được cho cả hai mục tiêu | Ngọc Anh |
| Vì sao Acc@1 trên dữ liệu thật chỉ 0.19? | Trần là 0.21: 34/43 nguồn gốc là thông cáo không có trong đồ thị. Trong 9 story còn lại, cây đúng 8; đếm nguồn ghi cũng đúng 8 | Bảo |
| Vậy cây có ích gì hơn đếm nguồn ghi? | Cây cho cấu trúc lan truyền (ai lấy từ ai), cần cho mạng lưới tòa soạn và cascade | Linh |
| Vì sao không dùng GNN? | Đồ thị tòa soạn chỉ có 9 nút; đặc trưng cặp bài đã nằm trong edge model | Linh |
| Crawl có hợp lệ không? | Tuân thủ robots.txt (VOV 20 s), có giãn cách, không công bố nội dung bài | Dương |
