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

Bản vá làm cho Jetlink chạy qua dây LAN riêng giữa comma và điện thoại (mạng `192.168.61.x`) giống như qua cáp USB, và thêm một luật phanh cho VinFast. Các phần đổi cách chạy chỉ bật khi có file công tắc trên comma; không có file nào thì chạy như qmpilot gốc.

- **Luật giữ chặt**, bật bằng file `/data/jetlink_strict` (`settings.py`, `link.py`, `joining.py`): kết nối LAN dùng giới hạn giữ khung và thời hạn suy luận như cáp USB, không dùng luật nới lỏng cho Wi-Fi, và không chạy gối đầu (pipelining).
- **Early warp qua dây LAN**, bật bằng file `/data/jetlink_lan_ahead` (`tcp.py`, `joining.py`): gửi ảnh sang điện thoại sớm bằng datagram. Chỉ áp dụng khi cả hai đầu đều nằm trong `192.168.61.x`, Wi-Fi thường không bị ảnh hưởng.
- **`camera_clients`** (`sunnypilot/jetlink_adapter/__init__.py`): cho Jetlink kênh đọc camera riêng, ghép camera chính và camera phụ giống `modeld_v2`, để early warp có ảnh mà không phải chờ `modeld`.
- **`YieldingVipc`** (`sunnypilot/modeld_v2/yielding_vipc.py`, gọi từ `modeld.py`), cũng theo `/data/jetlink_lan_ahead`: lệnh chờ ảnh gốc giữ GIL suốt lúc chờ nên luồng early warp bị đứng. Lớp bọc này chờ từng nhịp ngắn để luồng đó được chạy.
- **Ngủ chờ khung**, bật bằng file `/data/jetlink_frame_sleep` (`yielding_vipc.py`): thay vì dò ảnh mỗi 0,5 ms suốt 50 ms, `modeld` ngủ một mạch tới 3 ms trước lúc khung kế tiếp phải tới rồi mới dò. Khung tới trễ hoặc bị rớt thì tự quay về dò như cũ. Chỉ có tác dụng khi có `/data/jetlink_lan_ahead`.
- **Thời gian giữ khung**, đặt bằng file `/data/jetlink_hold_ms` (`settings.py`, `model_state.py`, `lan.py`): số mili giây một khung chờ kết quả của chính nó trước khi phát lại kết quả khung trước. File chứa một số từ 20 đến 46, file rỗng nghĩa là 36, không có file là 46 như bản gốc. Chỉ áp cho kết nối LAN không chạy gối đầu.
- **Tự về gối đầu khi tụt lại**, bật bằng file `/data/jetlink_behind_pipeline` (`lan.py`, `joining.py`): model lớn tụt lại 2 lần trong một chuyến thì từ đó được dựng như Jetlink gốc dựng qua Wi-Fi (gối đầu, luật giữ khung của Wi-Fi, không early warp) cho tới hết chuyến. Không có file thì như cũ: về model nhỏ rồi thử lại đúng chế độ cũ. Chưa thử trên xe.
- **Dòng log early warp**, luôn có (`lan.py`, `joining.py`): mỗi lần model lớn vào qua LAN ghi một dòng `jetlink: early warp on for this join` hoặc `jetlink: early warp off for this join: <lý do>`, để biết vì sao ảnh không đi sớm.
- **Kiểm tra hàng ảnh trước khi dùng**, bật bằng file `/data/jetlink_ahead_check_first` (`ahead.py`): khung gửi sớm được đọc lại các hàng ảnh ngay khi `modeld` đưa khung tới, trước khi dùng. Khung có hàng bị đổi thì gửi lại nguyên khung (model không thấy ảnh lẫn), các khung sau đọc muộn thêm 0,1 ms (tối đa thêm 0,5 ms). Ba khung như vậy trong một phút thì tắt early warp như cũ. Không có file thì như trước: kiểm tra sau khi dùng, một lần lỗi là tắt hết chuyến.
- **Phanh theo nút đã bấm (VinFast)**, bật bằng file `/data/mads_adas_brake_cancels` và chỉ khi mục "Steering Mode on Brake Pedal" đặt là Remain Active (`sunnypilot/mads/vinfast_adas_brake.py`, gọi từ `sunnypilot/mads/mads.py`): bật bằng nút ADAS (ACC của xe chạy, qmpilot giữ cả tốc độ) thì đạp phanh tắt luôn cả lái; chỉ bật lái bằng SPD+ thì đạp phanh không tắt lái, bấm SPD- mới tắt. Lần bật sau cùng quyết định: ACC đã từng chạy thì phanh tắt lái cho tới khi lái tắt hẳn, kể cả khi ACC đã tự rớt trước đó; bật lại bằng SPD+ thì trở về chỉ lái. Chỉ sửa phần Python của `selfdrived`, không đụng firmware panda: ở Remain Active panda vẫn cho lái khi phanh, phần chặt hơn do `selfdrived` quyết định. Đặt Pause hoặc Disengage, hoặc xóa file, thì chạy như qmpilot gốc.

Bản vá kèm test cho các phần trên: phần Jetlink ở `jetlink_repo/tests/openpilot/test_lan.py`, `test_lan_fallback.py`, `jetlink_repo/tests/test_yielding_vipc.py` (chạy bằng `pytest` trong `jetlink_repo`), phần phanh ở `sunnypilot/mads/tests/test_vinfast_adas_brake.py` (chạy bằng `pytest` của qmpilot, trên comma).

## Giấy phép

Mã gốc theo giấy phép MIT, xem `LICENSE` và `LICENSE.md` trên nhánh `vf-staging-c4`.
