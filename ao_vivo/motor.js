/* Motor de detecção de acordes em tempo real (JavaScript puro, sem dependências).
 * Mesmo método do detector em Python (acordes.py), adaptado para rodar no navegador:
 *   FFT de ~0,35 s a cada ~85 ms -> cromagrama (12 notas) + cromagrama do grave
 *   -> modelos de acordes -> suavização (Viterbi) -> batida (programação dinâmica)
 *   -> um acorde por tempo -> compassos -> cifra em texto (formato Cifra Club).
 * Funciona no navegador e no Node (para testes).
 */
(function (root) {
  "use strict";
  const PC_SHARP = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"];
  const PC_FLAT = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"];
  const PC_MIX = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "G#", "A", "Bb", "B"];
  const QUAL = { maj: [0, 4, 7], min: [0, 3, 7], "7": [0, 4, 7, 10], maj7: [0, 4, 7, 11], m7: [0, 3, 7, 10],
    dim: [0, 3, 6], hdim: [0, 3, 6, 10], sus4: [0, 5, 7] };
  const SUF = { maj: "", min: "m", "7": "7", maj7: "7M", m7: "m7", dim: "º", hdim: "m7(b5)", sus4: "4" };
  // versão simples: só maior, menor, diminuto e sus
  const SIMPLE_Q = { maj: "maj", min: "min", "7": "maj", maj7: "maj", m7: "min", dim: "dim", hdim: "dim", sus4: "sus4" };
  const BIAS = { maj: 0, min: 0, "7": 0.035, m7: 0.035, maj7: 0.04, dim: 0.06, hdim: 0.06, sus4: 0.06 };

  const LABELS = [], TPL = [], TONES = [];
  for (let r = 0; r < 12; r++) for (const q in BIAS) {
    const v = new Float64Array(12);
    QUAL[q].forEach((iv, i) => { v[(r + iv) % 12] = i < 3 ? 1 : 0.8; });
    let n = 0; for (let i = 0; i < 12; i++) n += v[i] * v[i];
    n = Math.sqrt(n); for (let i = 0; i < 12; i++) v[i] /= n;
    LABELS.push({ root: r, q }); TPL.push(v); TONES.push(new Set(QUAL[q].map(iv => (r + iv) % 12)));
  }
  const NS = LABELS.length + 1; // último estado = sem acorde (N)
  const N_STATE = LABELS.length;

  // ---------- FFT ----------
  function makeFFT(n) {
    const cos = new Float64Array(n / 2), sin = new Float64Array(n / 2);
    for (let k = 0; k < n / 2; k++) { cos[k] = Math.cos(-2 * Math.PI * k / n); sin[k] = Math.sin(-2 * Math.PI * k / n); }
    const rev = new Uint32Array(n);
    for (let i = 1, j = 0; i < n; i++) { let bit = n >> 1; for (; j & bit; bit >>= 1) j ^= bit; j ^= bit; rev[i] = j; }
    return function (re, im) {
      for (let i = 0; i < n; i++) { const j = rev[i]; if (i < j) { let t = re[i]; re[i] = re[j]; re[j] = t; t = im[i]; im[i] = im[j]; im[j] = t; } }
      for (let len = 2; len <= n; len <<= 1) {
        const half = len >> 1, step = n / len;
        for (let i = 0; i < n; i += len) for (let j = 0; j < half; j++) {
          const a = i + j, b = a + half, wr = cos[j * step], wi = sin[j * step];
          const tr = re[b] * wr - im[b] * wi, ti = re[b] * wi + im[b] * wr;
          re[b] = re[a] - tr; im[b] = im[a] - ti; re[a] += tr; im[a] += ti;
        }
      }
    };
  }

  function chordName(root, q, bass, names) {
    if (root < 0) return "N";
    let s = names[root] + SUF[q];
    if (bass >= 0 && bass !== root) s += "/" + names[bass];
    return s;
  }

  class Engine {
    constructor(sr, opts = {}) {
      this.sr = sr;
      this.N = sr >= 32000 ? 16384 : 8192;
      this.H = this.N / 4;
      this.pSelf = opts.pSelf ?? 0.93;
      this.beta = opts.beta ?? 25;
      this.tightness = opts.tightness ?? 400;
      this.fft = makeFFT(this.N);
      this.win = new Float64Array(this.N);
      for (let i = 0; i < this.N; i++) this.win[i] = 0.5 - 0.5 * Math.cos(2 * Math.PI * i / this.N);
      this.re = new Float64Array(this.N); this.im = new Float64Array(this.N);
      // faixas de frequência: notas (80–2000 Hz) e grave (38–170 Hz)
      this.kLo = Math.ceil(80 * this.N / sr); this.kHi = Math.floor(2000 * this.N / sr);
      this.kBassLo = Math.ceil(38 * this.N / sr); this.kBassHi = Math.floor(170 * this.N / sr);
      // afinação: gravações fora de A=440 (até meio semitom) trocam acordes vizinhos (F#m <-> Gm).
      // Guardamos o croma em passos de 10 cents e só dobramos em 12 notas com a afinação estimada.
      this.tunX = 0; this.tunY = 0; this.tuning = 0; // em semitons, -0,5..0,5
      this.ring = new Float32Array(this.N); this.ringFill = 0; this.sinceHop = 0; this.total = 0;
      this.frames = [];       // {t, chroma, bass, rms, s(Float32Array NS)}
      this.onset = [];        // envelope a cada 512 amostras
      this.oBlock = 512; this.oAcc = 0; this.oCount = 0; this.oPrevE = 0; this.prevX = 0;
      this.rmsRef = 1e-4;
      this.live = null;       // estado do filtro online
      this.liveLabel = N_STATE;
      this.rec = [];          // gravação (Int16, metade da taxa) para exportar .wav
      this.recRate = Math.round(sr / 2);
      this.keepRecording = opts.keepRecording ?? true;
    }

    push(x) {
      if (this.keepRecording) {
        const h = new Int16Array(Math.floor(x.length / 2));
        for (let i = 0; i < h.length; i++) h[i] = Math.max(-1, Math.min(1, x[2 * i])) * 32767;
        this.rec.push(h);
      }
      for (let i = 0; i < x.length; i++) {
        const v = x[i];
        // envelope de ataques (diferença de energia em blocos de 512)
        const d = v - this.prevX; this.prevX = v;
        this.oAcc += d * d; this.oCount++;
        if (this.oCount === this.oBlock) {
          const e = Math.log(1e-9 + this.oAcc);
          this.onset.push(Math.max(0, e - this.oPrevE)); this.oPrevE = e; this.oAcc = 0; this.oCount = 0;
        }
        // anel de N amostras
        this.ring[this.ringFill % this.N] = v; this.ringFill++; this.total++; this.sinceHop++;
        if (this.ringFill >= this.N && this.sinceHop >= this.H) { this.sinceHop = 0; this._frame(); }
      }
    }

    _frame() {
      const N = this.N, re = this.re, im = this.im, start = this.ringFill % N;
      let rms = 0;
      for (let i = 0; i < N; i++) { const v = this.ring[(start + i) % N]; rms += v * v; re[i] = v * this.win[i]; im[i] = 0; }
      rms = Math.sqrt(rms / N);
      this.fft(re, im);
      const fine = new Float32Array(120), fineB = new Float32Array(120);
      const mag = new Float64Array(N / 2);
      for (let k = 1; k < N / 2; k++) mag[k] = Math.hypot(re[k], im[k]);
      let tx = 0, ty = 0, tm = 0;
      for (let k = Math.max(2, this.kBassLo); k <= this.kHi; k++) {
        const v = mag[k];
        if (v < mag[k - 1] || v < mag[k + 1]) continue; // só picos
        // posição exata do pico (interpolação parabólica)
        const a = mag[k - 1], c0 = mag[k + 1], den = a - 2 * v + c0;
        const d = den < 0 ? 0.5 * (a - c0) / den : 0;
        const f = (k + d) * this.sr / N;
        const m = 12 * Math.log2(f / 440) + 69;
        const fb = ((Math.round(m * 10) % 120) + 120) % 120;
        if (k >= this.kLo) {
          fine[fb] += v;
          const ang = 2 * Math.PI * (m - Math.round(m)); tx += v * Math.cos(ang); ty += v * Math.sin(ang); tm += v;
        }
        if (k <= this.kBassHi) fineB[fb] += v;
      }
      // estimativa de afinação acumulada (média circular dos desvios, ponderada pela energia)
      this.tunX += tx / (tm + 1e-12) * rms; this.tunY += ty / (tm + 1e-12) * rms;
      this.tuning = Math.atan2(this.tunY, this.tunX) / (2 * Math.PI);
      const c = this._fold(fine), b = this._fold(fineB, true);
      this.rmsRef = Math.max(this.rmsRef * 0.999, rms);
      const s = this._scores(c, rms);
      const t = (this.ringFill - N / 2) / this.sr;
      this.frames.push({ t, fine, fineB, bass: Float32Array.from(b), rms, s, tun: this.tuning });
      this._liveStep(s);
    }

    /** croma de 120 passos (10 cents) -> 12 notas, corrigindo a afinação */
    _fold(fine, raw = false, tun = this.tuning) {
      const c = new Float64Array(12), sh = Math.round(tun * 10);
      for (let i = 0; i < 120; i++) { if (!fine[i]) continue; c[(((Math.round((i - sh) / 10)) % 12) + 12) % 12] += fine[i]; }
      if (raw) return c;
      let cm = 0; for (let i = 0; i < 12; i++) cm = Math.max(cm, c[i]);
      for (let i = 0; i < 12; i++) c[i] = Math.log1p(30 * c[i] / (cm + 1e-12));
      return c;
    }

    /** refaz notas e pontuações com a afinação final (a estimativa melhora com o tempo) */
    _retune() {
      for (const F of this.frames) {
        if (Math.abs(F.tun - this.tuning) < 0.03) continue;
        F.s = this._scores(this._fold(F.fine), F.rms, true);
        F.bass = Float32Array.from(this._fold(F.fineB, true));
        F.tun = this.tuning;
      }
    }

    _scores(c, rms, noRef) {
      let n = 0, m = 0;
      for (let i = 0; i < 12; i++) { n += c[i] * c[i]; m += c[i]; }
      n = Math.sqrt(n) + 1e-9; m = m / 12 / n;
      const x = new Float64Array(12);
      for (let i = 0; i < 12; i++) x[i] = c[i] / n - 0.5 * m;
      const s = new Float32Array(NS);
      let best = -1e9;
      for (let j = 0; j < LABELS.length; j++) {
        let v = 0; const T = TPL[j];
        for (let i = 0; i < 12; i++) v += T[i] * x[i];
        v -= BIAS[LABELS[j].q]; s[j] = v; if (v > best) best = v;
      }
      const silent = rms < 0.08 * this.rmsRef || rms < 1e-4;
      s[N_STATE] = silent ? best + 1 : best - 0.15;
      return s;
    }

    _liveStep(s) {
      const lp = Math.log(this.pSelf), lq = Math.log((1 - this.pSelf) / (NS - 1));
      if (!this.live) { this.live = Float64Array.from(s, v => this.beta * v); }
      else {
        let mx = -1e18; for (let j = 0; j < NS; j++) mx = Math.max(mx, this.live[j]);
        const nl = new Float64Array(NS);
        for (let j = 0; j < NS; j++) nl[j] = this.beta * s[j] + Math.max(this.live[j] + lp, mx + lq);
        let m2 = -1e18; for (let j = 0; j < NS; j++) m2 = Math.max(m2, nl[j]);
        for (let j = 0; j < NS; j++) nl[j] -= m2;
        this.live = nl;
      }
      let a = 0; for (let j = 1; j < NS; j++) if (this.live[j] > this.live[a]) a = j;
      this.liveLabel = a;
    }

    /** acorde atual (baixa latência), para o display grande */
    current(names = PC_MIX, simple = false, shift = 0) {
      const L = this.liveLabel;
      if (L === N_STATE || !this.frames.length) return { name: "—", conf: 0 };
      const { q } = LABELS[L], root = (LABELS[L].root + shift + 120) % 12;
      const b = new Float64Array(12);
      for (const f of this.frames.slice(-6)) for (let i = 0; i < 12; i++) b[i] += f.bass[i];
      const bp = this._bassOf(b, L, 0.4), bass = (bp + shift + 120) % 12;
      const sv = this.frames[this.frames.length - 1].s;
      const sorted = Array.from(sv.slice(0, N_STATE)).sort((x, y) => y - x);
      if (simple) return { name: chordName(root, SIMPLE_Q[q], -1, names), conf: Math.max(0, Math.min(1, (Array.from(this.frames[this.frames.length - 1].s.slice(0, N_STATE)).sort((x, y) => y - x).slice(0, 2).reduce((a, b) => a - b)) * 10)) };
      return { name: chordName(root, q, bass, names), conf: Math.max(0, Math.min(1, (sorted[0] - sorted[1]) * 10)) };
    }

    _bassOf(b, L, thr = 0.2) {
      let a = 0, sum = 0;
      for (let i = 0; i < 12; i++) { sum += b[i]; if (b[i] > b[a]) a = i; }
      const { root } = LABELS[L];
      if (sum <= 0 || b[a] / sum < thr || !TONES[L].has(a)) return root;
      return a;
    }

    viterbi(bias = null) {
      const F = this.frames, T = F.length;
      if (!T) return [];
      const lp = Math.log(this.pSelf), lq = Math.log((1 - this.pSelf) / (NS - 1));
      const bz = bias || new Float64Array(NS);
      let v = Float64Array.from(F[0].s, (x, j) => this.beta * (x - bz[j]));
      const stay = []; const garg = new Int32Array(T);
      for (let t = 1; t < T; t++) {
        let ga = 0; for (let j = 1; j < NS; j++) if (v[j] > v[ga]) ga = j;
        garg[t] = ga;
        const st = new Uint8Array(NS), nv = new Float64Array(NS);
        for (let j = 0; j < NS; j++) {
          const a = v[j] + lp, bb = v[ga] + lq;
          if (a >= bb) { nv[j] = a; st[j] = 1; } else { nv[j] = bb; }
          nv[j] += this.beta * (F[t].s[j] - bz[j]);
        }
        stay[t] = st; v = nv;
      }
      let s = 0; for (let j = 1; j < NS; j++) if (v[j] > v[s]) s = j;
      const path = new Int32Array(T); path[T - 1] = s;
      for (let t = T - 1; t > 0; t--) { s = stay[t][s] ? s : garg[t]; path[t - 1] = s; }
      return path;
    }

    /** andamento por autocorrelação do envelope de ataques */
    tempo() {
      const o = this.onset, rate = this.sr / this.oBlock;
      if (o.length < rate * 6) return null;
      const L = Math.min(o.length, Math.round(rate * 60)); // últimos 60 s bastam
      const x = new Float64Array(L); let m = 0;
      for (let i = 0; i < L; i++) { x[i] = o[o.length - L + i]; m += x[i]; }
      m /= L; for (let i = 0; i < L; i++) x[i] -= m;
      const ac = (lag) => { let s = 0; for (let i = lag; i < L; i++) s += x[i] * x[i - lag]; return s / (L - lag); };
      const ac0 = ac(0) + 1e-12;
      let best = null;
      for (let bpm = 55; bpm <= 190; bpm += 0.5) {
        const lag = 60 * rate / bpm, l0 = Math.floor(lag), fr = lag - l0;
        const a = (1 - fr) * ac(l0) + fr * ac(l0 + 1);
        const prior = Math.exp(-0.5 * Math.pow(Math.log2(bpm / 105) / 0.8, 2));
        const sc = (a / ac0) * prior;
        if (!best || sc > best.sc) best = { bpm, sc };
      }
      return { bpm: best.bpm, conf: best.sc };
    }

    /** batidas por programação dinâmica (método de Ellis) */
    beats(bpm) {
      const o = this.onset, rate = this.sr / this.oBlock, P = 60 * rate / bpm, T = o.length;
      if (!T) return [];
      let sd = 0, mu = 0; for (const v of o) mu += v; mu /= T; for (const v of o) sd += (v - mu) ** 2; sd = Math.sqrt(sd / T) + 1e-9;
      const on = Float64Array.from(o, v => v / sd);
      const score = new Float64Array(T), back = new Int32Array(T).fill(-1);
      const lo = Math.round(P / 2), hi = Math.round(2 * P);
      for (let t = 0; t < T; t++) {
        let best = 0, bi = -1;
        for (let p = t - hi; p <= t - lo; p++) {
          if (p < 0) continue;
          const pen = Math.log((t - p) / P); const v = score[p] - this.tightness * pen * pen;
          if (bi < 0 || v > best) { best = v; bi = p; }
        }
        score[t] = on[t] + (bi >= 0 ? best : 0); back[t] = bi;
      }
      // última batida: melhor pontuação no último período
      let t = T - 1, bestT = T - 1;
      for (let k = Math.max(0, T - Math.round(P)); k < T; k++) if (score[k] > score[bestT]) bestT = k;
      t = bestT; const out = [];
      while (t >= 0) { out.push(t / rate); t = back[t]; }
      out.reverse();
      return out;
    }

    /** um acorde por tempo, a partir do caminho do Viterbi */
    _perBeat(path, beats, bpm) {
      const F = this.frames;
      const perBeat = [];
      let fi = 0;
      for (let i = 0; i < beats.length; i++) {
        const t0 = beats[i], t1 = i + 1 < beats.length ? beats[i + 1] : t0 + 60 / bpm;
        const votes = new Map(); const b = new Float64Array(12); let n = 0;
        while (fi < F.length && F[fi].t < t0) fi++;
        let k = fi;
        while (k < F.length && F[k].t < t1) { votes.set(path[k], (votes.get(path[k]) || 0) + 1); for (let j = 0; j < 12; j++) b[j] += F[k].bass[j]; k++; n++; }
        if (!n) { // batida curta sem quadro: usa o quadro mais próximo
          const kk = Math.min(F.length - 1, fi); votes.set(path[kk], 1); for (let j = 0; j < 12; j++) b[j] += F[kk].bass[j];
        }
        let L = N_STATE, mv = -1; for (const [l, c] of votes) if (c > mv) { mv = c; L = l; }
        perBeat.push({ t: t0, L, bass: b });
      }
      // baixo por trecho contínuo do mesmo acorde (evita baixo "piscando")
      for (let i = 0; i < perBeat.length;) {
        let j = i; while (j + 1 < perBeat.length && perBeat[j + 1].L === perBeat[i].L) j++;
        if (perBeat[i].L !== N_STATE) {
          // baixo por tempo, mas só aceita troca se ela se mantém 1+ tempo
          for (let k = i; k <= j; k++) perBeat[k].bassPc = this._bassOf(perBeat[k].bass, perBeat[k].L);
          for (let k = i; k <= j; k++) {
            const prev = k > i ? perBeat[k - 1].bassPc : null, next = k < j ? perBeat[k + 1].bassPc : null;
            if (prev !== null && next !== null && prev === next && perBeat[k].bassPc !== prev) perBeat[k].bassPc = prev;
          }
        }
        i = j + 1;
      }
      return perBeat;
    }

    /** análise completa (não causal): mais precisa que o display ao vivo */
    analyze(opts = {}) {
      const F = this.frames;
      if (F.length < 4) return null;
      this._retune();
      const path = this.viterbi();
      let bpm = opts.bpm, tconf = 1;
      if (!bpm) { const te = this.tempo(); if (!te) return { tooShort: true }; bpm = te.bpm; tconf = te.conf; }
      let beats = this.beats(bpm);
      const dur = this.total / this.sr;
      if (beats.length < 4) { beats = []; for (let t = 0; t < dur; t += 60 / bpm) beats.push(t); }
      let perBeat = this._perBeat(path, beats, bpm);
      // tom provável (Krumhansl) a partir das notas dos acordes
      const prof = new Float64Array(12);
      for (const pb of perBeat) if (pb.L !== N_STATE) for (const pc of TONES[pb.L]) prof[pc] += pc === LABELS[pb.L].root ? 1.5 : 1;
      const key = estimateKey(prof);
      // segunda passada: acordes fora do campo harmônico do tom precisam de mais evidência
      if (opts.keyPrior > 0) perBeat = this._perBeat(this.viterbi(keyBias(key, opts.keyPrior)), beats, bpm);
      return { bpm, tempoConf: tconf, beats, perBeat, key, duration: dur, tuningCents: Math.round(this.tuning * 100) };
    }

    wav() { return encodeWav(this.rec, this.recRate); }
  }

  const KMAJ = [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88];
  const KMIN = [6.33, 2.68, 3.52, 5.38, 2.6, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17];
  function corr(a, b) {
    const ma = a.reduce((x, y) => x + y) / 12, mb = b.reduce((x, y) => x + y) / 12;
    let n = 0, da = 0, db = 0;
    for (let i = 0; i < 12; i++) { n += (a[i] - ma) * (b[i] - mb); da += (a[i] - ma) ** 2; db += (b[i] - mb) ** 2; }
    return n / Math.sqrt(da * db + 1e-12);
  }
  function estimateKey(prof) {
    let best = { r: 0, minor: false, c: -2 };
    for (let r = 0; r < 12; r++) for (const minor of [false, true]) {
      const p = minor ? KMIN : KMAJ; const rot = new Array(12);
      for (let i = 0; i < 12; i++) rot[(i + r) % 12] = p[i];
      const c = corr(Array.from(prof), rot);
      if (c > best.c) best = { r, minor, c };
    }
    return best;
  }
  /** penalidade por acorde: 0 para notas da escala do tom, `pen` para quem sai dela.
   *  Tom menor aceita a sensível (V maior), como em qualquer cifra popular. */
  function keyBias(key, pen) {
    const sc = new Set((key.minor ? [0, 2, 3, 5, 7, 8, 10, 11] : [0, 2, 4, 5, 7, 9, 11]).map(i => (key.r + i) % 12));
    const b = new Float64Array(NS);
    for (let j = 0; j < N_STATE; j++) {
      let out = 0; for (const pc of TONES[j]) if (!sc.has(pc)) out++;
      b[j] = out ? pen * (out > 1 ? 1.5 : 1) : 0;
    }
    return b;
  }
  const FLAT_KEYS_MAJ = new Set([5, 10, 3, 8, 1]);     // F Bb Eb Ab Db
  const FLAT_KEYS_MIN = new Set([2, 7, 0, 5, 10]);     // Dm Gm Cm Fm Bbm
  function namesForKey(key, shift = 0) {
    const r = (key.r + shift + 12) % 12;
    if (key.minor ? FLAT_KEYS_MIN.has(r) : FLAT_KEYS_MAJ.has(r)) return PC_FLAT;
    if ([7, 2, 9, 4, 11, 6].includes(key.minor ? (r + 3) % 12 : r)) return PC_SHARP;
    return PC_MIX;
  }

  /** monta a cifra em texto a partir de um acorde por tempo */
  function buildCifra(an, opts = {}) {
    const bpb = opts.beatsPerBar || 4, perLine = opts.barsPerLine || 4, capo = opts.capo || 0;
    // tom real = original + transposição; a cifra escrita é a forma com capotraste (real − capo)
    const real = opts.transpose || 0, shift = real - capo;
    const names = namesForKey(an.key, shift);
    const simple = !!opts.simple;
    const lab = an.perBeat.map(pb => pb.L === N_STATE ? "N"
      : chordName((LABELS[pb.L].root + shift + 12) % 12, simple ? SIMPLE_Q[LABELS[pb.L].q] : LABELS[pb.L].q,
          simple || pb.bassPc == null ? -1 : (pb.bassPc + shift + 12) % 12, names));
    if (simple) {
      // buraco curto sem acorde no meio da música (até 2 compassos) = o acorde continua
      for (let i = 1; i < lab.length; i++) if (lab[i] === "N" && lab[i - 1] !== "N") {
        let j = i; while (j < lab.length && lab[j] === "N") j++;
        if (j < lab.length && j - i <= 2 * bpb) for (let k = i; k < j; k++) lab[k] = lab[i - 1];
        i = j;
      }
      // cifra tocável: acorde que dura só 1 tempo entre dois outros vira continuação do anterior
      for (let pass = 0; pass < 2; pass++)
        for (let i = 1; i < lab.length - 1; i++)
          if (lab[i] !== lab[i - 1] && lab[i] !== lab[i + 1] && lab[i - 1] !== "N") lab[i] = lab[i - 1];
    }
    // corta silêncio no começo/fim
    let a = 0, z = lab.length - 1;
    while (a < lab.length && lab[a] === "N") a++;
    while (z > a && lab[z] === "N") z--;
    if (a > z) return { text: "(nenhum acorde detectado ainda)", bars: [] };
    // fase do compasso: a que põe mais trocas de acorde no 1º tempo
    let bestOff = 0, bestSc = -1;
    for (let off = 0; off < bpb; off++) {
      let sc = 0;
      for (let i = a + 1; i <= z; i++) if (lab[i] !== lab[i - 1]) sc += ((i - a - off) % bpb + bpb) % bpb === 0 ? 1 : 0;
      if (sc > bestSc) { bestSc = sc; bestOff = off; }
    }
    let startBeat = a - ((bpb - bestOff) % bpb);
    const bars = [];
    for (let s = startBeat; s <= z; s += bpb) {
      const bar = [];
      for (let k = 0; k < bpb; k++) { const i = s + k; bar.push(i >= a && i <= z ? lab[i] : (i < a ? "" : "")); }
      bars.push(bar);
    }
    const cell = 3;
    const rendered = []; let last = "";
    for (const bar of bars) {
      let txt = "";
      bar.forEach((c, k) => {
        if (c && (k === 0 || c !== last)) {
          const tok = c === "N" ? "-" : c;
          txt = txt.padEnd(Math.max(k * cell, txt ? txt.length + 1 : 0), " ") + tok;
        }
        if (c) last = c;
      });
      rendered.push(txt);
    }
    const width = Math.max(bpb * cell, ...rendered.map(t => t.length + 2));
    const lines = [];
    for (let i = 0; i < bars.length; i += perLine) {
      const chunk = bars.slice(i, i + perLine);
      const line = rendered.slice(i, i + perLine).map(t => "| " + t.padEnd(width, " ")).join("");
      lines.push({ txt: line + "|", key: chunk.map(b => b.join(",")).join(";") });
    }
    // repetições: linhas iguais seguidas viram (2x), (3x)...
    const out = [];
    for (let i = 0; i < lines.length;) {
      let j = i; while (j + 1 < lines.length && lines[j + 1].key === lines[i].key) j++;
      out.push(lines[i].txt + (j > i ? `  (${j - i + 1}x)` : ""));
      i = j + 1;
    }
    const m = an.key.minor ? "m" : "";
    const rn = namesForKey(an.key, real);
    const keyName = rn[(an.key.r + real + 120) % 12] + m;
    const shapeName = names[(an.key.r + shift + 120) % 12] + m;
    const head = [
      `Tom: ${keyName}` + (capo ? ` (forma de ${shapeName})` : ""),
      ...(capo ? [`Capotraste na ${capo}ª casa`] : []),
      `Andamento aproximado ${Math.round(an.bpm)} BPM, compasso ${bpb}/4` + (real ? `, transposto ${real > 0 ? "+" : ""}${real} semitons` : ""),
      "",
    ];
    return { text: head.join("\n") + out.join("\n") + "\n", bars, keyName, shapeName, capo };
  }

  // formas abertas que qualquer violonista toca sem pestana
  const EASY = new Set(["C", "D", "E", "G", "A", "Am", "Em", "Dm", "C7", "D7", "E7", "G7", "A7", "B7", "Am7", "Em7", "Dm7", "Dsus4", "Asus4", "Esus4", "C7M", "D7M", "G7M", "A7M", "Esus4"]);
  /** melhores casas de capotraste (0 a 7) para tocar a música com formas fáceis */
  function suggestCapo(an, opts = {}) {
    const real = opts.transpose || 0, count = new Map(); let tot = 0;
    for (const pb of an.perBeat) if (pb.L !== N_STATE) { count.set(pb.L, (count.get(pb.L) || 0) + 1); tot++; }
    if (!tot) return [];
    const out = [];
    for (let capo = 0; capo <= 7; capo++) {
      let easy = 0;
      for (const [L, c] of count) {
        const r = (LABELS[L].root + real - capo + 120) % 12, q = opts.simple ? SIMPLE_Q[LABELS[L].q] : LABELS[L].q;
        if (EASY.has(PC_SHARP[r] + SUF[q]) || EASY.has(PC_SHARP[r] + SUF[SIMPLE_Q[q]])) easy += c;
      }
      const m = an.key.minor ? "m" : "";
      out.push({ capo, easy: easy / tot, shape: PC_SHARP[(an.key.r + real - capo + 120) % 12] + m, score: easy / tot - 0.02 * capo });
    }
    return out.sort((a, b) => b.score - a.score);
  }

  function encodeWav(chunks, rate) {
    let n = 0; for (const c of chunks) n += c.length;
    const buf = new ArrayBuffer(44 + n * 2), v = new DataView(buf);
    const w = (o, s) => { for (let i = 0; i < s.length; i++) v.setUint8(o + i, s.charCodeAt(i)); };
    w(0, "RIFF"); v.setUint32(4, 36 + n * 2, true); w(8, "WAVE"); w(12, "fmt ");
    v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
    v.setUint32(24, rate, true); v.setUint32(28, rate * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true);
    w(36, "data"); v.setUint32(40, n * 2, true);
    let o = 44; for (const c of chunks) for (let i = 0; i < c.length; i++, o += 2) v.setInt16(o, c[i], true);
    return buf;
  }

  const API = { Engine, buildCifra, suggestCapo, LABELS, N_STATE, chordName, PC_MIX, keyBias };
  if (typeof module !== "undefined" && module.exports) module.exports = API; else root.Motor = API;
})(typeof window !== "undefined" ? window : globalThis);
