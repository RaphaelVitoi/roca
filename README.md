# Painel da Roça — Divinópolis (MG)

Painel web leve, offline-first e atualizado automaticamente toda semana para micro-produtores familiares (leitura confortável no sol, botões grandes, leitura em voz alta `pt-BR` e zero login).

**Site no ar:** <https://raphaelvitoi.github.io/roca/>

## O que inclui

- **Aba 1 — Minha Roça Hoje (enxuta e direta):**
  - Resumo do dia com dados ao vivo de Divinópolis (Open-Meteo), leitura em voz alta e envio rápido no WhatsApp.
  - 4 indicadores essenciais: temperatura de hoje, chuva dos próximos 3 dias, regra da rega e janela de pulverização/adubação.
  - Orientações para **Milho**, **Mamão** e **Abacate** 100% ajustadas ao estado real da terra (`encharcado`, `umido` ou `seco`), sem contradições entre sol e chuva.
  - Gráfico vetorial inline leve (5 dias inteiros sem rolagem lateral no celular, com números escritos nos pontos).
  - 3 gavetas recolhíveis (sem poluir a leitura): **Caderninho Rápido da Roça** (com cópia de backup em 1 toque no WhatsApp), **El Niño e Próximos Meses** e **Clima e Mercado da Semana**.
- **Aba 2 — Jornal dos Pequenos Produtores:**
  - Edição carregada de [`data/edicao.json`](data/edicao.json) (com cache offline).
  - Expansão **`Ler mais aqui`** para ler a matéria traduzida/resumida na própria tela, sem anúncios.
  - Leitura em voz alta, envio no WhatsApp e sinalização clara quando a fonte original está em inglês.
- **Atualização semanal automática (custo zero):**
  - O workflow [`.github/workflows/atualizar-semanal.yml`](.github/workflows/atualizar-semanal.yml) roda toda segunda-feira às 06h00 (horário de Brasília) usando [`scripts/atualizar_edicao.py`](scripts/atualizar_edicao.py) (Python stdlib pura) para renovar notícias de clima/mercado em MG e histórias da agricultura familiar em `data/edicao.json`.
  - Também pode ser disparado manualmente na aba **Actions** do GitHub.
- **PWA offline:** instalável na tela inicial (Android e iPhone) com Service Worker (`sw.js`) e cache local no celular.
