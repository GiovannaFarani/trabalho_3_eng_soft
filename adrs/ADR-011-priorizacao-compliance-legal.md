# ADR-011: Priorização do Compliance Legal e Integridade de Provas

- **Status:** Aceito
- **Contexto:** O propósito de negócio do Veridt é gerar relatórios e arquivos de mídia que sirvam como provas válidas em processos judiciais. Sem garantia técnica de que a imagem ou vídeo não foi adulterado, a prova é impugnada.
- **Decisão:** Priorizar o Compliance Legal em todo o fluxo de captura e geração de relatórios/ZIP.
- **Consequências:**
  - **Positivas (+):** Alta confiabilidade jurídica e irrefutabilidade dos pacotes ZIP e relatórios gerados.
  - **Negativas / Trade-offs (-):** Maior custo de armazenamento e necessidade de separar dados de conta de usuário dos arquivos de evidência imutáveis.

---

## Atualização (Novos Requisitos — Equivalência Jurídica em Ambiente On-Premises)

- **Status da Atualização:** Proposto / Adendo
- **Motivação:** Instituições que implantarem o Veridt em infraestrutura própria sob gestão de sua equipe de TI precisam que as evidências produzidas possuam exatamente a mesma validade jurídica daquelas produzidas no ambiente SaaS do Veridt, sem manutenção de versões distintas do software.
- **Mudanças:**
  - Incluir no fluxo padrão de Compliance Legal (tanto no SaaS quanto no on-premises) a **comprovação criptográfica independente de infraestrutura** — carimbo do tempo confiável (RFC 3161 / ICP-Brasil) e assinatura digital verificável do relatório e do pacote ZIP (ADR-020).
  - Registrar nos metadados da cadeia de custódia a organização proprietária e o membro responsável pela captura, preservando a separação entre dados pessoais/cadastrais (LGPD) e artefatos probatórios imutáveis.
- **Consequências / Trade-offs:**
  - **Positivas (+):** Evita impugnação judicial baseada no argumento de controle unilateral da infraestrutura pela instituição usuária, mantendo um único fluxo probatório unificado para todas as implantações.
  - **Negativas / Trade-offs (-):** Exige governança sobre certificados digitais, renovação de chaves e integração com Autoridade de Carimbo do Tempo (TSA), elevando o custo por registro em comparação ao hash puramente local.
