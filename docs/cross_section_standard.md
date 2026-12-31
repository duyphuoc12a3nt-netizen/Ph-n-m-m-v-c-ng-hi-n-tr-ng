# Chuẩn Cấu trúc Trắc ngang CAD (`trac ngang chuan.dxf`)

> **Nguồn trích xuất thật:** Đọc trực tiếp toàn bộ `184` thực thể (`73 TEXT`, `67 LINE`, `43 LWPOLYLINE`, `1 INSERT`) trong `trac ngang chuan.dxf` bằng `ezdxf`.  
> **Cấu hình nạp tự động trong phần mềm:** [`core/cross_section_profile.json`](../core/cross_section_profile.json).

---

## 1. Hệ tọa độ, Đơn vị & Mức so sánh (MSS)
- **Đơn vị hình học:** `1 đơn vị CAD = 1.0 mét` (tỷ lệ thực `1:1` theo mét, mặc dù header `$INSUNITS = 1`).
- **Trục tim tuyến (`entdauco`):**
  - Đoạn thẳng đứng `LINE (34.083, 18.736) → (34.083, 24.216)`, block `DauCo` tại `(34.083, 24.216)`, chữ lý trình `KM0+087.90` và tên cọc `Cọc: 29a`.
  - **Quy đổi tọa độ ngang về tim đường:** $X_{\text{rel}} = X_{\text{CAD}} - X_{\text{tim}}$ ($X_{\text{tim}} = 34.083$; $X < 0$ là Trái/Thượng lưu, $X > 0$ là Phải/Hạ lưu).
- **Mức so sánh (`MSS`):**
  - Layer `MSSTracNgang` chứa chữ `MSS: 0.00` ⇒ cao độ mức so sánh $Z_{\text{MSS}} = 0.00\text{ m}$.
  - Đường đỉnh khung bảng trên layer `enttntunhien` (đồng thời là chân của toàn bộ đường gióng đứng `linedongtn` và `DuongdongTK`) nằm tại $Y_{\text{MSS}} = 9.216$.
  - **Quy đổi cao độ thực:** $Z_{\text{thực}} = (Y_{\text{CAD}} - Y_{\text{MSS}}) + Z_{\text{MSS}}$.
  - *Kiểm chứng:* tại tim ($X = 34.083$), `plinetntn` có $Y = 18.736 \Rightarrow Z_{\text{TN}} = 18.736 - 9.216 = 9.520\text{ m}$ (khớp chính xác text `'9.52'` trên bảng); `Mat duong 1 Trai` có $Y = 18.751 \Rightarrow Z_{\text{tim}} = 18.751 - 9.216 = 9.535\text{ m}$ (khớp chính xác text `'9.54'` trên bảng `DienTKTN`).

---

## 2. Danh sách Layer phân loại trong `trac ngang chuan.dxf`

