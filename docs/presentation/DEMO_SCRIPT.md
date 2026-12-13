# Kịch bản trình bày và demo

## 1. Thời gian

Tổng 594 giây (9 phút 54 giây). Lời nói đầy đủ của từng slide nằm trong phần ghi chú (notes) của `Group10_Slide.pptx`.
Slide đầu mỗi phần có mảng màu đậm bên trái ghi số phần và câu hỏi của phần đó; các slide sau có thanh điều hướng ở trên.

| Phần | Slide | Nội dung | Người trình bày | Giây |
|---|---:|---|---|---:|
| | 1 | Tiêu đề | Phạm Thị Ngọc Anh | 10 |
| 1. The problem | 2 | Bài toán: quy trình 4 bước | Phạm Thị Ngọc Anh | 40 |
| | 3 | Lộ trình sáu bước và bốn câu hỏi | Phạm Thị Ngọc Anh | 33 |
| 2. Pages to pairs | 4 | Dữ liệu và cách crawl | Trần Mai Dương | 48 |
| | 5 | Shingle, Jaccard, containment | Trần Mai Dương | 46 |
| | 6 | MinHash và LSH | Trần Mai Dương | 49 |
| 3. Pairs to trees | 7 | Mô hình cạnh | Phạm Thị Ngọc Anh | 29 |
| | 8 | Đánh giá mô hình cạnh | Phạm Thị Ngọc Anh | 28 |
| | 9 | Cây lan truyền của một câu chuyện | Vũ Thuỳ Linh | 52 |
| 4. Trees to network | 10 | PageRank, HITS, Louvain | Vũ Thuỳ Linh | 46 |
| | 11 | Kết quả trên mạng tòa soạn | Vũ Thuỳ Linh | 48 |
| 5. Results and demo | 12 | Tìm nguồn gốc khi giờ đăng bị nhiễu | Phạm Gia Bảo | 52 |
| | 13 | Câu chuyện lan truyền thế nào | Phạm Gia Bảo | 29 |
| | 14 | Demo dashboard | Phạm Gia Bảo | 62 |
| | 15 | Kết luận | Phạm Thị Ngọc Anh | 22 |

Mỗi người: Ngọc Anh 162 giây, Dương 143, Linh 146, Bảo 143. Theo kế hoạch, slide 14 bắt đầu ở 8 phút 30 giây. Nếu đến đó mà đã quá
8 phút 40 giây thì bỏ demo trực tiếp, chỉ nói trên slide 14.

## 2. Mở dashboard (làm trước khi vào phòng)

Chạy ở thư mục gốc của repo, trên máy có `data/news_v2.db`:

```bash
NEWS_DB=data/news_v2.db RESULTS_DIR=data/results .venv/bin/streamlit run app/dashboard.py \
  --server.headless true --server.port 8512
```

Mở <http://localhost:8512>, chọn trang **Câu chuyện**, thử cả hai từ khóa bên dưới một lần, đặt độ phóng to của trình duyệt khoảng 125%.
Dashboard chạy trên máy, không cần mạng.

## 3. Demo (60–90 giây)

| Giây | Thao tác | Nói |
|---:|---|---|
| 0–10 | Chuyển sang trình duyệt, trang **Câu chuyện**, gõ `babis pho co`, Enter, chọn `#25690` | Câu chuyện thủ tướng Séc thăm phố cổ, ví dụ ở slide 2 |
| 10–30 | Chỉ phần "Nguồn gốc dự đoán", rồi kéo xuống cây | Nguồn dự đoán là TTXVN, còn bài đăng đầu tiên là VietnamPlus. Cạnh xanh có ghi nguồn, cạnh cam nét đứt không ghi nguồn |
| 30–60 | Kéo lên, gõ `parabol than den`, Enter, chọn `#2573`, kéo xuống cây | VnExpress đăng đầu tiên lúc 07:29, sáu tòa soạn khác đăng tiếp đến 10:06, không bài nào ghi nguồn. Nguồn thật nhiều khả năng là thông báo của trường, không có trong đồ thị |
| 60–90 | Nếu còn thời gian: trang **Mạng lưới** | Cùng mạng như slide 11, có thể lọc theo số cạnh |

**Dự phòng.** Nếu trang không mở trong 5 giây thì quay lại slide 14: slide đã có ảnh của cả hai cây, nói đúng các câu trên.

**Lưu ý.** Không mở trang "So sánh cặp bài" khi đang chiếu hoặc quay màn hình, vì trang đó hiện toàn văn bài báo.
Chuyển trang sẽ xóa từ khóa đã gõ.

## 4. Mười câu hỏi dễ gặp

