# Quy chuẩn Trình bày CAD bóc tách từ `BẢN VẼ MẪU.dwg` & `TDIC-plot.ctb`

> **Nguồn dữ liệu thật:** Chuyển đổi trực tiếp từ `BẢN VẼ MẪU.dwg` bằng **AutoCAD 2024 (`accoreconsole.exe`)** sang `_ref_cache/mau_dwg_converted.dxf` (`16.39 MB`, `24,476` thực thể trong ModelSpace, Layout A3 `KM64+88.61` gắn bảng nét in **`TDIC-plot.ctb`**).  
> **Tệp cấu hình máy đọc trực tiếp:** [`core/cad_style_profile.json`](../core/cad_style_profile.json).

---

## 1. Hệ đơn vị & Bố cục tỷ lệ trong `BẢN VẼ MẪU.dwg`
- `$INSUNITS = 4` (mm trong file mẫu), `$LTSCALE = 1000.0`, `$DIMSCALE = 100.0`.
- Layout A3 `KM64+88.61` dùng bảng nét **`TDIC-plot.ctb`**, với các Viewport tỷ lệ chuẩn `1:40`, `1:50`, `1:65`, `1:125` (trong ModelSpace còn dùng `1:50`, `1:75`, `1:150`, `1:200`).
- **Quy đổi sang CulvertCAD Pro (đơn vị ModelSpace = mét, tỷ lệ `1:S`):**
  - Mọi kích thước trên giấy A3 (mm) nhân hệ số `k = S / 1000.0` để ra đơn vị mét trong ModelSpace (VD `1:100` ⇒ `k = 0.10 m/mm`).

---

## 2. Nét in & Layer (`TDIC-plot.ctb` + `BẢN VẼ MẪU.dwg`)

### 2.1. Bảng bề dày nét in thật đọc từ `TDIC-plot.ctb`
| Màu ACI | Bề dày in (mm) | Màu in CTB | Vai trò điển hình trong bản vẽ cống TDIC |
| :-: | --: | :--- | :--- |
| **1 (Đỏ)** | **`0.40`** | Đen | Viền khung bản vẽ, nét cắt đậm, ký hiệu tam giác cao độ `CD`, trục tim (`duong tim`) |
| **2 (Vàng)** | **`0.25`** | Đen | Nền đường, mái taluy, nét khuất (`Drad05` — `HIDDEN`) |
| **3 (Xanh lá)** | **`0.25`** | Đen | Nét thép/kết cấu phụ, sân cống, khung lưới |
| **4 (Cyan)** | **`0.30`** | Đen | Đường bao thân cống BTCT, tiêu đề hình chiếu, chữ số kích thước (`dimclrt=4`) |
| **5 (Xanh dương)** | **`0.25`** | Đen | Tường đầu, tường cánh |
| **6 (Tím)** | **`0.15`** | Đen | Ký hiệu phụ trợ, cao độ, mũi tên độ dốc |
| **7 (Trắng/Đen)** | **`0.30`** | Đen | Nét chính, chữ ghi chú, bảng thống kê |
| **8 (Xám đậm)** | **`0.09`** | Đen | **Đường kích thước & đường gióng (`dimclrd=8, dimclre=8`)**, **Hatch bê tông (`AR-CONC`, `ANSI31`)**, ĐTN |
| **9 (Xám nhạt)** | **`0.09`** | Đen | Lớp đệm bê tông lót, gia cố đá hộc, hatch phụ |
| **30 (Cam)** | `0.05` (Màu cam!) | **Cam (không đen)** | ⚠️ *Lưu ý:* Trong `TDIC-plot.ctb`, ACI 30 in ra màu cam siêu mảnh `0.05 mm` — cần chuyển layer `SAN_CONG` sang **ACI 3 (`0.25 mm` đen)** để không bị mờ/lệch màu khi in bằng `TDIC-plot.ctb`. |

