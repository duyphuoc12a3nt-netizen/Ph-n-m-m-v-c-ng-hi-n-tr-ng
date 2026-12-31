# SPEC: CulvertCAD Pro — Phần mềm Vẽ Cống Hiện Trạng từ Số liệu Khảo sát (AutoCAD DXF + PDF A3)

## 1. Tổng quan & Mục tiêu
Xây dựng ứng dụng desktop/web chạy cục bộ (**Python + Streamlit** hoặc **FastAPI + React/HTML Canvas**) giúp kỹ sư cầu đường nhập số liệu khảo sát mặt cắt ngang nền đường và cống hiện trạng, xem trước bản vẽ động tức thời và tự động xuất đồng thời:
1. **Tệp bản vẽ AutoCAD (`.dxf` — dùng `ezdxf`)**: đầy đủ Layer, nét vẽ, Dim, Hatch, 3 hình chiếu (Mặt cắt dọc, Mặt bằng, Mặt cắt ngang), bảng thông số và **lắp sẵn Khung tên A3 chuẩn theo tệp `KHUNG TÊN MẪU.dxf`**.
2. **Tệp bản vẽ in ấn (`.pdf` vector khổ A3 ngang `420 × 297 mm` — dùng `ReportLab` hoặc `matplotlib/WeasyPrint SVG-to-PDF`)**: đúng tỷ lệ bản vẽ (`1:50`, `1:100`, `1:200`), đúng độ dày nét in (CTB), hiển thị chuẩn tiếng Việt Unicode không lỗi font, hỗ trợ xuất 1 trang (1 cống) hoặc gộp nhiều trang A3 (cả tuyến từ Excel).

---

## 2. Cấu trúc Dự án Khuyến nghị
```text
culvert_cad_pro/
├── app.py                      # Giao diện 2 cột (Nhập liệu trái/phải + Xem trước CAD/A3)
├── core/
│   ├── models.py               # Dataclass/Pydantic cho 9 nhóm thông số (gồm TitleBlock)
│   ├── geometry.py             # Động cơ tính tọa độ 2D/3D (Mặt cắt dọc, Mặt bằng, MCN)
│   ├── validator.py            # Kiểm tra lỗi cao độ, nắp cống, độ dốc, giao điểm taluy
│   ├── titleblock_spec.py      # Tọa độ chuẩn mm của KHUNG TÊN MẪU.dxf (420x297)
│   ├── dxf_exporter.py         # Xuất DXF bằng ezdxf (nhúng template/vẽ khung tên + 3 hình chiếu)
│   ├── pdf_exporter.py         # Xuất PDF vector khổ A3 ngang đúng tỷ lệ & bảng nét CTB
│   └── batch_excel.py          # Đọc/xuất mẫu Excel nhập hàng loạt nhiều cống
├── templates/
│   └── KHUNG TÊN MẪU.dxf       # Tệp khung tên chuẩn (bảo toàn Logo & đường viền)
├── assets/
│   └── fonts/                  # Arial.ttf, Arialbd.ttf (nhúng vào PDF tránh lỗi tiếng Việt)
└── requirements.txt            # streamlit, ezdxf, reportlab, openpyxl, pandas, pydantic
```

---

## 3. Hệ tọa độ & Quy ước Hình học
- **Hệ tọa độ tính toán (Model Space):** đơn vị **mét (`m`)**.
  - Trục `X = 0.0` tại **tim đường**.
  - Quy ước `X < 0`: phía **Thượng lưu (Trái)**; `X > 0`: phía **Hạ lưu (Phải)**.
  - Trục `Y`: **Cao độ thực (`m`)** theo hệ cao độ khảo sát.
