# ADR-016: Armazenamento de Evidências em Object Storage com Política WORM

- **Status:** Aceito
- **Contexto:** Os vídeos gravados, capturas de tela, relatórios PDF e arquivos ZIP precisam ser armazenados de forma segura, escalável e imutável para download futuro (REQ 15) e auditoria.
- **Decisão:** Adotar Object Storage com retenção WORM para os artefatos e banco relacional apenas para metadados e hashes.
- **Consequências:**
  - **Positivas (+):** Banco de dados leve e rápido, download de arquivos ZIP eficiente via URLs pré-assinadas e prova técnica de não-adulteração.
  - **Negativas / Trade-offs (-):** Impossibilidade de deletar arquivos antes do prazo de retenção expirar.

---

## Atualização (Novos Requisitos — Isolamento por Tenant e Portabilidade On-Premises)

- **Status da Atualização:** Proposto / Adendo
- **Motivação:** As novas demandas institucionais exigem isolamento de dados entre organizações (incluindo isolamento estrito para instituições públicas) e capacidade de executar a mesma base de código em infraestrutura própria do cliente, onde serviços gerenciados de um único provedor de nuvem (ex.: AWS S3 proprietário) podem não estar disponíveis.
- **Mudanças:**
  - Padronizar a comunicação com o armazenamento de evidências sobre uma abstração baseada na **API S3 com suporte a Object Lock (WORM)**, permitindo utilizar serviços gerenciados em nuvem no SaaS (ex.: AWS S3 Object Lock) e soluções auto-hospedadas compatíveis em on-premises (ex.: **MinIO com Object Lock**), mantendo uma única base de código (ADR-019).
  - Alinhar o particionamento do storage à estratégia de multi-tenancy híbrido (ADR-017):
    - **Instituições públicas / Enterprise:** bucket dedicado (ou instância dedicada em on-premises) com políticas de acesso e chaves de criptografia isoladas;
    - **Individuais e pequenos escritórios:** bucket compartilhado com isolamento lógico por prefixo de `organization_id` e controle rigoroso de geração de URLs pré-assinadas mediado por autorização organizacional.
- **Consequências / Trade-offs:**
  - **Positivas (+):** Elimina *vendor lock-in* de nuvem, garante o mesmo contrato técnico para SaaS e on-premises e mantém o isolamento de artefatos alinhado às exigências de segurança e custo de cada perfil de cliente.
  - **Negativas / Trade-offs (-):** Exige que a equipe de TI em instalações on-premises provisione e opere corretamente um Object Storage com Object Lock habilitado e políticas de backup/retenção adequadas.
