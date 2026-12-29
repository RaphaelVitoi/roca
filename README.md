# Painel da Roça — Divinópolis (MG)

Painel web leve e offline-first adaptado para produtores familiares (com foco em leitura confortável no sol, botões grandes, leitura em voz alta e internet rural 3G/4G).

**Site no ar:** <https://raphaelvitoi.github.io/roca/>

## O que inclui

- **Aba 1 — Minha Roça Hoje:** resumo rápido do dia (com botão de ouvir em voz alta e enviar no WhatsApp), indicadores de temperatura, chuva/umidade, El Niño, regra de rega e janela de pulverização/adubação; orientações práticas por cultura (**Milho**, **Mamão** e **Abacate**) ajustadas conforme a condição da terra; gráfico vetorial leve (sem bibliotecas pesadas) com números escritos direto nos pontos; resumo do El Niño no Centro-Oeste de MG; notícias de clima e mercado; e **Caderninho Rápido da Roça** salvo no próprio celular.
- **Aba 2 — Jornal dos Pequenos Produtores:** 6 histórias reais de soluções práticas em Minas, no Brasil e no mundo, com filtros simples, leitura em voz alta e envio direto no WhatsApp.
- **Funciona sem sinal (PWA):** pode ser instalado na tela inicial do celular, guarda a última previsão de tempo no `localStorage` e mantém o painel acessível offline via Service Worker.

## Como atualizar

Edite `index.html` e publique na branch `main`. O GitHub Pages atualiza automaticamente o endereço `https://raphaelvitoi.github.io/roca/`.