- **Tỷ lệ bản vẽ `1:S` (mặc định `S = 100`, hỗ trợ `50 / 100 / 150 / 200`):**
  - 1 mm trên giấy A3 tương ứng `S / 1000` mét trong Model Space (VD: tỷ lệ `1:100` $\Rightarrow$ `1 mm giấy = 0.1 m thực tế`, khung A3 `420 × 297 mm` ứng với `42.0 × 29.7 m`).
  - Vùng vẽ hữu dụng trong khung A3: `385 × 253 mm` $\Rightarrow$ tự động căn giữa 3 hình chiếu (**Mặt cắt dọc** ở trên-trái, **Mặt bằng** thẳng trục `X = 0` ở dưới-trái, **Mặt cắt ngang + Bảng thông số** ở bên phải) hoặc tự động đề xuất tỷ lệ `S` vừa khít khung.

---

## 4. Đặc tả 9 Nhóm Thông số Đầu vào (UI Tabs)

### Nhóm 1–8: Thông số Khảo sát Nền đường & Cống hiện trạng
1. **Thông tin định danh cống:** Lý trình (`Km...`), tên/ký hiệu cống, góc xiên $\alpha$ (mặc định $90^\circ$), tỷ lệ bản vẽ (`1:50`, `1:100`, `1:200`), chế độ chiều dài (`Tự động giao taluy` hoặc `Nhập đo thực tế`).
2. **Nền đường & Mái taluy (tách Trái/Phải hoặc đối xứng):**
   - Bề rộng nền đường $B_{trái}, B_{phải}$ (`m`); bề rộng phần xe chạy / lề gia cố.
   - Cao độ tim đường $Z_{tim}$ (`m`), cao độ vai trái $Z_{vai,T}$, vai phải $Z_{vai,P}$ (`m`).
   - Độ dốc mái taluy $1:m_{T}$, $1:m_{P}$ (VD `1:1.5`).
3. **Tuyến dọc đáy cống (3 điểm khống chế):**
   - Cao độ đáy cống tại thượng lưu $Z_{TL}$, tại tim đường $Z_{đáy,tim}$, tại hạ lưu $Z_{HL}$ (`m`).
   - Chiều dài thân cống $L_{TL}, L_{HL}$ (`m`) nếu chọn chế độ nhập thực tế (nếu chế độ tự động: giải phương trình giao điểm mặt ngoài bản nắp cống với đường mái taluy).
   - Tự động tính 2 đoạn độ dốc $i_1 = (Z_{TL} - Z_{đáy,tim})/L_{TL}$, $i_2 = (Z_{đáy,tim} - Z_{HL})/L_{HL}$ và độ dốc trung bình $i_{tb}$ (cho phép vẽ chính xác cả cống bị lún võng ở tim).
4. **Tiết diện thân cống (Cống hộp BTCT):**
   - Số cửa $n$ (`1, 2, 3...`), khẩu độ thông thủy 1 cửa $B_0$ (`m`), chiều cao lòng cống $H_0$ (`m`).
   - Chiều dày bản nắp $t_t$, bản đáy $t_b$, vách ngoài $t_w$, vách giữa $t_{wm}$ (`m`), vát nách $c \times c$ (`m`), lớp đệm móng thân cống $t_{đệm,thân}$ (`m`).
5. **Đường mặt đất tự nhiên (ĐTN):**
   - Bảng nhập chuỗi điểm `(X_i, Z_i)` từ trái sang phải (thêm/xóa dòng, sắp xếp theo `X`, nút sinh tự động theo địa hình).
6. **Tường đầu (Headwall):**
   - Bật/tắt, vị trí (`Cả 2 đầu` / `Chỉ TL` / `Chỉ HL`), bề dày $t_{tđ}$, chiều cao gờ đỉnh trên nắp $h_{gờ}$, chiều sâu móng $d_{m,tđ}$, mở rộng vai mỗi bên $e_{tđ}$.
