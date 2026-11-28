"""Gera um relatório HTML autocontido: player de áudio + linha do tempo + tabela."""
from __future__ import annotations

import html
import json
import os

from cifra import PC_NAME

KIND_INFO = {
    "ok": ("Igual à cifra", "#9aa5b1"),
    "passagem": ("Acorde de passagem", "#e8590c"),
    "extra": ("Troca extra", "#d6336c"),
    "inversao": ("Inversão / baixo", "#1c7ed6"),
    "qualidade": ("Tétrade / qualidade", "#7048e8"),
    "diferente": ("Acorde diferente", "#c92a2a"),
    "omitido": ("Na cifra, não ouvido", "#868e96"),
    "antes": ("Antes da cifra", "#adb5bd"),
}


def mmss(t: float) -> str:
    return f"{int(t // 60)}:{t % 60:04.1f}"


def build(audio_path: str, out_path: str, det: dict, al: dict, cif, titulo: str):
    diffs = al["diffs"]
    rel_audio = os.path.relpath(os.path.abspath(audio_path), os.path.dirname(os.path.abspath(out_path)))
    dur = det["duration"]
    counts = {}
    for d in diffs:
        counts[d.kind] = counts.get(d.kind, 0) + 1

    avisos = []
    if al["shift"]:
        sh = al["shift"]
        avisos.append(
            f"A cifra parece estar <b>{sh if sh <= 6 else sh - 12:+d} semitons</b> distante do áudio "
            f"(capotraste na {sh}ª casa, ou cifra em outro tom). Os acordes ouvidos abaixo já estão no tom real."
            + (f" Bate com o capotraste na {cif.capo}ª casa informado na cifra." if cif.capo == sh else
               (f" A cifra informa capotraste na {cif.capo}ª casa." if cif.capo else "")))
    if abs(det["tuning_cents"]) > 15:
        avisos.append(f"A gravação está afinada {det['tuning_cents']:+.0f} cents fora do padrão A=440 "
                      "(normal em discos antigos). O detector compensou.")
    lowconf = [d for d in diffs if d.kind not in ("ok", "omitido") and d.conf < 0.25]
    if lowconf:
        avisos.append(f"{len(lowconf)} diferença(s) com confiança baixa (marcadas com ?). Confira de ouvido.")

    blocks = []
    for d in diffs:
        if d.kind == "omitido" or d.end <= d.start:
            continue
        left = 100 * d.start / dur
        width = max(0.25, 100 * (d.end - d.start) / dur)
        color = KIND_INFO[d.kind][1]
        blocks.append(
            f'<div class="blk" style="left:{left:.3f}%;width:{width:.3f}%;background:{color}" '
            f'data-t="{d.start:.2f}" title="{mmss(d.start)} · {html.escape(d.heard)}'
            f'{" (cifra: " + html.escape(d.cifra) + ")" if d.cifra else ""}">'
            f'<span>{html.escape(d.heard)}</span></div>')

    rows = []
    for d in diffs:
        if d.kind == "ok":
            continue
        name, color = KIND_INFO[d.kind]
        q = " ?" if d.conf < 0.25 and d.kind != "omitido" else ""
        rows.append(
            f'<tr data-t="{d.start:.2f}" data-kind="{d.kind}"><td class="tm">{mmss(d.start)}</td>'
            f'<td><span class="tag" style="background:{color}">{name}</span></td>'
            f'<td class="ch">{html.escape(d.heard) or "—"}{q}</td><td class="ch">{html.escape(d.cifra) or "—"}</td>'
            f'<td>{d.beats:g}</td><td>{html.escape(d.section)}</td><td class="nt">{html.escape(d.note)}</td></tr>')

    legend = "".join(
        f'<label><input type="checkbox" checked data-k="{k}"><span class="tag" style="background:{c}">{n}</span> '
        f'{counts.get(k, 0)}</label>' for k, (n, c) in KIND_INFO.items() if k != "ok")

    seq = " ".join(
        f'<span class="sq k-{d.kind}" data-t="{d.start:.2f}" style="border-color:{KIND_INFO[d.kind][1]}">'
        f'{html.escape(d.heard)}<small>{d.beats:g}</small></span>'
        for d in diffs if d.kind not in ("omitido",) and d.heard and d.heard != "N")

    doc = f"""<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{html.escape(titulo)} · comparação com a cifra</title>
<style>
:root{{--bg:#fff;--fg:#1d2329;--mut:#66707a;--line:#e3e7eb;--card:#f6f8fa}}
@media (prefers-color-scheme:dark){{:root{{--bg:#15191d;--fg:#e8ecef;--mut:#9aa5b1;--line:#2c333a;--card:#1d2228}}}}
body{{margin:0;font:15px/1.45 system-ui,sans-serif;background:var(--bg);color:var(--fg)}}
main{{max-width:1100px;margin:auto;padding:20px 16px}}
h1{{font-size:22px;margin:0 0 4px}} .mut{{color:var(--mut)}}
.aviso{{background:var(--card);border-left:4px solid #e8590c;padding:8px 12px;margin:8px 0;border-radius:4px}}
audio{{width:100%;margin:12px 0}}
.tl{{position:relative;height:44px;background:var(--card);border-radius:6px;overflow:hidden;cursor:pointer}}
.blk{{position:absolute;top:0;bottom:0;border-right:1px solid var(--bg);color:#fff;font-size:11px;overflow:hidden;white-space:nowrap}}
.blk span{{padding:2px 3px;display:block}}
#cur{{position:absolute;top:0;bottom:0;width:2px;background:var(--fg);pointer-events:none}}
.leg{{display:flex;flex-wrap:wrap;gap:10px;margin:12px 0;font-size:13px}}
.tag{{color:#fff;border-radius:4px;padding:1px 6px;font-size:12px;white-space:nowrap}}
table{{border-collapse:collapse;width:100%;font-size:14px}} td,th{{border-bottom:1px solid var(--line);padding:5px 6px;text-align:left;vertical-align:top}}
tr[data-t]{{cursor:pointer}} tr[data-t]:hover{{background:var(--card)}}
.ch{{font-weight:600;white-space:nowrap}} .tm{{font-variant-numeric:tabular-nums}} .nt{{color:var(--mut)}}
.seq{{line-height:2.3}} .sq{{display:inline-block;border:2px solid;border-radius:5px;padding:0 6px;margin:2px;cursor:pointer;font-weight:600}}
.sq small{{font-weight:400;color:var(--mut);margin-left:4px}} .sq.k-ok{{border-color:var(--line)!important}}
.sq.playing{{background:var(--fg);color:var(--bg)}}
.wrap{{overflow-x:auto}}
</style></head><body><main>
<h1>{html.escape(titulo)}</h1>
<div class="mut">Andamento ≈ {det['tempo']:.0f} BPM · duração {mmss(dur)} · {len(cif.chords)} acordes na cifra
{(' · tom da cifra: ' + html.escape(cif.tom)) if cif.tom else ''}</div>
{''.join(f'<div class="aviso">{a}</div>' for a in avisos)}
<audio id="au" controls src="{html.escape(rel_audio)}"></audio>
<div class="tl" id="tl">{''.join(blocks)}<div id="cur"></div></div>
<div class="leg">{legend}</div>
<h2>Sequência ouvida <span class="mut" style="font-size:13px">(número = tempos; contorno colorido = diferente da cifra; clique para ouvir)</span></h2>
<div class="seq">{seq}</div>
<h2>Diferenças em relação à cifra</h2>
<div class="wrap"><table><thead><tr><th>Tempo</th><th>Tipo</th><th>Ouvido</th><th>Cifra</th><th>Tempos</th><th>Parte</th><th>Observação</th></tr></thead>
<tbody>{''.join(rows) or '<tr><td colspan=7>Nenhuma diferença encontrada.</td></tr>'}</tbody></table></div>
<p class="mut">Gerado automaticamente. Detector de acordes por cromagrama: erra em mixagens densas,
distorção e harmonias complexas. Use como mapa do que conferir de ouvido, não como verdade.</p>
</main><script>
const au=document.getElementById('au'),cur=document.getElementById('cur'),dur={dur:.3f};
document.querySelectorAll('[data-t]').forEach(e=>e.addEventListener('click',()=>{{au.currentTime=+e.dataset.t;au.play()}}));
document.getElementById('tl').addEventListener('click',ev=>{{if(ev.target.id!=='tl')return;const r=ev.currentTarget.getBoundingClientRect();au.currentTime=(ev.clientX-r.left)/r.width*dur;au.play()}});
const sqs=[...document.querySelectorAll('.sq')];
au.addEventListener('timeupdate',()=>{{cur.style.left=(100*au.currentTime/dur)+'%';
 let p=null;for(const s of sqs){{if(+s.dataset.t<=au.currentTime)p=s;}} sqs.forEach(s=>s.classList.toggle('playing',s===p));}});
document.querySelectorAll('.leg input').forEach(cb=>cb.addEventListener('change',()=>{{
 document.querySelectorAll('tr[data-kind="'+cb.dataset.k+'"]').forEach(r=>r.style.display=cb.checked?'':'none')}}));
</script></body></html>"""
    open(out_path, "w", encoding="utf-8").write(doc)


def to_json(det, al):
    return dict(
        tempo=det["tempo"], afinacao_cents=det["tuning_cents"], transposicao=al["shift"],
        diferencas=[d.__dict__ for d in al["diffs"]],
        acordes_detectados=[dict(inicio=s.start, fim=s.end, tempos=s.beats, acorde=s.chord.name(),
                                 baixo=PC_NAME[s.bass_raw] if s.bass_raw >= 0 else None, confianca=s.conf)
                            for s in det["segments"]],
    )
