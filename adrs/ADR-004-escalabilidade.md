# ADR-004: Escalabilidade

- **Status:** Aceito
- **Contexto:** O perfil de consumo computacional do sistema é altamente assimétrico: enquanto cadastrar usuários (REQ 01) e listar registros (REQ 12) exigem recursos mínimos, abrir sessões de navegação web, gravar vídeos (REQ 08, 09) e compactar pacotes ZIP (REQ 15) exigem uso intensivo de CPU e memória.
- **Decisão:** Eleger Scalability como uma das 4 características arquiteturais prioritárias do sistema.
- **Consequências:**
  - **Positivas (+):** Capacidade de absorver picos de gravações simultâneas mantendo o portal administrativo rápido e responsivo.
  - **Negativas / Trade-offs (-):** Descarta arquiteturas puramente monolíticas de processo único, exigindo particionamento da solução em unidades escaláveis independentes.
