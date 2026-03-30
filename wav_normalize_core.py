"""
16bit / 44.1kHz への WAV 正規化（CLI・GUI 共通）。
ディザは付けない（float→PCM_16 の量子化のみ）。
"""
from __future__ import annotations

import math
import os
import shutil
import tempfile
from collections.abc import Callable
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy import signal

TARGET_SR = 44100
TARGET_SUBTYPE = "PCM_16"


def inplace_backup_path(path: Path) -> Path:
    """上書き前退避用: foo.wav -> foo.wav.bak（常に上書き）"""
    return path.with_name(path.name + ".bak")


def verify_output_wav(
    wav_path: Path,
    *,
    expected_sr: int,
    expected_subtype_upper: str,
    expected_channels: int,
    expected_frames: int,
    frame_tolerance: int = 2,
) -> tuple[bool, str | None]:
    """書き込み直後の WAV を読み戻し、形式と長さが想定どおりか確認する。"""
    try:
        with sf.SoundFile(wav_path) as f:
            if int(f.samplerate) != expected_sr:
                return False, f"samplerate が {f.samplerate}（期待 {expected_sr}）"
            sub = (f.subtype or "").upper()
            if sub != expected_subtype_upper:
                return False, f"subtype が {f.subtype!r}（期待 {expected_subtype_upper}）"
            if f.channels != expected_channels:
                return False, f"ch が {f.channels}（期待 {expected_channels}）"
            n = len(f)
            if abs(n - expected_frames) > frame_tolerance:
                return False, f"フレーム数が {n}（期待 {expected_frames}±{frame_tolerance}）"
        return True, None
    except Exception as e:
        return False, str(e)


def needs_conversion(info: sf.SoundFile) -> tuple[bool, int, str | None]:
    sr = int(info.samplerate)
    sub = (info.subtype or "").upper()
    if sr == TARGET_SR and sub == TARGET_SUBTYPE:
        return False, sr, info.subtype
    return True, sr, info.subtype


def resample_audio(data: np.ndarray, orig_sr: int, target_sr: int) -> np.ndarray:
    if orig_sr == target_sr:
        return data
    g = math.gcd(orig_sr, target_sr)
    up = target_sr // g
    down = orig_sr // g
    if data.ndim == 1:
        return signal.resample_poly(data, up, down)
    out = np.empty((int(round(data.shape[0] * target_sr / orig_sr)), data.shape[1]), dtype=np.float64)
    for ch in range(data.shape[1]):
        out[:, ch] = signal.resample_poly(data[:, ch], up, down)
    return out.astype(np.float32, copy=False)


def iter_wav_files(root: Path, recursive: bool) -> list[Path]:
    if recursive:
        return sorted(p for p in root.rglob("*") if p.suffix.lower() == ".wav")
    return sorted(p for p in root.iterdir() if p.is_file() and p.suffix.lower() == ".wav")


def convert_file(
    path: Path,
    dest: Path | None,
    *,
    in_place: bool,
    dry_run: bool = False,
    backup_before_inplace: bool = False,
    log: Callable[[str], None] | None = None,
) -> bool:
    L = log or print
    try:
        with sf.SoundFile(path) as f:
            need, sr, sub = needs_conversion(f)
            channels = f.channels
        if not need:
            return False
        if dry_run:
            L(f"[dry-run] {path}  sr={sr}  subtype={sub!r}  ch={channels}")
            return True

        data, orig_sr = sf.read(path, always_2d=True, dtype="float32")
        data = resample_audio(data, int(orig_sr), TARGET_SR)
        expected_frames = int(data.shape[0])

        if in_place:
            fd, tmp = tempfile.mkstemp(suffix=".wav", dir=path.parent)
            tmp_path = Path(tmp)
            os.close(fd)
            try:
                sf.write(tmp_path, data, TARGET_SR, subtype=TARGET_SUBTYPE, format="WAV")
                vok, verr = verify_output_wav(
                    tmp_path,
                    expected_sr=TARGET_SR,
                    expected_subtype_upper=TARGET_SUBTYPE,
                    expected_channels=channels,
                    expected_frames=expected_frames,
                )
                if not vok:
                    tmp_path.unlink(missing_ok=True)
                    L(f"[失敗] {path}: 出力検証に失敗: {verr}")
                    return False
                if backup_before_inplace:
                    bak = inplace_backup_path(path)
                    shutil.copy2(path, bak)
                    L(f"[バックアップ] {bak}")
                shutil.move(str(tmp_path), str(path))
            except Exception:
                tmp_path.unlink(missing_ok=True)
                raise
        else:
            assert dest is not None
            dest.parent.mkdir(parents=True, exist_ok=True)
            if dest.resolve() == path.resolve():
                raise ValueError(f"出力先が入力と同一です: {path}")
            sf.write(dest, data, TARGET_SR, subtype=TARGET_SUBTYPE, format="WAV")
            vok, verr = verify_output_wav(
                dest,
                expected_sr=TARGET_SR,
                expected_subtype_upper=TARGET_SUBTYPE,
                expected_channels=channels,
                expected_frames=expected_frames,
            )
            if not vok:
                dest.unlink(missing_ok=True)
                L(f"[失敗] {path}: 出力検証に失敗: {verr}")
                return False
            L(f"[書き出し] {path} -> {dest}")
        L(f"[変換済] {path}  {sr} Hz {sub!r} -> {TARGET_SR} Hz {TARGET_SUBTYPE}")
        return True
    except Exception as e:
        L(f"[失敗] {path}: {e}")
        return False


def run_conversion(
    root: Path,
    *,
    recursive: bool,
    in_place: bool,
    out_dir: Path | None,
    backup_before_inplace: bool = True,
    log: Callable[[str], None] | None = None,
) -> dict[str, int]:
    L = log or print
    paths = iter_wav_files(root, recursive)
    if not paths:
        L("WAV ファイルが見つかりませんでした。")
        return {"converted": 0, "skipped": 0, "failed": 0, "total": 0}

    resolved_out: Path | None
    if in_place:
        resolved_out = None
    else:
        resolved_out = (out_dir or (root / "_normalized_wav")).expanduser().resolve()
        resolved_out.mkdir(parents=True, exist_ok=True)

    converted = 0
    skipped = 0
    failed = 0
    for p in paths:
        try:
            with sf.SoundFile(p) as f:
                need, _, _ = needs_conversion(f)
            if not need:
                skipped += 1
                continue
        except Exception as e:
            L(f"[スキップ/エラー] {p}: {e}")
            failed += 1
            continue
        dest: Path | None = None
        if not in_place:
            assert resolved_out is not None
            dest = resolved_out / p.relative_to(root)
        ok = convert_file(
            p,
            dest,
            in_place=in_place,
            dry_run=False,
            backup_before_inplace=backup_before_inplace if in_place else False,
            log=L,
        )
        if ok:
            converted += 1
        else:
            failed += 1

    L(f"\n完了: 変換={converted}  スキップ(既に16bit44.1k)={skipped}  失敗={failed}")
    return {
        "converted": converted,
        "skipped": skipped,
        "failed": failed,
        "total": len(paths),
    }
