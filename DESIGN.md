# Design: Cifra ao vivo

Mundo visual: **ladrilho hidráulico**. Cada compasso da cifra é um ladrilho; compassos iguais recebem o mesmo motivo, e o contador "Nª vez" mostra a repetição. Superfície de uso (Operate): o músico lê o acorde de longe, com as mãos no instrumento.

## Cores (claro / escuro)
| papel | claro | escuro |
|---|---|---|
| chão (rejunte claro) | #e9edf4 | #0b101b |
| ladrilho | #fbfcfe | #141b2b |
| rejunte | #d3d9e5 | #232d45 |
| tinta | #111827 | #e7ebf4 |
| texto secundário | #566079 | #99a4bd |
| cobalto (faixa, compasso ao vivo, tempos) | #1d3fa6 | #1a3591 |
| cobalto claro | #dde5fa | #1c2a55 |
| motivos | #c7d3f3, #f0d9cf, #e9dcb8 | #22305a, #3a2626, #3a3320 |
| gravar / erro | #a3262a | #ff7b70 |
| "ainda pode mudar" | #8f5b00 | #f0b44c |

## Tipo
Archivo (variável, hospedada em ao_vivo/fonts). Acorde atual 800, até 120px; baixo invertido em 500 e metade do tamanho. Interface 400–700, 13–22px. Números tabulares. Texto da cifra exportada em monoespaçada do sistema (é dado alinhado).

## Componentes
Faixa de cobalto com estado, tempo e volume; cartão do acorde com 4 barras de tempo e certeza; cartão de fatos (andamento, compasso, nº de compassos) e últimas trocas; Ajustes em `<details>`; piso de ladrilhos (grade com rejunte de 4px, colunas = compassos por linha, máx. 190px cada); alternância Ladrilhos/Texto; barra fixa embaixo com Gravar (principal, largura cheia no celular) e Arquivo. Ícones SVG de traço 1,8.

## Movimento
Curva cubic-bezier(.23,1,.32,1). Ladrilho novo entra em .32s (opacidade + escala .96). Troca de acorde .22s com desfoque leve. Botões escala .97 ao apertar. Tudo desligado com prefers-reduced-motion.