7. **Tường cánh (Wingwall):**
   - Bật/tắt, vị trí, tùy chọn đối xứng `TL = HL` hoặc nhập riêng: chiều dài chiếu dọc $L_{tc,TL}, L_{tc,HL}$, chiều cao đầu ngoài $H_{tc}$, góc mở loe $\alpha_{tc}$ (độ, VD $30^\circ$), bề dày $t_{tc}$, chiều sâu móng $d_{m,tc}$.
8. **Sân cống, Chân khay & Gia cố:**
   - Bật/tắt, chiều dài sân $L_{sc,TL}, L_{sc,HL}$, chiều dày bê tông sân $t_{sc}$, lớp đệm sân $t_{đệm}$, độ dốc sân $i_{sc}\%$, kích thước chân khay cuối sân ($b_{ck} \times h_{ck}$), chiều dài gia cố đá hộc tiếp nối $L_{gc}$.

---

### Nhóm 9 (Tab mới): Thông số Khung tên (Title Block — Chuẩn theo `KHUNG TÊN MẪU.dxf`)
Tạo một **Tab riêng trên giao diện ("Khung tên & Xuất hồ sơ")** cho phép lưu/tải cấu hình mặc định (file JSON `project_profile.json` để dùng lại cho toàn dự án) với đầy đủ các trường ánh xạ 1-1 vào khung tên mẫu:

| Mã biến (`key`) | Nhãn hiển thị trên UI | Giá trị mặc định (trích từ mẫu) | Vị trí trên Khung tên A3 |
| :--- | :--- | :--- | :--- |
| `chu_dau_tu_1` | Chủ đầu tư (Dòng 1) | `UBND THÀNH PHỐ ĐÀ NẴNG` | Cột 1 (Trên) |
| `chu_dau_tu_2` | Chủ đầu tư (Dòng 2) | `BAN QUẢN LÝ CÁC DỰ ÁN ĐẦU TƯ CƠ SỞ HẠ TẦNG ƯU TIÊN THÀNH PHỐ ĐÀ NẴNG` | Cột 1 (Dưới) |
| `tu_van_vn` | Đơn vị tư vấn (Tiếng Việt) | `CÔNG TY CP TƯ VẤN ĐTXD & PT CÔNG NGHỆ` | Cột 2 (Trên) |
| `tu_van_en` | Đơn vị tư vấn (Tiếng Anh) | `TECHNOLOGY DEVELOPMENT & INVESTMENT CONSULTANT JOINT STOCK COMPANY` | Cột 2 (Giữa) |
| `tu_van_diachi` | Địa chỉ / Tel / Email | `69 - Ly Thuong Kiet Street, Danang, Vietnam` (kèm Tel/Fax/Email) | Cột 2 (Dưới) |
| `chuc_danh_lanh_dao` | Chức danh lãnh đạo | `GIÁM ĐỐC` | Cột 3 (Trên) |
| `ten_lanh_dao` | Họ tên lãnh đạo | `THS. TRẦN HOÀI NAM` | Cột 3 (Dưới) |
| `quan_ly_ky_thuat` | Quản lý kỹ thuật | `NGUYỄN DŨNG` | Cột 4 |
| `chu_nhiem_du_an` | Chủ nhiệm dự án | `TRẦN HOÀI NAM` | Cột 5 |
| `phong_kstk` | Phòng KSTK | `NGUYỄN KIM SA` | Cột 6 |
| `chu_tri_chuc_danh` | Chức danh Chủ trì | `CHỦ TRÌ TK THOÁT NƯỚC` | Cột 7 (Tiêu đề) |
| `chu_tri_ten` | Họ tên Chủ trì | `NGUYỄN Đ. TRỌNG` | Cột 7 (Tên) |
| `kiem_tra` | Kiểm tra | `NGUYỄN KIM SA` | Cột 8 |
| `thiet_ke` | Thiết kế | `TRẦN DUY PHƯỚC` | Cột 9 |
| `giai_doan_tk` | Giai đoạn thiết kế | `BÁO CÁO NGHIÊN CỨU KHẢ THI ĐẦU TƯ XÂY DỰNG` | Cột 10 (Trên, gạch chân) |
| `ten_du_an_1` | Tên công trình / Dự án (Dòng 1) | `DỰ ÁN: TUYẾN ĐƯỜNG KẾT NỐI VỊ TRÍ SỐ 4 ĐẾN VỊ TRÍ SỐ 6` | Cột 10 (Giữa-Trên, màu đỏ) |
| `ten_du_an_2` | Tên công trình / Dự án (Dòng 2) | `KHU THƯƠNG MẠI TỰ DO THÀNH PHỐ ĐÀ NẴNG` | Cột 10 (Giữa-Dưới, màu đỏ) |
| `dia_diem` | Địa điểm xây dựng | `ĐỊA ĐIỂM: XÃ BÀ NÀ VÀ PHƯỜNG LIÊN CHIỂU, THÀNH PHỐ ĐÀ NẴNG` | Cột 10 (Dưới) |
| `ten_ban_ve` | Tên bản vẽ *(hỗ trợ auto theo lý trình)* | `CỐNG HỘP HIỆN TRẠNG {ly_trinh} ({n}x{B0}x{H0}m)` | Cột 11 (Phần trên) |
| `ty_le_text` | Tỷ lệ *(auto từ cài đặt tỷ lệ)* | `1:100` | Cột 11 – Ô 1 |
| `thang_nam` | Tháng/Năm | `12/2026` | Cột 11 – Ô 2 |
| `so_ban_ve` | Số bản vẽ *(auto tăng dần khi chạy batch)* | `TN-01` | Cột 11 – Ô 3 |
| `lan_xuat_ban` | Lần xuất bản | `01` | Cột 11 – Ô 4 |

