# FoobarLite

Ứng dụng nghe nhạc gọn nhẹ trên Windows lấy cảm hứng từ **foobar2000**, hỗ trợ đa định dạng âm thanh và đóng gói sẵn thành `.exe` kèm các thư viện `.dll`.

## Tính năng chính
* **Hỗ trợ đa định dạng:** MP3, FLAC, APE (Monkey's Audio), WAV, AAC, M4A, OGG, Opus, WMA, ALAC, WavPack (`.wv`), AIFF.
* **Quản lý Playlist linh hoạt:**
  * Hỗ trợ nhiều tab playlist (`Ctrl+T` tạo mới, double-click tab để đổi tên).
  * Thêm từng file (`Ctrl+O`), thêm cả thư mục kèm thư mục con (`Ctrl+D`), hoặc kéo & thả (Drag & Drop) từ Windows Explorer.
  * Nhập/xuất playlist chuẩn `.m3u` / `.m3u8`, di chuyển thứ tự bài hát, tìm kiếm/lọc nhanh (`Ctrl+F`).
  * Tự động lưu phiên làm việc (danh sách phát, âm lượng, chế độ phát, giao diện).
* **Giao diện foobar2000 tối giản:**
  * Khung trái hiển thị ảnh bìa (embedded cover art hoặc ảnh `cover.jpg`/`folder.jpg` cùng thư mục) và thông số kỹ thuật (Codec, Bitrate, Sample Rate, Bit Depth, Channels).
  * Chế độ phát: `Default`, `Repeat (Playlist)`, `Repeat (Track)`, `Shuffle`.
  * Hỗ trợ giao diện Sáng / Tối (`View -> Dark Theme`).

## Phím tắt
* `Space`: Play / Pause
* `Enter`: Phát bài đang chọn
* `Delete`: Xóa bài đang chọn khỏi playlist
* `Left` / `Right`: Tua lùi / tới 5 giây
* `Ctrl+Left` / `Ctrl+Right`: Bài trước / Bài tiếp theo
* `Ctrl+Up` / `Ctrl+Down`: Tăng / giảm âm lượng 5%
* `Ctrl+O`: Mở file nhạc
* `Ctrl+D`: Thêm thư mục vào playlist
* `Ctrl+F`: Lọc nhanh trong playlist
* `Ctrl+T`: Tạo tab playlist mới

## Chạy từ mã nguồn (Python 3.13+)
```powershell
python -m pip install -r requirements.txt
python main.py
```

## Chạy kiểm thử tự động
```powershell
python -m pytest -v
```

## Đóng gói ra `.exe` và `.dll`
```powershell
python -m PyInstaller --clean --noconfirm foobar_lite.spec
```
Kết quả nằm trong thư mục `dist/FoobarLite/` gồm `FoobarLite.exe` và thư mục `_internal/` chứa các file `.dll`. Khi chia sẻ hoặc đăng lên **GitHub Releases**, hãy nén nguyên thư mục `dist/FoobarLite/` thành một file `.zip`.
