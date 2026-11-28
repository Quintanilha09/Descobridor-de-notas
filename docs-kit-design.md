# Kit de design para o Claude Code

Copie **o conteúdo desta pasta para a raiz do seu repositório** (a pasta `.claude/` e o arquivo `.mcp.json`) e faça commit.
Quando abrir o Claude Code no repositório, ele carrega tudo sozinho.

## O que tem aqui

Skills (em `.claude/skills/`):
- **impeccable** (pbakaus/impeccable, Apache 2.0): design, crítica, auditoria e polimento de interface. Comandos como `/impeccable audit`, `/impeccable polish`.
- **design-taste-frontend** (leonxlnx/taste-skill, MIT): "anti-slop", evita a cara genérica de site feito por IA. Pesa ~40 MB por causa das fotos e ícones de referência.
- **Skills do Emil Kowalski** (emilkowalski/skill, MIT): 20 skills de animação e acabamento (`emil-design-eng`, `animate`, `review-animations`, `apple-design`...). Algumas são de iOS/Expo e não servem para o app web; pode apagar `write-swift`, `animate-expo` e `mobile-native`.

MCPs (em `.mcp.json`):
- **figma**: servidor oficial da Figma. Na primeira vez o Claude Code pede para você entrar na conta Figma (rode `/mcp` e escolha figma).
- **playwright**: abre um navegador de verdade para o Claude testar e tirar print das telas. Precisa de Node instalado.

Observação: o impeccable baixa o próprio "motor" do GitHub na primeira vez que roda (com checagem de integridade).

Baixado em 28/11/2026, direto dos repositórios originais.
