"""Detecção de acordes e do baixo a partir do áudio.

Método (clássico, sem rede neural, roda em qualquer máquina):
  1. converte o arquivo (mp3/mp4/wav/m4a...) para wav mono via ffmpeg
  2. (opcional) separa instrumentos com Demucs: harmonia sem voz/bateria + baixo isolado
  3. cromagrama CQT da parte harmônica (12 classes de nota por instante)
  4. grade rítmica de meio tempo (beat tracking) -> 1 coluna por meio tempo
  5. compara cada coluna com modelos de acordes (maior, menor, 7, 7M, m7, º, m7(b5), sus4)
  6. Viterbi suaviza a sequência (acordes não trocam a cada 0,2 s)
  7. baixo: nota mais forte na região grave (E1–E3) dentro de cada acorde
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass

import librosa
import numpy as np
import soundfile as sf

from cifra import Chord, NO_CHORD, QUALITY_TONES

SR = 22050
HOP = 512

# vocabulário detectável e "custo" de cada qualidade (tétrades só ganham se forem claras)
VOCAB_BIAS = {
    "maj": 0.0, "min": 0.0,
    "7": 0.035, "m7": 0.035, "maj7": 0.04,
    "dim": 0.06, "hdim": 0.06, "sus4": 0.06,
}


@dataclass
class Segment:
    start: float
    end: float
    beats: float        # duração em tempos
    chord: Chord        # inclui o baixo detectado
    conf: float         # 0-1, margem sobre o 2º melhor acorde
    bass_conf: float    # 0-1
    bass_raw: int = -1  # nota grave mais forte, mesmo fora do acorde


def _to_wav(path: str, out_dir: str) -> str:
    out = os.path.join(out_dir, "entrada.wav")
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", path, "-ac", "1", "-ar", str(SR), out],
        check=True,
    )
    return out


def _demucs(wav: str, out_dir: str):
    """Retorna (harmonia, baixo) usando Demucs, ou levanta erro claro."""
    if shutil.which("demucs") is None:
        raise RuntimeError("Demucs não instalado. Rode: pip install demucs  (precisa de ~2 GB e PyTorch)")
    subprocess.run(["demucs", "-n", "htdemucs", "-o", out_dir, wav], check=True)
    stem_dir = os.path.join(out_dir, "htdemucs", os.path.splitext(os.path.basename(wav))[0])
    load = lambda n: librosa.load(os.path.join(stem_dir, n + ".wav"), sr=SR, mono=True)[0]
    other, bass = load("other"), load("bass")
    return other + 0.5 * bass, bass


def _templates():
    labels, mats = [], []
    for r in range(12):
        for q in VOCAB_BIAS:
            v = np.zeros(12)
            for i, iv in enumerate(QUALITY_TONES[q]):
                v[(r + iv) % 12] = 1.0 if i < 3 else 0.8
            labels.append((r, q))
            mats.append(v / np.linalg.norm(v))
    return labels, np.array(mats)


def _grid(y, n_frames):
    """Grade de meio tempo. Retorna (frames da grade, tempos em segundos, bpm)."""
    tempo, beats = librosa.beat.beat_track(y=y, sr=SR, hop_length=HOP)
    tempo = float(np.atleast_1d(tempo)[0])
    if len(beats) < 8:  # sem pulso claro: grade fixa de 0,25 s
        step = max(1, int(0.25 * SR / HOP))
        g = np.arange(0, n_frames, step)
        return g, 120.0
    beats = np.asarray(beats)
    mids = ((beats[:-1] + beats[1:]) // 2).astype(int)
    g = np.unique(np.concatenate([[0], beats, mids]))
    return g[g < n_frames], tempo


def detect(path: str, use_demucs: bool = False, p_self: float = 0.8, beta: float = 25.0,
           keep_dir: str | None = None) -> dict:
    tmp = tempfile.mkdtemp(prefix="comparador_")
    try:
        wav = _to_wav(path, tmp)
        y, _ = librosa.load(wav, sr=SR, mono=True)
        if use_demucs:
            y_harm, y_bass = _demucs(wav, tmp)
        else:
            y_harm = librosa.effects.harmonic(y, margin=2.0)
            y_bass = y_harm

        tuning = librosa.estimate_tuning(y=y_harm, sr=SR)
        C = np.abs(librosa.cqt(y_harm, sr=SR, hop_length=HOP, fmin=librosa.note_to_hz("C2"),
                               n_bins=60 * 3, bins_per_octave=36, tuning=tuning))
        chroma = librosa.feature.chroma_cqt(C=np.log1p(30 * C), fmin=librosa.note_to_hz("C2"), bins_per_octave=36, norm=None)
        Cb = np.abs(librosa.cqt(y_bass, sr=SR, hop_length=HOP, fmin=librosa.note_to_hz("E1"),
                                n_bins=24 * 3, bins_per_octave=36, tuning=tuning))
        bass_chroma = librosa.feature.chroma_cqt(C=Cb, fmin=librosa.note_to_hz("E1"), bins_per_octave=36, norm=None)
        rms = librosa.feature.rms(y=y, hop_length=HOP)[0]

        n = min(chroma.shape[1], bass_chroma.shape[1], len(rms))
        chroma, bass_chroma, rms = chroma[:, :n], bass_chroma[:, :n], rms[:n]
        grid, tempo = _grid(y, n)
        Xs = librosa.util.sync(chroma, grid, aggregate=np.median)
        Bs = librosa.util.sync(bass_chroma, grid, aggregate=np.mean)
        Rs = librosa.util.sync(rms[None, :], grid, aggregate=np.mean)[0]
        bounds = np.concatenate([grid, [n]])  # coluna k vai de bounds[k] a bounds[k+1]
        Xs, Bs, Rs = Xs[:, : len(grid)], Bs[:, : len(grid)], Rs[: len(grid)]

        labels, T = _templates()
        Xn = Xs / (np.linalg.norm(Xs, axis=0, keepdims=True) + 1e-9)
        Xn = Xn - Xn.mean(axis=0, keepdims=True) * 0.5  # realça contraste entre notas
        S = T @ Xn - np.array([VOCAB_BIAS[q] for _, q in labels])[:, None]
        silent = Rs < 0.08 * np.percentile(Rs, 95)
        S_n = np.where(silent, S.max(axis=0) + 1.0, S.max(axis=0) - 0.15)  # estado N
        S = np.vstack([S, S_n[None, :]])
        P = np.exp(beta * (S - S.max(axis=0, keepdims=True)))
        P /= P.sum(axis=0, keepdims=True)
        trans = librosa.sequence.transition_loop(S.shape[0], p_self)
        path_ = librosa.sequence.viterbi(P, trans)

        times = librosa.frames_to_time(bounds, sr=SR, hop_length=HOP)
        beat_len = 60.0 / tempo
        segs: list[Segment] = []
        k = 0
        while k < len(path_):
            j = k
            while j + 1 < len(path_) and path_[j + 1] == path_[k]:
                j += 1
            st = path_[k]
            cols = slice(k, j + 1)
            t0, t1 = float(times[k]), float(times[j + 1])
            if st == len(labels):
                ch, conf, bconf = NO_CHORD, 1.0, 0.0
            else:
                r, q = labels[st]
                sc = np.sort(S[:-1, cols].mean(axis=1))
                conf = float(np.clip((sc[-1] - sc[-2]) * 10, 0, 1))
                b = Bs[:, cols].sum(axis=1)
                bass = int(np.argmax(b))
                bconf = float(b[bass] / (b.sum() + 1e-9))
                tones = {(r + i) % 12 for i in QUALITY_TONES[q]}
                if bass not in tones or bconf < 0.2:
                    bass_out = r  # baixo fora do acorde/indefinido: não afirma inversão
                else:
                    bass_out = bass
                ch = Chord(r, q, bass_out)
                ch_bass_raw = bass
            segs.append(Segment(t0, t1, round((t1 - t0) / beat_len * 2) / 2, ch, conf, bconf,
                                ch_bass_raw if st != len(labels) else -1))
            k = j + 1

        return {
            "tempo": tempo,
            "tuning_cents": float(tuning * 100),
            "duration": float(len(y) / SR),
            "segments": segs,
        }
    finally:
        if keep_dir is None:
            shutil.rmtree(tmp, ignore_errors=True)