### 2.2. Bảng Layer chuẩn áp dụng vào CulvertCAD Pro
| Layer | ACI | Linetype | Lineweight DXF | Nét in PDF CTB (mm) | Đối tượng |
| :--- | :-: | :--- | --: | --: | :--- |
| `KHUNG_VIEN` | 1 | Continuous | 0.40 mm (polyline 0.70) | 0.40 / 0.65 | Viền khung bản vẽ & đường đỉnh khung tên |
| `KHUNG_LUOI` | 3 | Continuous | 0.15 mm | 0.15 | Đường chia ô khung tên & lưới phụ |
| `NEN_DUONG` | 2 | Continuous | 0.25 mm | 0.25 | Mặt đường, vai đường, mái taluy |
| `CONG_BETONG` | 4 | Continuous | 0.30 mm | 0.30 | Đường bao thân cống hộp, vát nách |
| `TUONG_DAU_CANH` | 5 | Continuous | 0.25 mm | 0.25 | Tường đầu, tường cánh (liền & khuất `DASHED`) |
| `SAN_CONG` | 3 | Continuous | 0.25 mm | 0.25 | Bê tông sân cống, chân khay |
| `LOP_DEM_GIACO` | 9 | Continuous | 0.09 mm | 0.12 | Lớp đệm móng, lớp đệm sân, gia cố đá hộc |
| `DAT_TU_NHIEN` | 8 | DASHDOT | 0.09 mm | 0.15 | Đường mặt đất tự nhiên + vạch xiên ĐTN |
| `HATCH_BT` | 8 | Continuous | 0.09 mm | 0.09 | Hatch bê tông (`AR-CONC`), đệm (`AR-SAND`), đá hộc (`GRAVEL`) |
| `TIM_DUONG` | 1 | CENTER | 0.15 mm | 0.15 | Trục tim đường & tim cống |
| `KICH_THUOC` | 8 | Continuous | 0.09 mm | 0.09 | Đường kích thước & đường gióng (chữ Dim ACI 4) |
| `CAO_DO` | 6 | Continuous | 0.15 mm | 0.15 | Ký hiệu cao độ `CD` & mũi tên độ dốc `mx1` |
| `GHI_CHU` | 7 | Continuous | 0.25 mm | 0.22 | Tiêu đề hình chiếu, ghi chú kỹ thuật, bảng thông số |

---

## 3. Cỡ chữ & Text Style (`BẢN VẼ MẪU.dwg`)
- Trong `BẢN VẼ MẪU.dwg`: font chính là `VNARIALN.TTF` (TCVN3 Arial Narrow, `Drad01`/`arialn`/`KARIAL`), `VHARIAL.TTF` (`Drad02`/`ARIALH`), kèm `arial.ttf` (Unicode `Arial`, 85 thực thể).
- **Quy đổi chuẩn Unicode cho CulvertCAD Pro:** dùng `ARIAL_UNI` (`arial.ttf`, `width_factor = 0.85` giữ dáng hẹp sắc nét như `VNARIALN.TTF`) và `ARIAL_BOLD` (`arialbd.ttf`, `width_factor = 0.90`).
- **Tỷ lệ cỡ chữ trên giấy A3 (đã kiểm chứng trên tất cả tỷ lệ `1:40`, `1:50`, `1:75`, `1:150`, `1:200` của mẫu):**
  - **Tiêu đề hình chiếu** (`%%UCẮT DỌC...`, `%%UMẶT BẰNG...`, `%%UCẮT NGANG...`): **`3.0 mm`**, in hoa, **gạch chân (`%%U`)**, ACI 4.
  - **Ghi chú kỹ thuật & Cao độ (`CD`, `Elevd`)**: **`1.8 mm`**.
  - **Chữ số kích thước (`dimtxt`)**: **`1.8 mm`**.
  - **Độ dốc (`i1`, `i2`)**: **`1.6 mm`**.
  - **Bảng thông số**: Tiêu đề **`2.1 mm`**, nội dung ô **`1.6 mm`**.

---

## 4. Quy cách Dim & DimStyle (`1`, `D50`, `D75`, `D150`, `D200`, `1-50`)
Trích xuất từ `1,958` thực thể `DIMENSION` trong `BẢN VẼ MẪU.dwg`:
- **Kiểu đầu mũi tên (`DIMBLK`):** `""` (**Closed Filled Arrow** — mũi tên đặc tiêu chuẩn AutoCAD, **không dùng gạch xiên architectural tick**).
- **Kích thước mũi tên (`DIMASZ`):** **`1.2 mm`** trên giấy (`1.1–1.2 mm`).
- **Chiều cao chữ Dim (`DIMTXT`):** **`1.8 mm`** trên giấy.
- **Khoảng hở chân gióng (`DIMEXO`):** **`1.0 mm`** (hoặc `0.5 mm` với hình cắt chi tiết `<= 1:50`).
- **Độ vượt đường gióng (`DIMEXE`):** **`0.75 mm`** (`0.5–1.0 mm`).
- **Khoảng cách chữ tới đường Dim (`DIMGAP`):** **`0.55 mm`** (`0.5–0.6 mm`).
- **Vị trí chữ:** `DIMTAD = 1` (trên đường kích thước), `DIMTIH = 0`, `DIMTOH = 0` (xoay theo đường kích thước), `DIMTIX = 1`, `DIMTOFL = 1`.
- **Màu nét & chữ Dim:**
  - Đường kích thước & đường gióng: **`DIMCLRD = 8`, `DIMCLRE = 8`** (Xám đậm ⇒ in **`0.09 mm`** cực mảnh, không lấn nét kết cấu).
  - Chữ số kích thước: **`DIMCLRT = 4`** (Cyan ⇒ in **`0.30 mm`** rõ nét).