---

## 5. Đặc tả Hình học Chính xác của Khung tên Mẫu (`KHUNG TÊN MẪU.dxf`)

Mọi kích thước tính theo hệ tọa độ khổ **A3 ngang `(0, 0) → (420, 297) mm`** (từ file gốc cộng tịnh tiến `dx = +420.0`, `dy = +297.0`):

### 5.1. Đường viền khổ giấy & Khung bản vẽ
- **Viền khổ A3 (`Defpoints`, không in):** hình chữ nhật `(0, 0) → (420, 297)`.
- **Khung viền trong (`sa`, ACI 1, nét đậm `0.7 mm`):** hình chữ nhật `(25, 10) → (410, 287)` (lề trái `25 mm`, trên/phải/dưới `10 mm`).
- **Đường đỉnh khung tên (`sa`, ACI 1, nét đậm `0.7 mm`):** đoạn ngang `(25, 34) → (410, 34)`.
- **Dải khung tên:** từ `X = 25.000` đến `X = 410.000` (tổng rộng **`385.000 mm`**), từ `Y = 10.000` đến `Y = 34.000` (tổng cao **`24.000 mm`**).
- **Ghi chú đường dẫn dọc lề trái (`IN`, xoay 90°):** tại `X = 9.13 mm, Y = 13.43 mm`, cao chữ `1.5 mm`.