1. **Cạnh A → B có nghĩa là B chép bài của A không?** (Ngọc Anh)
   Không. Cạnh chỉ nói văn bản đã lan truyền, trực tiếp hoặc qua một nguồn chung. Chỉ khoảng 8% cặp ứng viên là một bài được làm ra
   từ bài kia, còn 54% là lan truyền văn bản nói chung.
2. **Mô hình cạnh có hơn cosine không?** (Ngọc Anh)
   Không hơn rõ rệt. Với lan truyền văn bản: 0,849 so với 0,838, khoảng tin cậy chồng lên nhau. Với "derived": 0,907 so với 0,928 của containment.
   Với "cùng câu chuyện", cosine tốt hơn hẳn p(edge): 0,937 so với 0,819, vì p(edge) cố ý thấp khi hai bài không chung văn bản.
   Lợi ích là một xác suất duy nhất, dùng được cho cả hai mục tiêu và đưa thẳng vào điểm của cây.
3. **Nhãn được tạo thế nào, có tin được không?** (Ngọc Anh)
   Nhóm gán nhãn 300 cặp và 80 câu chuyện; 100 cặp và 20 câu chuyện có ba phiếu. Có bốn tệp nhãn, nhưng hai tệp
   trùng nhau hoàn toàn ở phần chung nên chỉ tính là một phiếu (D13 trong `docs/DECISIONS.md`). Fleiss κ là 0,82 cho "cùng câu chuyện", 0,50 cho lan truyền
   văn bản và chỉ 0,30 cho "derived". Vì vậy nhóm lấy lan truyền văn bản làm mục tiêu chính và đọc kết quả "derived" một cách thận trọng.
   Hệ số P(text reuse) học từ 193 cặp do nhóm gán nhãn trước đó.
4. **Vì sao dùng LSH với 64 band, mỗi band 2 giá trị?** (Dương)
   Để không bỏ sót: cặp có Jaccard 0,2 vẫn được tìm thấy với xác suất 93%. Cặp thừa bị loại ở bước tính containment chính xác (≥ 0,1).
   TF-IDF cosine (≥ 0,35) bổ sung các cặp cùng chủ đề nhưng ít cụm từ chung.
5. **Crawl có hợp lệ không?** (Dương)
   Nhóm đọc robots.txt trước, mỗi trang một luồng, cách nhau ít nhất 1,5 giây, VOV 20 giây theo yêu cầu của trang.
   Repo chỉ có mã nguồn và số liệu thống kê, không có nội dung bài báo.
6. **Cạnh luôn đi theo thời gian thì cần gì Chu-Liu/Edmonds?** (Linh)
   Đúng: khi đó đồ thị không có chu trình, chọn cạnh vào tốt nhất cho mỗi nút là tối ưu. Thuật toán Chu-Liu/Edmonds cần cho phiên bản có
   dung sai thời gian, vì cạnh ngược giờ có thể tạo chu trình. Mạng tòa soạn trong slide dùng cây không có dung sai.
7. **Các trọng số 4, 2, 0,5 và điểm 5 lấy từ đâu?** (Linh)
   Nhóm đặt theo phán đoán cho dữ liệu thật. Chỉ có 9 câu chuyện có nguồn gốc nằm trong đồ thị, quá ít để ước lượng sáu tham số.
   Dung sai 3 giờ và mức phạt 2 được chọn trên dữ liệu tổng hợp.
8. **Modularity 0,079 thì có thật là có cộng đồng không?** (Linh)
   Rất yếu. Louvain tách VietnamPlus, VTV, VOV khỏi các báo còn lại, NMI 0,65 với loại cơ quan chủ quản. Chỉ có 9 tòa soạn nên đây là
   mô tả, không phải kết luận thống kê.
9. **Cây có tìm nguồn gốc tốt hơn cách đơn giản không?** (Bảo)
   Trên dữ liệu thật thì không: cây có dung sai và cách đếm nguồn được ghi nhiều nhất cùng đạt 0,19, trần là 9/43 = 0,21. Trên dữ liệu tổng hợp,
   khi không nhiễu hai cách cũng bằng nhau (0,93); khi nhiễu 60 phút, cây còn 0,81, đếm nguồn còn 0,65. Dữ liệu tổng hợp có cùng giả định với
   phương pháp, nên đây là kết quả khi giả định đúng. Cây cho thêm bài gốc của từng bài, tức là cấu trúc lan truyền.
10. **Câu chuyện từ nguồn ngoài lan nhanh hơn, có phải vì nguồn ngoài không?** (Bảo)
    Chưa kết luận được nhân quả. Câu chuyện càng nhiều bài thì càng dễ có một bài ghi nguồn. Số liệu chỉ mô tả: 4,7 so với 3,4 bài,
    3,1 so với 3,9 giờ đến tòa soạn thứ ba. Cây không sâu hơn khi chỉ tính chuỗi giữa các bài báo.
