# CulvertCAD Pro — Phần mềm Vẽ Cống Hiện Trạng (AutoCAD DXF + PDF A3)

**CulvertCAD Pro** là ứng dụng web viết bằng **Python + Streamlit** dành cho kỹ sư cầu đường – thoát nước: nhập số liệu khảo sát nền đường và cống hộp hiện trạng, xem trước bản vẽ tương tác tức thời và xuất trực tiếp:
- **Bản vẽ AutoCAD (`.dxf` — `ezdxf`)**: đầy đủ Layer, DimStyle theo chuẩn `BẢN VẼ MẪU.dwg` & `TDIC-plot.ctb`, Hatch, 3 hình chiếu (*Mặt cắt dọc*, *Mặt bằng*, *Mặt cắt ngang*), đầy đủ kích thước cho thân cống, tường đầu, tường cánh, sân cống, chân khay, sân gia cố, bảng thông số khảo sát và **Khung tên A3 chuẩn (`420 × 297 mm`)**.
- **Bản vẽ PDF Vector khổ A3 ngang (`.pdf` — `ReportLab`)**: nhúng sẵn font mã nguồn mở **Arimo Unicode** hỗ trợ 100% tiếng Việt trên cả Windows và Linux (Streamlit Cloud), hỗ trợ chế độ in **Đen trắng kỹ thuật (CTB)** hoặc **Màu CAD**.

---

## Tính năng nổi bật
1. **9 Tab nhập liệu trực quan:**
   - **Tab 1 — Thông tin:** Lý trình, ký hiệu, góc xiên $\alpha$, tỷ lệ `1:50 / 1:100 / 1:150 / 1:200`, chế độ tự động giao mái taluy hoặc nhập tay; kèm khối **Đơn vị & Logo công ty** (tải PNG/JPG/SVG ≤ 5 MB) và **7 nhân sự ký duyệt**.
   - **Tab 2 — Nền đường & Taluy:** Đối xứng hoặc tách Trái/Phải, bề rộng mặt đường, lề gia cố, cao độ tim/vai, độ dốc taluy $1:m$.
   - **Tab 3 — Tuyến dọc 3 cao độ đáy:** Thượng lưu – Tim đường – Hạ lưu (mô phỏng chuẩn cả hiện trạng cống bị lún võng ở tim).
   - **Tab 4 — Tiết diện thân cống:** Cống hộp 1–6 cửa, vát nách, bản nắp/đáy, vách ngoài/giữa, lớp đệm móng.
   - **Tab 5 — Đường mặt đất tự nhiên (X–Z):** Bảng nhập điểm tương tác, sắp xếp theo X và sinh nhanh theo cao độ đáy cống.
   - **Tab 6 — Tường đầu**, **Tab 7 — Tường cánh** (góc mở loe $\alpha_{tc}$), **Tab 8 — Sân cống, Chân khay & Gia cố đá hộc**.
   - **Tab 9 — Khung tên A3 & Xuất hàng loạt:** Lưu/tải cấu hình dự án JSON (kèm logo & thông tin đơn vị), nhập Excel hàng loạt để xuất gộp nhiều khung A3 (`.dxf`) và nhiều trang A3 (`.pdf`).
2. **Xem trước 2 chế độ:**
   - *Bản vẽ 3 hình chiếu* (giao diện CAD trực quan).
   - *Khổ giấy A3 có khung tên chuẩn* (WYSIWYG trực tiếp từ PDF vector).
3. **Kiểm tra hợp lệ tự động:** Cảnh báo đỉnh nắp vượt tim đường, cống nông ($h_{\text{đắp}} < 0.5\text{ m}$), độ dốc ngược/quá thoải/quá dốc, lún võng tim đường và gợi ý tỷ lệ vừa khung A3.

---

## Cấu trúc thư mục
```text
.
├── app.py                        # Giao diện Streamlit 2 cột (9 Tab nhập liệu + Xem trước)
├── requirements.txt              # Danh sách thư viện Python cho Local & Streamlit Cloud
├── .streamlit/config.toml        # Cấu hình chạy Streamlit Cloud
├── templates/
│   └── KHUNG TÊN MẪU.dxf         # Khung tên A3 chuẩn (420x297 mm)
├── assets/
│   ├── fonts/                    # Arimo-Regular.ttf & Arimo-Bold.ttf (Unicode tiếng Việt)
│   └── logos/                    # Thư mục lưu logo công ty người dùng tải lên
├── core/
│   ├── models.py                 # Mô hình dữ liệu Pydantic (tương thích ngược JSON)
│   ├── geometry.py               # Động cơ tính tọa độ 2D & bố cục A3
│   ├── validator.py              # Bộ quy tắc kiểm tra kỹ thuật
│   ├── cad_style_profile.json    # Chuẩn Layer, DimStyle, CTB trích từ BẢN VẼ MẪU.dwg
│   ├── cad_style.py              # Bộ nạp cad_style_profile.json
│   ├── titleblock_spec.py        # Tọa độ 11 cột khung tên A3 & tự co/ngắt dòng chữ
│   ├── logo_utils.py             # Chuẩn hóa & căn giữa logo PNG/JPG/SVG
│   ├── dxf_exporter.py           # Xuất bản vẽ AutoCAD (.dxf)
│   ├── pdf_exporter.py           # Xuất bản vẽ PDF vector khổ A3 (.pdf)
│   ├── batch_excel.py            # Nhập/xuất hàng loạt từ Excel
│   └── preview.py                # Dựng hình xem trước 3 hình chiếu & khổ A3
└── test_export.py                # Bộ 6 kịch bản kiểm thử tự động
```

---

## Chạy cục bộ trên máy tính (Windows / macOS / Linux)
```bash
pip install -r requirements.txt
streamlit run app.py
```
Trên Windows, có thể nhấp đúp tệp `CHAY_CULVERTCAD.bat`.

Kiểm thử tự động toàn bộ chức năng:
```bash
python test_export.py
```

---

## Triển khai miễn phí lên Streamlit Community Cloud
1. Đẩy toàn bộ mã nguồn thư mục này lên một kho lưu trữ (Repository) trên **GitHub** (đảm bảo giữ nguyên `templates/KHUNG TÊN MẪU.dxf` và `assets/fonts/Arimo-*.ttf`).
2. Truy cập [https://share.streamlit.io](https://share.streamlit.io) và đăng nhập bằng tài khoản GitHub.
3. Chọn **Create app** → **Deploy a public app from GitHub** → chọn đúng Repository, Branch (`main`), và Main file path là `app.py`.
4. Bấm **Deploy!** — Streamlit Cloud sẽ tự động cài thư viện từ `requirements.txt` và cấp đường dẫn web công khai để chia sẻ.