### 5.2. Tọa độ chính xác 11 cột chính (`Y = 10.000 → 34.000 mm`)
| STT | Nội dung cột | `X_start` (mm) | `X_end` (mm) | Bề rộng (mm) | Phân chia hàng ngang bên trong |
| :-: | :--- | --: | --: | --: | :--- |
| 1 | Chủ đầu tư | `25.000` | `81.344` | `56.344` | Không kẻ ngang, MTEXT căn giữa (`H = 2.2–2.5 mm`) |
| 2 | Đơn vị tư vấn & Logo | `81.344` | `147.879` | `66.535` | Logo TDIC góc trên-trái (`X=82.3..100, Y=20.8..32.5`) + tên & địa chỉ |
| 3 | Giám đốc / Lãnh đạo | `147.879` | `180.375` | `32.496` | Chức danh ở `Y = 31.0`, khoảng ký ở giữa, tên ở `Y = 12.0` (`H = 1.5 mm`) |
| 4 | Quản lý kỹ thuật | `180.375` | `195.375` | `15.000` | Kẻ 2 đường ngang chung cho Cột 4–9 tại `Y = 27.516` và `Y = 13.945` |
| 5 | Chủ nhiệm dự án | `195.375` | `210.375` | `15.000` | — Nt — (Chức danh `Y=27.52..34`, Ký `Y=13.95..27.52`, Tên `Y=10..13.95`) |
| 6 | Phòng KSTK | `210.375` | `225.375` | `15.000` | — Nt — |
| 7 | Chủ trì TK thoát nước | `225.375` | `239.870` | `14.495` | — Nt — (`width_factor = 0.70` để tên không tràn cột) |
| 8 | Kiểm tra | `239.870` | `255.057` | `15.187` | — Nt — |
| 9 | Thiết kế | `255.057` | `270.375` | `15.318` | — Nt — |
| 10 | Thông tin Dự án & Công trình | `270.375` | `354.603` | `84.228` | Nhãn `Tên công trình:` (`Y=31.5`), Giai đoạn (`Y=31.7`, gạch chân), Tên dự án 2 dòng (`Y=23.9` & `18.6`, `H=2.5–2.8`, ACI 1), Địa điểm (`Y=13.2`, `H=2.0–2.3`) |
| 11 | Tên bản vẽ & Phát hành | `354.603` | `410.000` | `55.397` | Kẻ ngang tại `Y = 16.114`: trên là **Tên bản vẽ** (`H_box = 17.886 mm`), dưới chia 4 ô nhỏ (`H_box = 6.114 mm`) |

### 5.3. Tọa độ 4 ô nhỏ góc dưới-phải (Cột 11, `Y = 10.000 → 16.114 mm`)
| Ô | Nhãn | `X_start` (mm) | `X_end` (mm) | Bề rộng (mm) |
| :-: | :--- | --: | --: | --: |
| 11.1 | Tỷ lệ: | `354.603` | `369.437` | `14.834` |
| 11.2 | Tháng/Năm | `369.437` | `383.809` | `14.372` |
| 11.3 | Số bản vẽ | `383.809` | `396.069` | `12.260` |
| 11.4 | Lần xuất bản | `396.069` | `410.000` | `13.931` |

### 5.4. Chiến lược nhúng Khung tên vào DXF (Khuyến nghị)
- **Cách 1 (Ưu tiên — giữ 100% Logo & đường nét gốc):** Dùng `ezdxf.readfile("templates/KHUNG TÊN MẪU.dxf")` để copy toàn bộ đường viền `LWPOLYLINE`, `LINE` và 5 thực thể `HATCH` Logo TDIC vào một **Block `KHUNG_TEN_A3`** (đã tịnh tiến `(+420, +297)` về gốc `(0,0)`), bỏ qua các `TEXT`/`MTEXT` cũ dùng font TCVN3 và thay bằng các `TEXT`/`MTEXT` **Unicode (`Arial`)** căn giữa chuẩn trong từng ô từ dữ liệu người dùng nhập.
- **Cách 2 (Dự phòng khi không có file mẫu):** Tự động vẽ lại toàn bộ khung tên bằng `ezdxf` theo đúng bảng tọa độ mục 5.1–5.3 ở trên.
- Khi chèn Block `KHUNG_TEN_A3` vào bản vẽ tỷ lệ `1:S` (đơn vị mét): scale chèn `k = S / 1000.0`.

---

