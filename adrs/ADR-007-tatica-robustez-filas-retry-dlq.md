# ADR-007: Tática de Robustez e Escalabilidade — Filas de Mensagens com Retry e Dead Letter Queues (DLQ)

- **Status:** Aceito
- **Contexto:** A renderização de páginas em navegador headless, a compactação de arquivos ZIP pesados e o disparo de e-mails via SMTP externo possuem latência variável e estão sujeitos a falhas transitórias de rede.
- **Decisão:** Adotar Filas de Mensagens com Retry e DLQ para orquestrar tarefas assíncronas entre os serviços e o motor de captura/notificação.
- **Consequências:**
  - **Positivas (+):** Mitigação de gargalos sob alta concorrência e recuperação automática de falhas temporárias de rede ou SMTP.
  - **Negativas / Trade-offs (-):** Introduz necessidade de monitoramento ativo da DLQ e atualização assíncrona de status na interface do usuário.
