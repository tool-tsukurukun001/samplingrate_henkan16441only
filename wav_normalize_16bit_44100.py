"""
指定フォルダ内の WAV を走査し、16bit / 44,100 Hz 以外だけ 16bit 44.1kHz に変換する（CLI）。
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import soundfile as sf

from wav_normalize_core import iter_wav_files, needs_conversion, run_conversion


def analyze_only(paths: list[Path]) -> None:
    ok = 0
    bad = 0
    for p in paths:
        try:
            with sf.SoundFile(p) as f:
                need, sr, sub = needs_conversion(f)
                ch = f.channels
            if need:
                bad += 1
                print(f"[要変換] {p}  sr={sr}  subtype={sub!r}  ch={ch}")
            else:
                ok += 1
                print(f"[OK]     {p}")
        except Exception as e:
            bad += 1
            print(f"[エラー] {p}: {e}", file=sys.stderr)
    print(f"\n集計: OK={ok}  要変換/エラー={bad}")


def main() -> None:
    ap = argparse.ArgumentParser(
        description="フォルダ内の WAV を調べ、16bit 44.1kHz 以外だけ変換する。",
    )
    ap.add_argument(
        "folder",
        nargs="?",
        default=Path("."),
        type=Path,
        help="対象フォルダ（省略時はカレントディレクトリ）",
    )
    ap.add_argument(
        "-r",
        "--recursive",
        action="store_true",
        help="サブフォルダも再帰的に検索",
    )
    ap.add_argument(
        "-n",
        "--dry-run",
        action="store_true",
        help="変換せず、対象ファイルの一覧だけ表示",
    )
    ap.add_argument(
        "--analyze-only",
        action="store_true",
        help="全ファイルの sr/subtype を表示（変換しない）",
    )
    g = ap.add_mutually_exclusive_group()
    g.add_argument(
        "--in-place",
        action="store_true",
        help="元ファイルを上書き（要変換のファイルのみ）",
    )
    g.add_argument(
        "--out-dir",
        type=Path,
        default=None,
        help="変換後の保存先（省略時は <folder>/_normalized_wav にフォルダ構造を保って出力）",
    )
    ap.add_argument(
        "--no-backup-inplace",
        action="store_true",
        help="--in-place 時に元を .wav.bak にコピーしない（既定はコピーする）",
    )
    args = ap.parse_args()
    root = args.folder.expanduser().resolve()
    if not root.is_dir():
        sys.exit(
            f"フォルダがありません: {root}\n"
            "  ※ 説明にあった「D:\\path\\to\\folder」は例です。エクスプローラでコピーした実在パスを指定してください。"
        )

    paths = iter_wav_files(root, args.recursive)
    if not paths:
        print("WAV ファイルが見つかりませんでした。")
        return

    if args.analyze_only:
        analyze_only(paths)
        return

    if args.dry_run:
        for p in paths:
            try:
                with sf.SoundFile(p) as f:
                    need, sr, sub = needs_conversion(f)
                    ch = f.channels
                if need:
                    print(f"[dry-run] {p}  sr={sr}  subtype={sub!r}  ch={ch}")
                else:
                    print(f"[スキップ] {p}")
            except Exception as e:
                print(f"[エラー] {p}: {e}", file=sys.stderr)
        return

    out_dir: Path | None = args.out_dir.expanduser().resolve() if args.out_dir else None
    run_conversion(
        root,
        recursive=args.recursive,
        in_place=args.in_place,
        out_dir=out_dir,
        backup_before_inplace=not args.no_backup_inplace,
    )


if __name__ == "__main__":
    main()
