# ADR-006: Tática de Compliance e Arquivamento — Armazenamento Imutável (WORM) e Hashing SHA-256 na Origem

- **Status:** Aceito
- **Contexto:** Arquivos de mídia armazenados em sistemas de arquivos convencionais ou como BLOBs em bancos relacionais podem sofrer modificação por administradores ou falhas de disco, invalidando a cadeia de custódia em uma perícia judicial.
- **Decisão:** Adotar o cálculo de Hash SHA-256 na origem (registrado no banco e no relatório) e armazenamento de artefatos em Object Storage com retenção WORM.
- **Consequências:**
  - **Positivas (+):** Validade probatória plena dos relatórios (REQ 14) e pacotes ZIP (REQ 15), além de aliviar o banco de dados relacional do peso de arquivos de vídeo.
  - **Negativas / Trade-offs (-):** Impossibilidade de excluir objetos gravados antes do fim do período de retenção legal, exigindo cuidado com a separação de dados cadastrais (LGPD).

---

## Atualização (Novos Requisitos — Validade Jurídica em Infraestrutura Própria)

- **Status da Atualização:** Proposto / Adendo
- **Motivação:** Em instalações em infraestrutura própria, a equipe de TI do próprio cliente controla o ambiente de execução, o banco de dados e o armazenamento WORM local. Apenas calcular o hash SHA-256 localmente e gravar no storage da própria instituição não garante, por si só, a imparcialidade e a anterioridade exigidas para equiparar a força probatória à do ambiente gerenciado pelo Veridt.
- **Mudanças:**
  - Manter o cálculo de Hash SHA-256 na origem e a política WORM como base técnica de integridade, **complementando-os** com selagem criptográfica verificável externamente: **Carimbo do Tempo confiável (RFC 3161 / ICP-Brasil)** aplicado sobre o hash e **assinatura digital** do relatório e do manifesto do pacote ZIP (detalhado na ADR-020).
  - Assegurar que apenas o resumo criptográfico (hash) seja transmitido à Autoridade de Carimbo do Tempo (TSA), preservando integralmente o sigilo das evidências capturadas.
- **Consequências / Trade-offs:**
  - **Positivas (+):** Preserva a validade jurídica idêntica tanto no SaaS quanto em ambientes on-premises, permitindo que qualquer perito ou juiz valide a integridade e a data/hora da prova sem precisar confiar exclusivamente na TI da instituição que hospedou o sistema.
  - **Negativas / Trade-offs (-):** Adiciona uma etapa criptográfica externa ao fechamento da evidência, custo unitário de carimbo do tempo/certificados e necessidade de tratamento resiliente (retry/fila) para indisponibilidade temporária da TSA.
