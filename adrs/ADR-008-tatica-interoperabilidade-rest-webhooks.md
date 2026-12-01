# ADR-008: Tática de Interoperabilidade — APIs RESTful e Webhooks com Validação de Assinatura

- **Status:** Aceito
- **Contexto:** O pagamento via PIX (QR Code ou código copia e cola) não ocorre no mesmo segundo da geração do pedido; o usuário paga no aplicativo bancário minutos depois, exigindo que o Veridt seja notificado pelo gateway financeiro com segurança.
- **Decisão:** Adotar comunicação RESTful combinada com Webhooks validados por assinatura digital.
- **Consequências:**
  - **Positivas (+):** Liberação quase instantânea dos créditos após pagamento PIX e conformidade de segurança financeira.
  - **Negativas / Trade-offs (-):** Exige implementação de idempotência no receptor do Webhook para evitar duplicação de créditos caso o gateway de pagamento envie o mesmo evento duas vezes.
