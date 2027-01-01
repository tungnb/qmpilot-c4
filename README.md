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
- Bản vá không khớp: không đẩy gì, comma giữ bản cũ, và mở một issue ghi rõ đoạn nào không khớp. Issue tự đóng khi đồng bộ lại được.

Workflow chỉ kiểm tra bản vá khớp và đúng cú pháp Python, không kiểm tra trên xe.

Chạy ngay: tab **Actions** → **Đồng bộ qmpilot** → **Run workflow**, để nguyên các ô.

Đổi bản vá: sửa `qmpilot.patch` trên nhánh `sync`, lần chạy sau tự dựng lại.

GitHub có thể tắt lịch chạy nếu repo không có hoạt động trong 60 ngày. Khi đó vào tab Actions và bấm bật lại.

## Giấy phép

Mã gốc theo giấy phép MIT, xem `LICENSE` và `LICENSE.md` trên nhánh `vf-staging-c4`.