## 6. Quy chuẩn Layer AutoCAD & Bảng nét in PDF (CTB)
| Tên Layer | Màu ACI | Kiểu nét | Bề dày nét in PDF (mm) | Đối tượng |
| :--- | :-: | :--- | :-: | :--- |
| `KHUNG_VIEN` (`sa`) | 1 (Đỏ) | Continuous | `0.50 – 0.70` | Viền ngoài khung bản vẽ & đường đỉnh khung tên |
| `KHUNG_LUOI` (`text frame`) | 3 (Xanh lá) | Continuous | `0.15 – 0.18` | Đường chia cột/hàng và chữ trong khung tên |
| `NEN_DUONG` | 2 (Vàng) | Continuous | `0.35` | Mặt đường, vai đường, mái taluy |
| `CONG_BETONG` | 4 (Cyan) | Continuous | `0.35` | Đường bao thân cống hộp, vát nách |
| `TUONG_DAU_CANH` | 5 (Xanh dương) | Continuous | `0.30` | Tường đầu, tường cánh (nét liền & nét khuất `DASHED`) |
| `SAN_CONG` | 30 (Cam) | Continuous | `0.25` | Bê tông sân cống, chân khay |
| `LOP_DEM_GIACO` | 9 (Xám) | Continuous | `0.15` | Lớp đệm bê tông lót/đá dăm, đá hộc gia cố |
| `DAT_TU_NHIEN` | 8 (Xám đậm) | DASHDOT | `0.20` | Đường mặt đất tự nhiên + vạch xiên ĐTN |
| `HATCH_BT` | 8 (Xám) | AR-CONC / SOLID | `0.10` | Hatch mặt cắt bê tông |
| `TIM_DUONG` | 1 (Đỏ) | CENTER | `0.15` | Trục tim đường `X = 0`, ký hiệu tim |
| `KICH_THUOC` | 3 (Xanh lá) | Continuous | `0.13` | Toàn bộ DimStyle (`1:S`), mũi tên/gạch xiên |
| `CAO_DO` | 6 (Tím) | Continuous | `0.15` | Ký hiệu cao độ $\nabla$ & mũi tên độ dốc $i\%$ |
| `GHI_CHU` | 7 (Trắng/Đen) | Continuous | `0.18` | Tiêu đề hình chiếu, bảng thông số khảo sát |

---

## 7. Yêu cầu Động cơ Xuất File PDF Chuẩn In Ấn A3 (`pdf_exporter.py`)
1. **Khổ trang & Bố cục:**
   - Khổ **A3 ngang (`420 × 297 mm` = `1190.55 × 841.89 pt`)**, không lề thừa (vì khung đã có lề chuẩn `25/10/10/10 mm`).
   - Hỗ trợ chọn **Chế độ màu in PDF**: `Đen trắng kỹ thuật (Monochrome CTB — khuyến nghị in hồ sơ)` hoặc `Màu kỹ thuật (Color CAD)`.
2. **Độ chính xác tỷ lệ & Nét vẽ:**
   - Toàn bộ bản vẽ (Mặt cắt dọc, Mặt bằng, Mặt cắt ngang, ĐTN, Tường đầu/cánh, Sân cống, Bảng thông số và Khung tên A3) được dựng ở dạng **Vector thuần** bằng `ReportLab` (không chụp ảnh raster mờ).
   - Quy đổi tọa độ trực tiếp từ mét sang mm trên giấy theo đúng tỷ lệ `1:S`: `x_mm = origin_x_mm + x_m * (1000.0 / S)`.
   - Tự động tính `auto-fit scale` hoặc cảnh báo nếu bản vẽ ở tỷ lệ đang chọn vượt quá vùng vẽ `385 × 253 mm`.
3. **Font tiếng Việt & Co chữ tự động (Auto-fit Text):**
   - Nhúng font TrueType Unicode (`Arial.ttf` / `Arialbd.ttf` hoặc `DejaVuSans`) vào PDF.
   - Các ô hẹp trong khung tên (6 cột ký tên rộng `14.5–15.3 mm`, ô Tên dự án, ô Tên bản vẽ) phải có hàm tự động co `horizontal scale` (tối thiểu `0.65`) hoặc tự ngắt dòng `wrap` để **tuyệt đối không tràn đè đường kẻ ô**.
