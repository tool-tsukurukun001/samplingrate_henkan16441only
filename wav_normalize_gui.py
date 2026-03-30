"""
16bit / 44.1kHz WAV 正規化ツール（GUI）。tkinter 標準のみ。
"""
from __future__ import annotations

import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext, ttk

import soundfile as sf

from wav_normalize_core import iter_wav_files, needs_conversion, run_conversion

_GUI_DONE = "__GUI_DONE__"


def _browse_folder(entry: tk.Entry) -> None:
    p = filedialog.askdirectory()
    if p:
        entry.delete(0, tk.END)
        entry.insert(0, p)


class WavNormalizeApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("WAV 16bit / 44.1kHz 揃え")
        self.geometry("720x520")
        self.minsize(480, 360)

        self._log_q: queue.Queue[str] = queue.Queue()
        self._worker: threading.Thread | None = None

        pad = {"padx": 8, "pady": 4}
        frm = ttk.Frame(self, padding=8)
        frm.pack(fill=tk.BOTH, expand=True)

        ttk.Label(frm, text="対象フォルダ").grid(row=0, column=0, sticky=tk.W, **pad)
        self.folder_var = tk.StringVar()
        row0 = ttk.Frame(frm)
        row0.grid(row=1, column=0, columnspan=2, sticky=tk.EW, **pad)
        self.entry_folder = ttk.Entry(row0, textvariable=self.folder_var, width=56)
        self.entry_folder.pack(side=tk.LEFT, fill=tk.X, expand=True)
        ttk.Button(row0, text="参照…", command=lambda: _browse_folder(self.entry_folder)).pack(
            side=tk.LEFT, padx=(6, 0)
        )

        self.recursive_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            frm,
            text="サブフォルダも含めて再帰的に検索",
            variable=self.recursive_var,
        ).grid(row=2, column=0, columnspan=2, sticky=tk.W, **pad)

        ttk.Label(frm, text="出力").grid(row=3, column=0, sticky=tk.W, **pad)
        out_fr = ttk.Frame(frm)
        out_fr.grid(row=4, column=0, columnspan=2, sticky=tk.W, **pad)
        self.out_mode = tk.StringVar(value="subfolder")
        ttk.Radiobutton(
            out_fr,
            text="指定フォルダ内に _normalized_wav を作り、そこへフォルダ構造を保って出力（元ファイルは残す）",
            variable=self.out_mode,
            value="subfolder",
        ).pack(anchor=tk.W)
        ttk.Radiobutton(
            out_fr,
            text="元ファイルを上書き（要変換の WAV のみ）",
            variable=self.out_mode,
            value="inplace",
        ).pack(anchor=tk.W)

        self.backup_inplace_var = tk.BooleanVar(value=True)
        self.chk_backup = ttk.Checkbutton(
            frm,
            text="上書き時: 差し替え直前に元を .wav.bak にコピー（推奨・万が一の退避）",
            variable=self.backup_inplace_var,
        )
        self.chk_backup.grid(row=5, column=0, columnspan=2, sticky=tk.W, **pad)
        self.out_mode.trace_add("write", self._sync_backup_checkbox)

        btn_fr = ttk.Frame(frm)
        btn_fr.grid(row=6, column=0, columnspan=2, **pad)
        self.btn_scan = ttk.Button(btn_fr, text="内容を確認", command=self._on_scan)
        self.btn_scan.pack(side=tk.LEFT, padx=(0, 6))
        self.btn_run = ttk.Button(btn_fr, text="変換実行", command=self._on_run)
        self.btn_run.pack(side=tk.LEFT)

        ttk.Label(frm, text="ログ").grid(row=7, column=0, sticky=tk.W, **pad)
        self.log = scrolledtext.ScrolledText(frm, height=18, wrap=tk.WORD, state=tk.DISABLED)
        self.log.grid(row=8, column=0, columnspan=2, sticky=tk.NSEW, **pad)
        frm.rowconfigure(8, weight=1)
        frm.columnconfigure(0, weight=1)

        self._poll_log()
        self._sync_backup_checkbox()

    def _sync_backup_checkbox(self, *_args: object) -> None:
        st = tk.NORMAL if self.out_mode.get() == "inplace" else tk.DISABLED
        self.chk_backup.configure(state=st)

    def _append_log(self, line: str) -> None:
        self.log.configure(state=tk.NORMAL)
        self.log.insert(tk.END, line + "\n")
        self.log.see(tk.END)
        self.log.configure(state=tk.DISABLED)

    def _poll_log(self) -> None:
        try:
            while True:
                line = self._log_q.get_nowait()
                if line == _GUI_DONE:
                    self._set_busy(False)
                    self._worker = None
                else:
                    self._append_log(line)
        except queue.Empty:
            pass
        self.after(100, self._poll_log)

    def _set_busy(self, busy: bool) -> None:
        state = tk.DISABLED if busy else tk.NORMAL
        self.btn_scan.configure(state=state)
        self.btn_run.configure(state=state)

    def _resolve_root(self) -> Path | None:
        raw = self.folder_var.get().strip()
        if not raw:
            messagebox.showwarning("フォルダ", "対象フォルダを指定してください。")
            return None
        root = Path(raw).expanduser().resolve()
        if not root.is_dir():
            messagebox.showerror("フォルダ", f"フォルダがありません:\n{root}")
            return None
        return root

    def _on_scan(self) -> None:
        root = self._resolve_root()
        if root is None:
            return
        recursive = self.recursive_var.get()
        paths = iter_wav_files(root, recursive)
        self.log.configure(state=tk.NORMAL)
        self.log.delete("1.0", tk.END)
        self.log.configure(state=tk.DISABLED)
        if not paths:
            self._append_log("WAV ファイルが見つかりませんでした。")
            return
        need_n = 0
        ok_n = 0
        err_n = 0
        for p in paths:
            try:
                with sf.SoundFile(p) as f:
                    need, sr, sub = needs_conversion(f)
                    ch = f.channels
                rel = p.relative_to(root)
                if need:
                    need_n += 1
                    self._append_log(f"[要変換] {rel}  sr={sr}  subtype={sub!r}  ch={ch}")
                else:
                    ok_n += 1
                    self._append_log(f"[OK]     {rel}")
            except Exception as e:
                err_n += 1
                self._append_log(f"[エラー] {p}: {e}")
        self._append_log("")
        self._append_log(f"集計: 既に16bit44.1k={ok_n}  要変換={need_n}  エラー={err_n}  合計={len(paths)}")

    def _on_run(self) -> None:
        root = self._resolve_root()
        if root is None:
            return
        if self._worker is not None and self._worker.is_alive():
            messagebox.showinfo("実行中", "処理が終わるまでお待ちください。")
            return
        in_place = self.out_mode.get() == "inplace"
        if in_place:
            if not messagebox.askyesno(
                "上書き確認",
                "元の WAV を上書きします（16bit44.1k 以外のファイルのみ）。\nよろしいですか？",
            ):
                return
        self.log.configure(state=tk.NORMAL)
        self.log.delete("1.0", tk.END)
        self.log.configure(state=tk.DISABLED)
        self._set_busy(True)
        recursive = self.recursive_var.get()
        backup_inplace = self.backup_inplace_var.get() if in_place else False

        def task() -> None:
            def L(msg: str) -> None:
                self._log_q.put(msg)

            try:
                run_conversion(
                    root,
                    recursive=recursive,
                    in_place=in_place,
                    out_dir=None,
                    backup_before_inplace=backup_inplace,
                    log=L,
                )
            except Exception as e:
                L(f"[致命的エラー] {e}")
            finally:
                self._log_q.put(_GUI_DONE)

        self._worker = threading.Thread(target=task, daemon=True)
        self._worker.start()


def main() -> None:
    app = WavNormalizeApp()
    app.mainloop()


if __name__ == "__main__":
    main()
