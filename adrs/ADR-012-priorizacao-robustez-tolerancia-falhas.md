# ADR-012: Priorização da Robustez e Tolerância a Falhas

- **Status:** Aceito
- **Contexto:** A gravação de vídeos de navegação web depende de sites externos instáveis, e o usuário consome créditos comprados previamente. Falhas durante a gravação ou no envio de confirmações por e-mail não podem causar perda financeira ao usuário nem corrupção do registro.
- **Decisão:** Priorizar a Robustez através de isolamento de falhas e transações compensatórias para os créditos.
- **Consequências:**
  - **Positivas (+):** Alta confiabilidade na cobrança de créditos e resiliência a páginas web maliciosas/pesadas.
  - **Negativas / Trade-offs (-):** Exige máquinas de estado mais elaboradas para controlar o status do registro (INICIADO, PROCESSANDO, CONCLUIDO, FALHA).

---

## Atualização (Novos Requisitos — Concorrência em Créditos Compartilhados)

- **Status da Atualização:** Proposto / Adendo
- **Motivação:** Com a introdução do compartilhamento de créditos entre usuários da mesma organização, múltiplas capturas podem ser iniciadas e encerradas concorrentemente debitando e estornando da mesma carteira organizacional.
- **Mudanças:**
  - Vincular a máquina de estados de captura e as transações compensatórias à **carteira de créditos da organização** (`credit_wallets` / ledger de movimentações, detalhado na ADR-018), e não mais a um saldo exclusivo por usuário.
  - Adotar controle explícito de concorrência nas operações de reserva, débito e estorno de créditos (transações ACID com *locking* adequado na linha do saldo e chaves de idempotência por captura) para impedir condições de corrida e estornos duplicados.
- **Consequências / Trade-offs:**
  - **Positivas (+):** Garante integridade financeira mesmo sob uso simultâneo intenso por grandes escritórios e instituições públicas, preservando trilha completa de qual membro consumiu ou estornou cada crédito.
  - **Negativas / Trade-offs (-):** Maior complexidade no ledger financeiro (controle de reservas, idempotência e contenção em locks) em comparação ao saldo individual simples.