4. **Xuất hàng loạt (Batch PDF):**
   - Khi người dùng nạp file Excel khảo sát gồm $N$ cống, cho phép bấm 1 nút xuất ra **1 tệp PDF tổng hợp $N$ trang A3** (tự động cập nhật Tên bản vẽ theo lý trình và tăng dần Số bản vẽ `TN-01`, `TN-02`, ...).

---

## 8. Kiểm tra Hợp lệ (Validation Rules)
Hiển thị cảnh báo rõ ràng trên UI (màu đỏ = lỗi chặn/cảnh báo nặng, màu vàng = lưu ý):
1. Đỉnh nắp cống tại tim (`Z_đáy_tim + t_b + H_0 + t_t`) cao hơn cao độ tim đường `Z_tim` $\rightarrow$ báo lỗi hình học.
2. Chiều dày đất đắp trên cống `h_đắp < 0.50 m` $\rightarrow$ cảnh báo cống nông cần kiểm tra cấu tạo bản nắp chịu tải trực tiếp.
3. Chênh lệch cao độ đáy cống giữa thượng lưu và hạ lưu gây độ dốc ngược (`Z_TL < Z_HL`) hoặc độ dốc `i < 0.5%` (dễ bồi lắng) / `i > 10%` (dễ xói lở) $\rightarrow$ cảnh báo kỹ thuật.
4. Cống bị võng giữa (`Z_đáy_tim < min(Z_TL, Z_HL)`) $\rightarrow$ ghi chú "Hiện trạng cống bị lún võng tại tim đường".
5. Kiểm tra kích thước bản vẽ ở tỷ lệ `1:S` so với khung A3 (`385 × 253 mm`) $\rightarrow$ tự gợi ý tỷ lệ phù hợp (`1:50`, `1:100`, `1:150`, `1:200`).

---

## 9. Bộ Test Kiểm chứng Bắt buộc (Acceptance Criteria)
1. **Test 1 — Cống hộp 1 cửa chuẩn:** $B_{trái}=B_{phải}=6.0m$, $Z_{tim}=10.0m$, $Z_{vai}=9.88m$, taluy `1:1.5`, cống `2.0×2.0m`, dày `0.25m`, $Z_{TL}=6.50m, Z_{tim,đáy}=6.35m, Z_{HL}=6.20m$, có ĐTN + tường đầu + tường cánh $30^\circ$ + sân cống 2 đầu $\rightarrow$ Xuất `.dxf` mở được ngay trong AutoCAD không báo lỗi `Audit/Recover`, xuất `.pdf` hiển thị sắc nét đúng khung tên A3.
2. **Test 2 — Kiểm tra kích thước khung tên:** Đo lại bằng lệnh `DIST` trong AutoCAD trên file `.dxf` xuất ra (ở tỷ lệ `1:100`): khung ngoài = `42.0 × 29.7 m`, lề trái = `2.5 m`, chiều cao dải khung tên = `2.4 m`, 6 cột ký tên đều khớp tọa độ mục 5.2.
3. **Test 3 — Kiểm tra chữ tiếng Việt dài:** Nhập tên dự án dài 90 ký tự và họ tên kỹ sư dài (`NGUYỄN TRẦN HOÀNG PHƯƠNG`) $\rightarrow$ tự động co bề ngang / xuống dòng gọn trong ô, không tràn nét kẻ trên cả `.dxf` và `.pdf`.
4. **Test 4 — Nhập Excel hàng loạt:** Nạp file Excel 5 cống $\rightarrow$ xuất 1 file `.dxf` (5 khung A3 xếp hàng ngang cách nhau `10 m`) và 1 file `.pdf` gồm 5 trang A3 đánh số `TN-01` đến `TN-05`.