| Nhóm đối tượng | Tên Layer gốc | Màu ACI | Kiểu nét | Thực thể chính | Vai trò & Quy tắc bóc tách |
| :--- | :--- | :-: | :--- | :--- | :--- |
| **ĐTN (Mặt đất tự nhiên)** | `plinetntn` | 3 (Xanh lá) | Continuous | `1 LWPOLYLINE` (20 đỉnh) | Chuỗi điểm `(X, Z)` mặt đất tự nhiên từ `X = -21.00 m` đến `+20.99 m` |
| **Tim tuyến & Lý trình** | `entdauco` | 3 (Xanh lá) | Continuous | `1 LINE`, `1 INSERT`, `2 TEXT` | Xác định gốc `X_tim`, lý trình (`KM0+087.90`) và số cọc |
| **Mặt đường xe chạy** | `Mat duong 1 Trai`<br>`Mat duong 1 Phai` | 1 (Đỏ) | Continuous | `2 LWPOLYLINE` | Phần xe chạy 2 bên: `7.20 m` trái + `7.20 m` phải, độ dốc `2.00%`, xác định $Z_{\text{tim}}$ |
| **Lề gia cố / Rãnh đan** | `Ranh dan Trai`<br>`Ranh dan Phai` | 4 (Cyan) | Continuous | `2 LWPOLYLINE` | Rãnh đan / lề gia cố rộng `0.30 m` mỗi bên, dốc `5.00%` |
| **Vỉa hè / Lề ngoài** | `Via he Trai`<br>`Via he Phai` | 3 (Xanh lá) | Continuous | `2 LWPOLYLINE` | Bó vỉa `0.25 m` + mặt vỉa hè `5.75 m` (`6.00 m`/bên, dốc `2.00%`), xác định vai đường trái/phải |
| **Mái taluy đào/đắp** | `Taluy Trai`<br>`Taluy Phai` | 1 (Đỏ) | Continuous | `2 LWPOLYLINE` | Mái đắp hai bên: `1:1.50` (`dx/dz = 1.50`), từ vai đường xuống chân taluy gặp ĐTN |
| **Mức so sánh (MSS)** | `MSSTracNgang` | 5 (Xanh dương) | Continuous | `1 TEXT` | Chuỗi `MSS: 0.00` xác định cao độ gốc so sánh |
| **Bảng & Số liệu ĐTN** | `enttntunhien` | 3 (Xanh lá) | Continuous | `26 LINE`, `38 TEXT` | Đường chuẩn đỉnh bảng `Y_MSS = 9.216`, bảng cao độ TN & khoảng cách mia |
| **Ghi chú TK, độ dốc** | `DienTKTN` | 2 (Vàng) | Continuous | `32 TEXT`, `6 LWPOLY`, `11 LINE` | Text `2%%%`, `5%%%`, `1:1.50`, bề rộng lẻ `7.20 / 0.30 / 0.25 / 5.75`, cao độ TK `9.54` |
| **Đường gióng đứng** | `linedongtn`, `DuongdongTK` | 8 / 2 | Continuous | `18` & `11 LINE` | Đường gióng từ ĐTN & nền thiết kế xuống đúng đường chuẩn `Y_MSS = 9.216` |
| **Kết cấu áo đường & bó vỉa** | `BTNC16`, `BTNC19`, `CPDD 1/2`, `K98`, `Gạch`, `Vua`, `BT lot`, `BT`, `Dem`, ... | 8 / 2 / 36 | Continuous | `LWPOLYLINE` | Các lớp kết cấu áo đường & vỉa hè (bỏ qua khi bóc đường mặt trên nền đường) |

---

## 3. Kết quả kiểm chứng trích xuất trực tiếp từ `trac ngang chuan.dxf`
- **Lý trình:** `KM0+087.90` (Cọc `29a`)
- **Cao độ tim đường $Z_{\text{tim}}$:** `9.535 m` (`9.54 m`), cao độ vai trái/phải $Z_{\text{vai,T}} = Z_{\text{vai,P}} = 9.616\text{ m}$ (`9.62 m`)
- **Bề rộng nền đường $B_{\text{nền}}$:** `27.00 m` (`B_trái = 13.50 m`, `B_phải = 13.50 m`)
- **Bề rộng mặt đường xe chạy $B_{\text{mặt}}$:** `14.40 m` (`7.20 m` trái + `7.20 m` phải), độ dốc ngang $i_{\text{mặt}} = 2.00\%$
- **Bề rộng lề gia cố (Rãnh đan) $B_{\text{lề,gc}}$:** `0.30 m` mỗi bên (dốc `5.00%`); **Lề ngoài (Vỉa hè):** `6.00 m` mỗi bên (dốc mặt vỉa hè $i_{\text{lề}} = 2.00\%$)
- **Mái taluy:** Trái đắp `1:1.50`, Phải đắp `1:1.50`
- **Đường mặt đất tự nhiên (ĐTN):** `20` đỉnh thô trên `plinetntn` (`X = -21.00 m .. +20.99 m`), sau lọc trùng điểm cách nhau `< 0.05 m` còn **`18` điểm sạch** sắp xếp tăng dần theo `X`.
