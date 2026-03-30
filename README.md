# samplingrate_henkan16441only

指定フォルダ内の WAV を走査し、**16bit / 44.1kHz** 以外のファイルだけ変換するツールです（ディザなし）。

## 必要環境

- Python 3.10+
- `pip install -r requirements.txt`

## 使い方

- **GUI**: `python wav_normalize_gui.py`
- **CLI**: `python wav_normalize_16bit_44100.py [フォルダ]`（`python wav_normalize_16bit_44100.py -h` でヘルプ）

上書きモードでは一時ファイル＋書き込み検証＋（既定で）`.wav.bak` 退避により、元ファイルの安全性を高めています。
