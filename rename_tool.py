import os
import re
import sys
import uuid

# Đảm bảo in tiếng Việt không bị lỗi font/mã hóa trên Windows Console (cp1252/cp437)
if sys.platform.startswith("win"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except AttributeError:
        pass

IGNORED_SYSTEM_FILES = {"run.bat", "desktop.ini", "thumbs.db", ".ds_store"}


def natural_sort_key(filename):
    """
    Sắp xếp theo thứ tự tự nhiên (Natural Sort) cho cả số và phân cảnh chữ:
    Ví dụ: 01.1, 01.2, 01, 02, ..., 10, 10a, 10b, 11...
    """
    return [int(text) if text.isdigit() else text.lower() for text in re.split(r"(\d+)", filename)]


def pick_folder_gui():
    """Mở hộp thoại chọn thư mục giao diện đồ họa nếu người dùng không muốn nhập tay."""
    try:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        folder = filedialog.askdirectory(title="Chọn thư mục chứa các file cần đổi tên")
        root.destroy()
        return folder
    except Exception:
        return ""


def get_target_files(folder_path):
    """Lấy danh sách các file hợp lệ trong thư mục và sắp xếp theo thứ tự tự nhiên."""
    all_entries = os.listdir(folder_path)
    current_script_name = os.path.basename(__file__).lower()

    files = [
        f for f in all_entries
        if os.path.isfile(os.path.join(folder_path, f))
        and f.lower() != current_script_name
        and f.lower() not in IGNORED_SYSTEM_FILES
    ]
    files.sort(key=natural_sort_key)
    return files


def build_strip_underscore_plan(files):
    """Chế độ 1: Cắt bỏ toàn bộ từ dấu gạch dưới '_' đầu tiên trở về sau."""
    rename_plan = []
    skipped_files = []

    for filename in files:
        name_without_ext, ext = os.path.splitext(filename)

        if "_" in name_without_ext:
            prefix = name_without_ext.split("_", 1)[0].strip()

            if prefix:
                new_filename = f"{prefix}{ext}"
                if new_filename != filename:
                    rename_plan.append((filename, new_filename))
                else:
                    skipped_files.append((filename, "Tên file đã đúng chuẩn (không có phần sau '_')"))
            else:
                skipped_files.append((filename, "Không có ký tự nào đứng trước dấu '_'"))
        else:
            skipped_files.append((filename, "Không chứa dấu '_'"))

    return rename_plan, skipped_files


def detect_padding_width(files, start_num=1):
    """
    Tự động xác định số chữ số đệm (01, 02... hay 001, 002...)
    dựa trên tổng số file và định dạng số hiện có của các file.
    """
    if not files:
        return 2

    max_num = start_num + len(files) - 1
    min_digits = len(str(max_num))

    leading_matches = [re.match(r"^(\d+)", f) for f in files]
    existing_widths = [len(m.group(1)) for m in leading_matches if m]
    has_zero_pad = any(
        m.group(1).startswith("0") and len(m.group(1)) > 1
        for m in leading_matches if m
    )

    if has_zero_pad and existing_widths:
        return max([min_digits] + existing_widths)
    return max(min_digits, 2 if len(files) >= 10 else 1)


def extract_suffix_after_number(stem):
    """Tách phần tên phía sau cụm số thứ tự đầu tiên (vd: '01.1_canh1' -> '_canh1')."""
    match = re.match(r"^\s*\d+(?:\.\d+)*", stem)
    if not match:
        return f"_{stem}" if stem else ""

    rest = stem[match.end():]
    if not rest:
        return ""
    if rest[0] in ("_", "-", " ", "."):
        return rest
    return f"_{rest}"


def build_renumber_plan(files, start_num=1, width=None, naming_mode="number_only", prefix=""):
    """
    Chế độ 2: Đánh lại số thứ tự liên tiếp cho toàn bộ file theo thứ tự hiện tại.
    Ví dụ: 01.1, 01.2, 01..10 -> 01, 02, 03..12.
    """
    if width is None:
        width = detect_padding_width(files, start_num=start_num)

    rename_plan = []
    skipped_files = []

    for offset, filename in enumerate(files):
        _, ext = os.path.splitext(filename)
        stem, _ = os.path.splitext(filename)
        num_str = str(start_num + offset).zfill(width)

        if naming_mode == "keep_suffix":
            suffix = extract_suffix_after_number(stem)
            new_filename = f"{num_str}{suffix}{ext}"
        elif naming_mode == "prefix":
            new_filename = f"{prefix}{num_str}{ext}"
        else:
            new_filename = f"{num_str}{ext}"

        if new_filename != filename:
            rename_plan.append((filename, new_filename))
        else:
            skipped_files.append((filename, "Đã đúng số thứ tự"))

    return rename_plan, skipped_files


def validate_rename_plan(files, rename_plan):
    """Kiểm tra trùng lặp tên đích và xung đột với file có sẵn trong thư mục."""
    norm = (lambda s: s.lower()) if os.name == "nt" else (lambda s: s)

    new_names_norm = [norm(target) for _, target in rename_plan]
    seen = set()
    duplicates = []
    for _, target in rename_plan:
        key = norm(target)
        if new_names_norm.count(key) > 1 and key not in seen:
            duplicates.append(target)
            seen.add(key)

    if duplicates:
        lines = ["[!] CẢNH BÁO: Phát hiện các file sau khi đổi tên sẽ bị trùng nhau:"]
        lines.extend(f"  - {dup}" for dup in duplicates)
        lines.append("Huỷ thao tác để đảm bảo an toàn, không làm mất file.")
        return False, lines

    existing_file_norm = {norm(f) for f in files}
    moving_src_norm = {norm(src) for src, _ in rename_plan}
    conflicts = []
    for old_name, new_name in rename_plan:
        new_key = norm(new_name)
        if new_key in existing_file_norm and new_key != norm(old_name):
            if new_key not in moving_src_norm:
                conflicts.append(new_name)

    if conflicts:
        lines = ["[!] CẢNH BÁO: Tên mới bị trùng với file đã có sẵn trong thư mục:"]
        lines.extend(f"  - {c}" for c in conflicts)
        lines.append("Huỷ thao tác để bảo vệ dữ liệu.")
        return False, lines

    return True, []


def execute_rename_plan(folder_path, rename_plan):
    """
    Thực hiện đổi tên an toàn 2 bước qua tên tạm để tránh xung đột (vd: 01 -> 03 khi 03 đang tồn tại).
    Tự động khôi phục tên cũ nếu có lỗi xảy ra ở bước 1.
    """
    temp_prefix = f"__temp_rename_{uuid.uuid4().hex[:8]}_"
    staged = []

    try:
        # Bước 1: Đổi toàn bộ sang tên tạm
        for idx, (old_name, new_name) in enumerate(rename_plan):
            temp_name = f"{temp_prefix}{idx}_{new_name}"
            src_path = os.path.join(folder_path, old_name)
            temp_path = os.path.join(folder_path, temp_name)
            os.rename(src_path, temp_path)
            staged.append((old_name, temp_name, new_name))

        # Bước 2: Đổi từ tên tạm sang tên đích
        success_count = 0
        for _, temp_name, new_name in staged:
            temp_path = os.path.join(folder_path, temp_name)
            dst_path = os.path.join(folder_path, new_name)
            os.rename(temp_path, dst_path)
            success_count += 1

        print(f"\n[+] THÀNH CÔNG: Đã đổi tên hoàn tất {success_count} file!")
        return True
    except Exception as e:
        print(f"\n[-] Xảy ra lỗi trong quá trình đổi tên: {e}")
        # Khôi phục các file đang ở trạng thái tên tạm (nếu bước 2 chưa chạy)
        for old_name, temp_name, _ in staged:
            temp_path = os.path.join(folder_path, temp_name)
            old_path = os.path.join(folder_path, old_name)
            if os.path.exists(temp_path) and not os.path.exists(old_path):
                try:
                    os.rename(temp_path, old_path)
                except OSError:
                    pass
        return False


def preview_and_execute(folder_path, files, rename_plan, skipped_files, empty_message):
    """Hiển thị bảng xem trước, xác nhận và tiến hành đổi tên."""
    if not rename_plan:
        print(empty_message)
        if skipped_files:
            print("\nDanh sách file giữ nguyên:")
            for f, reason in skipped_files:
                print(f"  - {f} ({reason})")
        return

    is_valid, error_lines = validate_rename_plan(files, rename_plan)
    if not is_valid:
        for line in error_lines:
            print(line)
        return

    print("\n" + "=" * 70)
    print(f"{'STT':<5} | {'TÊN FILE GỐC':<35} -> {'TÊN MỚI':<20}")
    print("=" * 70)
    for idx, (old_name, new_name) in enumerate(rename_plan, start=1):
        print(f"{idx:<5} | {old_name:<35} -> {new_name:<20}")
    print("=" * 70)
    print(f"Tổng cộng có {len(rename_plan)} file sẽ được đổi tên.")
    if skipped_files:
        print(f"Giữ nguyên {len(skipped_files)} file không cần xử lý.")

    confirm = input("\nBạn có chắc chắn muốn đổi tên các file trên không? (y/n): ").strip().lower()
    if confirm not in ["y", "yes"]:
        print("[*] Đã huỷ thao tác đổi tên.")
        return

    execute_rename_plan(folder_path, rename_plan)


def prompt_renumber_options(files):
    """Hỏi các tuỳ chọn đánh lại số thứ tự (nhấn Enter để dùng mặc định)."""
    print("\n--- TUỲ CHỌN ĐÁNH LẠI SỐ THỨ TỰ ---")

    while True:
        start_input = input("Số bắt đầu (mặc định 1): ").strip()
        if not start_input:
            start_num = 1
            break
        if start_input.isdigit():
            start_num = int(start_input)
            break
        print("[-] Vui lòng nhập số nguyên không âm (vd: 0, 1, 10...).")

    auto_width = detect_padding_width(files, start_num=start_num)
    example_start = str(start_num).zfill(auto_width)
    while True:
        width_input = input(
            f"Số chữ số hiển thị, vd 2 -> 01, 1 -> 1 (mặc định {auto_width} -> {example_start}): "
        ).strip()
        if not width_input:
            width = auto_width
            break
        if width_input.isdigit() and int(width_input) >= 1:
            width = int(width_input)
            break
        print("[-] Vui lòng nhập số nguyên >= 1.")

    print("Kiểu đặt tên:")
    print(f"  [1] Chỉ dùng số thứ tự (vd: {str(start_num).zfill(width)}.png) [Mặc định]")
    print(f"  [2] Giữ phần tên sau số cũ (vd: 01.1_abc.png -> {str(start_num).zfill(width)}_abc.png)")
    print(f"  [3] Thêm tiền tố cố định + số (vd: Canh_{str(start_num).zfill(width)}.png)")

    style_choice = input("Chọn kiểu đặt tên (1/2/3, mặc định 1): ").strip()
    prefix = ""
    if style_choice == "2":
        naming_mode = "keep_suffix"
    elif style_choice == "3":
        naming_mode = "prefix"
        prefix = input("Nhập tiền tố muốn thêm (vd: Canh_): ")
    else:
        naming_mode = "number_only"

    return start_num, width, naming_mode, prefix


def process_renaming(folder_path, mode="1"):
    if not os.path.isdir(folder_path):
        print(f"[-] Lỗi: Thư mục không tồn tại: {folder_path}")
        return

    files = get_target_files(folder_path)
    if not files:
        print("[-] Thư mục không có file nào để xử lý.")
        return

    if mode == "2":
        start_num, width, naming_mode, prefix = prompt_renumber_options(files)
        rename_plan, skipped_files = build_renumber_plan(
            files,
            start_num=start_num,
            width=width,
            naming_mode=naming_mode,
            prefix=prefix,
        )
        preview_and_execute(
            folder_path,
            files,
            rename_plan,
            skipped_files,
            "[!] Tất cả các file đã đúng số thứ tự, không cần đổi tên.",
        )
    else:
        rename_plan, skipped_files = build_strip_underscore_plan(files)
        preview_and_execute(
            folder_path,
            files,
            rename_plan,
            skipped_files,
            "[!] Không có file nào chứa dấu gạch dưới '_' cần cắt đổi tên.",
        )


def main():
    print("=" * 70)
    print("               TOOL ĐỔI TÊN & ĐÁNH SỐ THỨ TỰ FILE")
    print("  Hỗ trợ số thứ tự (01, 02...), chèn số (01.1, 01.2) và phân cảnh (10a)")
    print("=" * 70)
    print("Chọn chức năng:")
    print("  [1] Cắt tên file từ dấu gạch dưới '_' về sau (vd: 10a_abc.png -> 10a.png)")
    print("  [2] Đánh lại số thứ tự các file (vd: 01.1, 01.2, 01..10 -> 01, 02, 03..12)")

    mode = ""
    while mode not in ("1", "2"):
        mode = input("Nhập lựa chọn (1 hoặc 2): ").strip()
        if mode not in ("1", "2"):
            print("[-] Lựa chọn không hợp lệ. Vui lòng nhập 1 hoặc 2.")

    folder_path = ""
    # Nếu truyền đường dẫn qua dòng lệnh: python rename_tool.py "path/to/folder"
    if len(sys.argv) > 1:
        folder_path = sys.argv[1].strip()

    if not folder_path:
        print("\nNhập đường dẫn thư mục cần xử lý:")
        print("  - Bạn có thể kéo thả thư mục vào cửa sổ này")
        print("  - Hoặc bấm ENTER luôn để mở cửa sổ chọn thư mục")
        user_input = input("Đường dẫn: ").strip()

        # Loại bỏ dấu ngoặc kép nếu kéo thả thư mục trên Windows
        user_input = user_input.strip("\"'")

        if not user_input:
            print("[*] Đang mở cửa sổ chọn thư mục...")
            folder_path = pick_folder_gui()
            if not folder_path:
                print("[-] Bạn chưa chọn thư mục nào. Chương trình kết thúc.")
                return
        else:
            folder_path = user_input

    process_renaming(folder_path, mode=mode)
    try:
        input("\nNhấn phím Enter để thoát...")
    except (EOFError, KeyboardInterrupt):
        pass


if __name__ == "__main__":
    main()
