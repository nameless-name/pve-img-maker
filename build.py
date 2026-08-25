#!/usr/bin/env python3
"""
Interactive QCOW2 Image Builder with optional Dry Run mode.
"""
import sys
from datetime import datetime
from pathlib import Path
import curses

# === Configuration ===
IMAGE_SIZE = '32G'
DOWNLOAD_DIR = Path('./download').resolve()
OUTPUT_DIR = Path('./output').resolve()
TEMP_DIR = Path('/dev/shm/img-maker').resolve()

BASE_IMAGE_URLS = {
    'debian-stable': 'https://cdimage.debian.org/images/cloud/trixie/latest/debian-13-genericcloud-amd64.qcow2',
    'ubuntu-2204': 'https://cloud-images.ubuntu.com/jammy/current/jammy-server-cloudimg-amd64.img',
    'ubuntu-2404': 'https://cloud-images.ubuntu.com/noble/current/noble-server-cloudimg-amd64.img',
}

# Global dry run flag
DRY_RUN = '--dry-run' in sys.argv

def run_cmd(cmd):
    if DRY_RUN:
        print(f"[Dry Run] $ {' '.join(str(c) for c in cmd)}")
    else:
        print(f"$ {' '.join(str(c) for c in cmd)}")
        import os
        os.system(' '.join(str(c) for c in cmd))

def tui_single_select(prompt, options):
    selected = 0
    def curses_main(stdscr):
        nonlocal selected
        curses.curs_set(0) # 隐藏光标
        while True:
            stdscr.clear()
            stdscr.addstr(0, 0, prompt)
            for i, opt in enumerate(options):
                prefix = "> " if i == selected else "  "
                style = curses.A_REVERSE if i == selected else curses.A_NORMAL
                stdscr.addstr(i + 2, 0, f"{prefix}{opt}", style)
            key = stdscr.getch()
            if key == curses.KEY_UP and selected > 0:
                selected -= 1
            elif key == curses.KEY_DOWN and selected < len(options) - 1:
                selected += 1
            elif key in [10, 13]:
                break
    curses.wrapper(curses_main)
    return options[selected]

def tui_ordered_multi_select(options):
    selected = []
    current = 0

    def curses_main(stdscr):
        nonlocal current
        curses.curs_set(0)
        while True:
            stdscr.clear()
            stdscr.addstr(
                0, 0,
                "↑↓ 移动, 空格 选/取消, 回车 确认"
            )
            for i, opt in enumerate(options):
                if opt in selected:
                    prefix = f"[{selected.index(opt)+1}]"
                else:
                    prefix = "[ ]"
                line = f"{prefix} {opt}"
                style = curses.A_REVERSE if i == current else curses.A_NORMAL
                stdscr.addstr(i + 2, 0, line, style)

            key = stdscr.getch()
            if key == curses.KEY_UP and current > 0:
                current -= 1
            elif key == curses.KEY_DOWN and current < len(options) - 1:
                current += 1
            elif key == ord(' '):
                # 切换选中状态
                if options[current] in selected:
                    selected.remove(options[current])
                else:
                    selected.append(options[current])
            elif key in [10, 13]:  # Enter
                break
    curses.wrapper(curses_main)
    return selected

def main():
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    # OS selection
    os_tag = tui_single_select("Select target OS:", list(BASE_IMAGE_URLS.keys()))
    base_url = BASE_IMAGE_URLS[os_tag]
    base_name = Path(base_url).name
    base_path = DOWNLOAD_DIR.joinpath(base_name)
    script_dir = Path('script').joinpath(os_tag)

    # Validate script files
    base_script = script_dir.joinpath('base')
    clean_script = script_dir.joinpath('clean')
    if not base_script.is_file():
        sys.exit(f"❌ Missing script: {base_script}")
    if not clean_script.is_file():
        sys.exit(f"❌ Missing script: {clean_script}")

    # Choose customization scripts
    all_scripts = sorted(
        f.name for f in script_dir.iterdir()
        if f.is_file() and f.name not in ['base', 'clean']
    )
    middle_scripts = tui_ordered_multi_select(all_scripts) if all_scripts else []
    scripts = ['base'] + middle_scripts + ['clean']

    # Prepare directories
    DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    workdir = TEMP_DIR.joinpath('img-maker-build', timestamp)
    workdir.mkdir(parents=True, exist_ok=True)
    tmpdir = TEMP_DIR.joinpath('tmp')
    tmpdir.mkdir(parents=True, exist_ok=True)

    # Download if needed
    if not base_path.exists():
        run_cmd(["axel", base_url, '-o', str(base_path)])
    else:
        print(f"✅ Using existing image: {base_path}")

    # Download miniconda if needed
    miniconda_path = DOWNLOAD_DIR.joinpath('Miniconda3-latest-Linux-x86_64.sh')
    miniconda_url = 'https://repo.anaconda.com/miniconda/Miniconda3-latest-Linux-x86_64.sh'
    if not miniconda_path.exists():
        run_cmd(["axel", miniconda_url, '-o', str(miniconda_path)])
    else:
        print(f"✅ Using existing miniconda: {miniconda_path}")

    # Image paths
    image_path = workdir.joinpath(f"{timestamp}.img")
    compressed_path = workdir.joinpath(f"{timestamp}-compressed.img")

    # Build and customize
    run_cmd(['qemu-img', 'create', '-f', 'qcow2', str(image_path), IMAGE_SIZE])
    run_cmd(['virt-resize', '--expand', '/dev/sda1', str(base_path), str(image_path)])
    customize_cmd = ['virt-customize', '--smp', '32', '-m', '8192', '-a', str(image_path)]
    for s in scripts:
        customize_cmd += ['--commands-from-file', str(script_dir.joinpath(s))]
    run_cmd(customize_cmd)

    # Compress
    run_cmd(['virt-sparsify', '--compress', '--tmp', str(tmpdir), str(image_path), str(compressed_path)])

    # Final file name
    tag = os_tag + ('-' + '-'.join(middle_scripts) if middle_scripts else '')
    final_img = f"{tag}-{timestamp}.img"
    final_dest = OUTPUT_DIR.joinpath(final_img)
    run_cmd(['cp', str(compressed_path), str(final_dest)])
    run_cmd(['rm', '-r', str(workdir)])
    print(f"\n📋 Scripts used: {' -> '.join(scripts)}")
    print(f"\n🎉 Final image ready at: {final_dest}")

if __name__ == '__main__':
    main()