- **Đơn vị & làm tròn (`DIMDEC`):** Trong ModelSpace đơn vị mét của CulvertCAD Pro giữ `DIMDEC = 2` (hiển thị chính xác đến `0.01 m`, VD `15.84`, `2.00`).

---

## 5. Ký hiệu phụ trợ & Hatch
- **Ký hiệu cao độ (`Block CD`):** Tam giác ngược đỉnh tại điểm đo `(0, 0)`, rộng `1.8 mm` (`±0.9 mm`), cao `2.0 mm`, có **vạch ngang chân đỉnh `±0.48 mm`**, đường gióng ngang dài `8.0 mm`, số cao độ `h = 1.8 mm` (`ACI 4`).
- **Mũi tên độ dốc (`Block mx1`):** Mũi tên nét mảnh đầu nhọn mở (ngạnh dài `1.75 mm`, rộng `±0.45 mm`), chữ `i = ...%` cao `1.6 mm`.
- **Hatch:**
  - Bê tông kết cấu: `AR-CONC` / `ANSI31` trên `HATCH_BT` (`ACI 8`, in `0.09 mm`).
  - Lớp đệm cát/đá dăm: `AR-SAND` (`ACI 8`).
  - Gia cố đá hộc: `GRAVEL` (`ACI 8`).

---

## 6. Pha 3 — Bảng đối chiếu chênh lệch (Diff) với CulvertCAD Pro trước cập nhật

| Hạng mục | CulvertCAD Pro (trước cập nhật) | Chuẩn `BẢN VẼ MẪU.dwg` + `TDIC-plot.ctb` | Đánh giá & Hướng đồng bộ |
| :--- | :--- | :--- | :--- |
| **Kiểu mũi tên Dim (PDF)** | Gạch xiên 45° (architectural tick) | **Mũi tên đặc (Closed Filled Arrow, `1.2 mm`)** | **Lệch** → Chuyển PDF sang mũi tên đặc chuẩn AutoCAD `1.2 mm` khớp 100% DXF `DIMBLK=""` |
| **Màu & nét đường Dim** | `dimclrd=3, dimclre=3, dimclrt=3`, PDF `0.13 mm` | **`dimclrd=8, dimclre=8` (`0.09 mm`), `dimclrt=4`** | **Lệch** → Đường Dim/gióng ACI 8 mảnh `0.09 mm`, chữ số ACI 4 sắc nét trên cả DXF & PDF |
| **Thông số DimStyle** | `dimtxt=2.0`, `dimasz=1.4`, `dimexe=1.4`, `dimgap=0.7` | **`dimtxt=1.8`, `dimasz=1.2`, `dimexe=0.75`, `dimgap=0.55`** | **Lệch nhẹ** → Đồng bộ đúng tỷ lệ gọn đẹp từ `BẢN VẼ MẪU.dwg` |
| **Layer `SAN_CONG`** | ACI 30 (Cam) | Trong `TDIC-plot.ctb`, ACI 30 in **màu cam `0.05 mm`** | **Lệch quan trọng** → Đổi sang **ACI 3 (`0.25 mm` đen)** trong DXF, giữ màu phân biệt dễ nhìn trên PDF chế độ Màu CAD |
| **Độ dày nét CTB** | `NEN_DUONG 0.35`, `CONG 0.35`, `TUONG 0.30`, `HATCH 0.10` | **`NEN_DUONG 0.25`, `CONG 0.30`, `TUONG 0.25`, `HATCH 0.09`** | **Lệch** → Nạp trực tiếp từ `core/cad_style_profile.json` theo `TDIC-plot.ctb` |
| **Tiêu đề hình chiếu** | `2.6–2.8 mm`, không gạch chân, ACI 7 | **`3.0 mm`, gạch chân (`%%U`), ACI 4** | **Lệch** → Nâng lên `3.0 mm`, bổ sung gạch chân chuẩn bản vẽ mẫu trên cả DXF & PDF |
| **Ký hiệu cao độ `CD`** | Tam giác `1.4×2.0`, không có vạch chân đỉnh | **Tam giác `1.8×2.0` (`±0.9`) + vạch chân `±0.48` + chữ `1.8 mm`** | **Lệch nhẹ** → Cập nhật hình học ký hiệu cao độ khớp `Block CD` thật |
| **Font & Width Factor** | `ARIAL_UNI` (`width=1.0`) | **`VNARIALN` hẹp (~`0.85`)** | **Cải tiến** → Giữ font **Unicode Arial** tránh lỗi tiếng Việt, đặt `width=0.85` trong `ARIAL_UNI` để chữ gọn như bản vẽ mẫu |
| **Khung tên A3 & Logo** | Đã khớp 100% `KHUNG TÊN MẪU.dxf` + hỗ trợ Logo công ty & 7 nhân sự | Khớp chuẩn TDIC A3 `420 × 297 mm` | **Đã khớp** → Giữ nguyên tương thích ngược 100% |
