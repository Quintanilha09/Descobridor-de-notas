# Descobridor de cifras (protótipo)

Três jeitos de usar:

1. **Link ou arquivo → cifra pronta**: `python cifrar.py <link do YouTube/Spotify, busca ou arquivo>`
2. **Ao vivo pelo microfone**: `python servir.py` abre a página; aperte Gravar e a cifra vai se montando
3. **Comparar com a cifra do Cifra Club**: mostra o que ela omite (detalhes abaixo)

## 1. Cifra a partir de um link

```bash
python cifrar.py "https://www.youtube.com/watch?v=XXXX"
python cifrar.py "https://open.spotify.com/track/XXXX"
python cifrar.py "Djavan Oceano"                       # busca no YouTube
python cifrar.py "minha musica.mp3"                    # arquivo que você já tem
python cifrar.py <link> --cifra cifra.txt              # gera a cifra E compara com a do Cifra Club
python cifrar.py <link> --compasso 3 --transpor -2     # valsa; 2 semitons abaixo (capotraste na 2ª)
```

Salva em `./musicas/`: o áudio, `<nome>_cifra.txt` e, com `--cifra`, o relatório de comparação.

Saída (exemplo real do teste):

```
Tom: G
Andamento aproximado 99 BPM, compasso 4/4
[Música]
| G           | D/F#        | Em          | C           |  (2x)
| G           | D     B7    | Em          | C           |
| C           | G/B         | Am7   D     | Em          |
```

- **Spotify não deixa baixar o áudio** (DRM). Do link do Spotify o script só lê o nome e o artista e
  procura a mesma faixa no YouTube. Confira se ele achou a versão certa (o nome aparece na tela).
- **Baixar do YouTube vai contra os termos de uso do YouTube.** Use só para estudo pessoal, por sua conta.
- O YouTube muda com frequência e o yt-dlp quebra de vez em quando: `pip install -U yt-dlp` resolve quase sempre.
- O texto gerado é lido de volta pelo comparador, então dá para comparar a cifra de duas versões da mesma música.

## 2. Ao vivo pelo microfone

**No celular (Android):** abra https://cifra-ao-vivo.vercel.app no Chrome, menu ⋮ > "Instalar app"
(ou "Adicionar à tela inicial"). Vira um app com ícone, abre em tela cheia e funciona offline depois da 1ª vez.
Tudo roda no próprio aparelho: o áudio não sai do celular. Só o modo ao vivo e o modo arquivo estão no app;
link do YouTube/Spotify e comparação com a cifra continuam só no computador (Python).

**No computador:**

```bash
python servir.py        # abre http://localhost:8765 no navegador (Chrome ou Edge recomendados)
```

Aperte **Gravar**, toque (ou deixe a música tocando). Mostra o acorde de agora em letras grandes e monta a
cifra por compasso enquanto você toca. Ao **Parar**, a cifra é revisada com a gravação inteira.
Dá para ajustar BPM (ou Tap), compasso (2/4, 3/4, 4/4), compassos por linha e transpor; copiar ou
baixar a cifra em .txt e baixar a gravação em .wav (para depois passar no comparador).
A mesma página também aceita um arquivo de áudio/vídeo, sem instalar nada além do navegador.

Precisão ao vivo (teste com áudio sintético tocado por um microfone simulado): o acorde grande acerta
quando se considera ~0,5 s de atraso; a cifra revisada acertou 99–100% dos tempos nos 4 testes.
Com microfone de celular, caixa de som e sala com eco, espere bem menos. Teste com o seu instrumento.

## 3. Comparar com a cifra do Cifra Club

Você dá uma música (mp3, mp4, m4a, wav...) e a cifra colada do Cifra Club.
Ele devolve um relatório HTML com player, linha do tempo e a lista do que a cifra **não** mostra:

