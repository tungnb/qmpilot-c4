# qmpilot-c4

Bản sao của [qmpilot-vn/openpilot](https://github.com/qmpilot-vn/openpilot) cho comma four, kèm vài tối ưu Jetlink qua dây LAN. Không phải kho chính thức của qmpilot.

| Nhánh | Nội dung |
|---|---|
| `vf-staging-c4` | `vf-staging-c4` của qmpilot + đúng 1 commit áp bản vá. Comma tải cập nhật từ đây. Đừng sửa tay: lần đồng bộ sau sẽ ghi đè. |
| `sync` | Workflow đồng bộ, `qmpilot.patch` và file này. Comma không dùng nhánh này. |

## Cách chạy

Khoảng 30 phút một lần, workflow **Đồng bộ qmpilot** xem qmpilot có gì mới:

- Không có gì mới: không làm gì.
- Có bản mới và bản vá khớp, biên dịch được: dựng lại `vf-staging-c4` và đẩy lên. Comma tự thấy bản mới.
- Bản vá không khớp: không đẩy gì, comma giữ bản cũ, và mở một issue nhãn `xung-dot-ban-va` ghi rõ đoạn nào không khớp và cách xử lý. Issue tự đóng khi đồng bộ lại được.

Workflow chỉ kiểm tra bản vá khớp và đúng cú pháp Python, không kiểm tra trên xe.

Chạy ngay: tab **Actions** → **Đồng bộ qmpilot** → **Run workflow**, để nguyên các ô.

Đổi bản vá: sửa `qmpilot.patch` trên nhánh `sync`, lần chạy sau tự dựng lại.

GitHub có thể tắt lịch chạy nếu repo không có hoạt động trong 60 ngày. Khi đó vào tab Actions và bấm bật lại.

## Từng phần của bản vá

Bản vá làm cho Jetlink chạy qua dây LAN riêng giữa comma và điện thoại (mạng `192.168.61.x`) giống như qua cáp USB. Các phần mới chỉ bật khi có file công tắc trên comma.

- **Luật giữ chặt**, bật bằng file `/data/jetlink_strict` (`settings.py`, `link.py`, `joining.py`): kết nối LAN dùng giới hạn giữ khung và thời hạn suy luận như cáp USB, không dùng luật nới lỏng cho Wi-Fi, và không chạy gối đầu (pipelining).
- **Early warp qua dây LAN**, bật bằng file `/data/jetlink_lan_ahead` (`tcp.py`, `joining.py`): gửi ảnh sang điện thoại sớm bằng datagram. Chỉ áp dụng khi cả hai đầu đều nằm trong `192.168.61.x`, Wi-Fi thường không bị ảnh hưởng.
- **`camera_clients`** (`sunnypilot/jetlink_adapter/__init__.py`): cho Jetlink kênh đọc camera riêng, ghép camera chính và camera phụ giống `modeld_v2`, để early warp có ảnh mà không phải chờ `modeld`.
- **`_YieldingVipc`** (`sunnypilot/modeld_v2/modeld.py`), cũng theo `/data/jetlink_lan_ahead`: lệnh chờ ảnh gốc giữ GIL suốt lúc chờ nên luồng early warp bị đứng. Lớp bọc này chờ từng nhịp ngắn để luồng đó được chạy.

## Giấy phép

Mã gốc theo giấy phép MIT, xem `LICENSE` và `LICENSE.md` trên nhánh `vf-staging-c4`.
