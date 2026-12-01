# ADR-003: Robustez

- **Status:** Aceito
- **Contexto:** A operação do Veridt une um modelo financeiro pré-pago (compra de pacotes de créditos básico, médio e premium — D2) com uma operação sujeita a instabilidades externas (acessar sites de terceiros na internet, gravar mídias e disparar confirmações obrigatórias por e-mail).
- **Decisão:** Eleger Robustness como uma das 4 características arquiteturais prioritárias do sistema.
- **Consequências:**
  - **Positivas (+):** Proteção financeira do cliente contra cobranças indevidas em capturas interrompidas e alta confiabilidade no fluxo de ponta a ponta.
  - **Negativas / Trade-offs (-):** Aumento suave no tempo total de processamento devido às validações de integridade e controle de estado.

---

## Atualização (Novos Requisitos — Compartilhamento de Créditos na Organização)

- **Status da Atualização:** Proposto / Adendo
- **Motivação:** Com o compartilhamento de créditos entre múltiplos usuários de uma mesma organização, diversos membros podem iniciar capturas simultaneamente consumindo da mesma carteira organizacional. Isso introduz cenários de concorrência (*race conditions*) que não existiam no modelo estritamente individual.
- **Mudanças:**
  - Expandir os requisitos de Robustez para contemplar **consistência concorrente no débito e estorno de créditos compartilhados** por organização.
  - Garantir que falhas em uma captura iniciada por um membro acionem a transação compensatória corretamente para a carteira da organização, sem bloquear nem corromper capturas paralelas de outros membros.
- **Consequências / Trade-offs:**
  - **Positivas (+):** Evita saldos negativos, cobranças duplicadas ou estornos inconsistentes em organizações com alto volume de capturas simultâneas.
  - **Negativas / Trade-offs (-):** Pequena contenção transacional (locks otimistas ou pessimistas) sobre o registro de saldo da organização em momentos de pico de requisições simultâneas do mesmo tenant.