| Tipo | O que significa |
|---|---|
| Acorde de passagem | acorde curto (≤ 2 tempos) que aparece no áudio e não está na cifra |
| Troca extra | acorde mais longo que não está na cifra |
| Inversão / baixo | mesmo acorde, mas o baixo está em outra nota (D → D/F#, linha de baixo descendo) |
| Tétrade / qualidade | cifra escreve tríade, áudio soa com 7ª (C → C7M, Dm → Dm7) |
| Acorde diferente | no lugar do acorde escrito toca outro |
| Na cifra, não ouvido | acorde escrito que não aparece no áudio |

Também detecta **capotraste / cifra em outro tom** (testa os 12 tons) e afinação fora de A=440.
Clique em qualquer linha ou acorde do relatório para ouvir aquele trecho.

## Como rodar (Windows, Mac ou Linux)

Precisa de Python 3.10+ e do ffmpeg.

```bash
# 1. instalar o ffmpeg
#    Windows: winget install ffmpeg      Mac: brew install ffmpeg
# 2. na pasta do projeto:
python -m venv .venv
# Windows: .venv\Scripts\activate     Mac/Linux: source .venv/bin/activate
pip install -r requirements.txt

# comparar: salve a cifra num .txt (copie a página do Cifra Club, só a parte da cifra) e rode:
python comparar.py "minha musica.mp4" cifra.txt
```

O relatório sai ao lado do áudio: `minha musica_comparacao.html` (abra no navegador) e um `.json` com os dados.

Opções:
- `--demucs` separa voz/bateria/baixo antes de analisar. Mais preciso para o baixo e inversões em gravações reais,
  mas precisa de `pip install demucs` (~2 GB com PyTorch) e leva alguns minutos por música.
- `--sem-transpor` desliga a busca de capotraste.
- `-o arquivo.html` escolhe onde salvar.

## Testes com gabarito

```bash
python gerar_teste.py testes     # gera 4 músicas sintéticas com cifra simplificada + gabarito
python avaliar.py testes -v      # mede acerto de acordes e das diferenças encontradas
```

Resultado atual (sintético):

| música | acorde (fundamental) | com 7ª | baixo | diferenças achadas | precisão |
|---|---|---|---|---|---|
| pop_passagem | 95% | 95% | 95% | 6/7 | 100% |
| mpb_tetrades | 98% | 87% | 98% | 17/19 | 100% |
| capotraste (+25 cents, capo 2) | 96% | 94% | 96% | 1/1 | 50% |
| balada_baixo | 98% | 97% | 97% | 6/6 | 100% |

**Isso NÃO prova que funciona em música real.** Áudio sintético é limpo: sem voz real, sem distorção, sem
reverb de estúdio, sem dez instrumentos ao mesmo tempo. Em gravações reais, detectores desse tipo ficam
na faixa de 60–80% de acerto de acorde. O próximo passo é medir isso com músicas suas.

Para validar uma música real: crie `testes/<nome>/audio.mp3`, `cifra.txt` e um `gabarito.json`
(mesmo formato dos sintéticos: lista de eventos com início, fim, acorde e `tag` = extra/inversao/qualidade/null)
escrito por você, de ouvido. `avaliar.py` aceita qualquer pasta assim (renomeie o áudio para `audio.wav`
ou ajuste o caminho).

## Limites honestos

- Não transcreve "todas as notas". Ele acha **acordes, baixo e trocas**. Solo, riffs e melodia ficam de fora.
- Vocabulário: maior, menor, 7, 7M, m7, º, m7(b5), sus4. Extensões (9, 11, 13), 6ª e acordes alterados
  são reduzidos ao mais próximo. Um C6 pode sair como Am7 (mesmas notas).
- 7ª e diminutos são o ponto fraco: às vezes a 7ª não é detectada (A7 sai como A) ou aparece onde não tem.
- O baixo é a nota mais forte no grave. Bumbo, violão grave e baixo distorcido confundem. Use `--demucs`.
- Músicas com mudança de andamento, rubato (voz e violão livre) ou sem pulso claro alinham pior.
- Cifra muito diferente da gravação (outra versão, ao vivo) gera muitas "trocas extras" falsas.

## Arquivos

- `cifrar.py` — link/arquivo → cifra (e comparação opcional)
- `baixar.py` — download via yt-dlp (Spotify → busca no YouTube)
- `gerar_cifra.py` — monta a cifra em compassos
- `ao_vivo/` — página do modo ao vivo (`index.html` + `motor.js`), `servir.py` abre ela
- `comparar.py` — compara áudio × cifra do Cifra Club
- `cifra.py` — lê a cifra (formato Cifra Club, notação brasileira)
- `acordes.py` — detecção de acordes e baixo
- `alinhar.py` — alinha cifra × áudio, transposição, classificação das diferenças
- `relatorio.py` — HTML e JSON
- `gerar_teste.py`, `avaliar.py` — testes com gabarito
