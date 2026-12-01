# ADR-013: Priorização da Escalabilidade Assimétrica do Motor de Captura

- **Status:** Aceito
- **Contexto:** Enquanto operações de login e listagem consomem poucos recursos, renderizar páginas modernas em um navegador headless e codificar vídeo em tempo real exige alto processamento de CPU e RAM.
- **Decisão:** Priorizar a Escalabilidade isolando o serviço de captura do restante da aplicação.
- **Consequências:**
  - **Positivas (+):** Otimização de custos em nuvem e manutenção da performance sob carga.
  - **Negativas / Trade-offs (-):** Necessidade de orquestração de containers para os nós de captura.
