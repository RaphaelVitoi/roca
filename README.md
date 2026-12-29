# Painel da Roça — Divinópolis (MG)

Painel web leve, offline-first e atualizado automaticamente para micro-produtores familiares (leitura confortável no sol, botões grandes, leitura em voz alta `pt-BR` e zero login).

**Site no ar:** <https://raphaelvitoi.github.io/roca/>

## As 3 abas

- **1. 🌱 Minha Roça Hoje:** resumo diário com dados ao vivo de Divinópolis (Open-Meteo), 4 indicadores essenciais, orientações para **Milho**, **Mamão** e **Abacate** 100% ajustadas ao solo (`encharcado`, `umido` ou `seco`), gráfico vetorial inline de 5 dias e 3 gavetas recolhíveis (**Caderninho Rápido da Roça** com cópia no WhatsApp, **El Niño e Clima dos Próximos Meses** e **Clima e Mercado da Semana**).
- **2. 📰 Jornal dos Pequenos Produtores** (atualização **semanal**): histórias práticas criadas por agricultores familiares em Minas, no Brasil e no mundo, com expansão **`Ler mais aqui`** na própria tela, voz `pt-BR` e aviso claro quando a fonte original está em inglês.
- **3. 🗞️ Jornal do Dia** (atualização **diária**): filtro diário jornalístico em português cobrindo **Agricultura**, **Política (Brasil e Exterior)**, **Futebol**, **Geopolítica** e **Curiosidades**. Abre no modo **`⭐ Resumo (5)`** (1 destaque por editoria para leitura rápida), com leitura em voz alta e envio direto no WhatsApp.

## Automação gratuita (GitHub Actions)

- **Diário (`05h00` Brasília / `08h00 UTC`):** [`.github/workflows/atualizar-diario.yml`](.github/workflows/atualizar-diario.yml) executa [`scripts/atualizar_jornal_diario.py`](scripts/atualizar_jornal_diario.py) e atualiza [`data/jornal_diario.json`](data/jornal_diario.json).
- **Semanal (segundas às `06h00` Brasília / `09h00 UTC`):** [`.github/workflows/atualizar-semanal.yml`](.github/workflows/atualizar-semanal.yml) executa [`scripts/atualizar_edicao.py`](scripts/atualizar_edicao.py) e atualiza [`data/edicao.json`](data/edicao.json).
- Ambos usam apenas biblioteca padrão do Python (zero `pip`, custo zero) e podem ser disparados manualmente na aba **Actions**.

## PWA offline

Instalável na tela inicial (Android e iPhone) com Service Worker (`sw.js`) e cache local dos dados mais recentes (`localStorage`).
