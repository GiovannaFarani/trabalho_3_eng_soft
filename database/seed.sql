-- =========================================================================
-- 1. PACOTES DE CRÉDITOS (Decisão D2 e Tela 2)
-- =========================================================================
INSERT INTO credit_packages (id, nome, quantidade_creditos, valor_unitario, valor_total, descricao_beneficios)
VALUES
    ('BASICO', 'Pacote Básico', 5, 19.90, 99.50, 'Para registros pontuais e primeiras capturas. Inclui SHA-256, WORM e relatório em PDF.'),
    ('MEDIO', 'Pacote Médio', 15, 16.90, 253.50, 'Mais flexibilidade para sua rotina de casos. Inclui SHA-256, WORM e relatório em PDF.'),
    ('PREMIUM', 'Pacote Premium', 50, 13.90, 695.00, 'Volume para equipes e demandas recorrentes. Inclui SHA-256, WORM e relatório em PDF.')
ON CONFLICT (id) DO NOTHING;

-- =========================================================================
-- 2. USUÁRIOS (Senha de todos: Senha@123)
-- =========================================================================
INSERT INTO users (id, nome_completo, email, senha_hash, cpf, tipo_perfil, numero_oab, termos_aceitos)
VALUES
    -- Escritório Silva & Associados (SHARED_POOL)
    (
        '11111111-1111-1111-1111-111111111111',
        'Dr. Fulano da Silva',
        'fulano@exemplo.com.br',
        '$2b$12$iEXK.LbXepaIua5Qjsu9kuCarJxDSFrt.ICgKO2y2nhJn6cWcMq/G',
        '123.456.789-09',
        'ADVOGADO',
        '45.678 / BA',
        TRUE
    ),
    (
        '33333333-3333-3333-3333-333333333333',
        'Carlos Operador',
        'operador@exemplo.com.br',
        '$2b$12$iEXK.LbXepaIua5Qjsu9kuCarJxDSFrt.ICgKO2y2nhJn6cWcMq/G',
        '333.444.555-66',
        'USUARIO_COMUM',
        NULL,
        TRUE
    ),
    (
        '44444444-4444-4444-4444-444444444444',
        'Ana Auditora',
        'auditor@exemplo.com.br',
        '$2b$12$iEXK.LbXepaIua5Qjsu9kuCarJxDSFrt.ICgKO2y2nhJn6cWcMq/G',
        '444.555.666-77',
        'USUARIO_COMUM',
        NULL,
        TRUE
    ),
    -- Instituição Pública (DEDICATED_SILO) para demonstrar isolamento físico (NR3 / ADR-017)
    (
        '22222222-2222-2222-2222-222222222222',
        'Dra. Maria Souza (Admin PGE)',
        'admin.pge@exemplo.gov.br',
        '$2b$12$iEXK.LbXepaIua5Qjsu9kuCarJxDSFrt.ICgKO2y2nhJn6cWcMq/G',
        '222.333.444-55',
        'ADVOGADO',
        '12.345 / BA',
        TRUE
    )
ON CONFLICT (id) DO NOTHING;

-- =========================================================================
-- 3. ORGANIZAÇÕES (ADR-017 e ADR-018)
-- =========================================================================
INSERT INTO organizations (id, nome, tipo, tenancy_mode, db_connection_key, storage_bucket)
VALUES
    (
        'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa',
        'Escritório Silva & Associados',
        'ESCRITORIO',
        'SHARED_POOL',
        'PRIMARY',
        'veridt-evidences'
    ),
    (
        'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb',
        'Procuradoria Geral do Estado (PGE)',
        'INSTITUICAO_PUBLICA',
        'DEDICATED_SILO',
        'DEDICATED',
        'veridt-evidences-pge'
    )
ON CONFLICT (id) DO NOTHING;

-- =========================================================================
-- 4. VÍNCULOS E PAPÉIS ORGANIZACIONAIS (NR1 / ADR-018)
-- =========================================================================
INSERT INTO organization_memberships (organization_id, user_id, org_role)
VALUES
    ('aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa', '11111111-1111-1111-1111-111111111111', 'ORG_ADMIN'),
    ('aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa', '33333333-3333-3333-3333-333333333333', 'RECORDER'),
    ('aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa', '44444444-4444-4444-4444-444444444444', 'VIEWER'),
    ('bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb', '22222222-2222-2222-2222-222222222222', 'ORG_ADMIN')
ON CONFLICT (organization_id, user_id) DO NOTHING;

-- =========================================================================
-- 5. CARTEIRAS COMPARTILHADAS E EXTRATO INICIAL (NR2 / ADR-018)
-- =========================================================================
INSERT INTO credit_wallets (organization_id, saldo)
VALUES
    ('aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa', 12),
    ('bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb', 50)
ON CONFLICT (organization_id) DO NOTHING;

INSERT INTO credit_ledger (organization_id, actor_user_id, delta, tipo, reference_id)
VALUES
    ('aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa', '11111111-1111-1111-1111-111111111111', 15, 'COMPRA', 'ORD-SEED-001'),
    ('aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa', '11111111-1111-1111-1111-111111111111', -3, 'CONSUMO', 'VRD-2026-0104'),
    ('bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb', '22222222-2222-2222-2222-222222222222', 50, 'CONTRATO', 'CONTRATO-PGE-2026');

-- =========================================================================
-- 6. REGISTROS DE DEMONSTRAÇÃO (REQ 12, Tela 4 e Máquina de Estados ADR-012)
-- =========================================================================
INSERT INTO records (
    id, organization_id, created_by_user_id, titulo, url_alvo,
    data_hora_inicio, data_hora_fim, duracao_segundos, num_imagens, num_videos,
    detalhes_resumo, status, arquivo_zip_nome, arquivo_zip_tamanho_bytes,
    sha256_hash, correlation_id
)
VALUES
    (
        'VRD-2026-0105',
        'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa',
        '33333333-3333-3333-3333-333333333333',
        'Oferta anunciada • Notebook Aurora 14',
        'https://loja.orbita.example/notebook-aurora-14',
        '2026-10-22 10:14:00',
        NULL,
        0,
        1,
        0,
        '1 vídeo em gravação • 1 imagem • sessão ativa',
        'INICIADO',
        NULL,
        NULL,
        NULL,
        'corr-seed-0105'
    ),
    (
        'VRD-2026-0104',
        'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa',
        '11111111-1111-1111-1111-111111111111',
        'Oferta anunciada • Notebook Aurora 14',
        'https://loja.orbita.example/notebook-aurora-14',
        '2026-10-22 09:32:10',
        '2026-10-22 09:35:24',
        194,
        4,
        1,
        '1 vídeo • 4 imagens • 00:03:14 • 48.5 MB',
        'CONCLUIDO',
        'veridt_evidencia_2026.zip',
        50855936,
        '8d24c6f1a9b307e54f12d8c06e91a3b7c5f0482db6a19e837d04c2fa9b5816e0',
        'corr-98a7-bc12'
    ),
    (
        'VRD-2026-0103',
        'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa',
        '33333333-3333-3333-3333-333333333333',
        'Publicação comercial • Campanha de preços',
        'https://vitrine.exemplo.com.br/campanha',
        '2026-10-22 08:15:00',
        '2026-10-22 08:17:42',
        162,
        2,
        1,
        'Gerando pacote ZIP • Verificação em andamento',
        'PROCESSANDO',
        NULL,
        NULL,
        'a1b2c3d4e5f60718293a4b5c6d7e8f90123456789abcdef0123456789abcdef0',
        'corr-seed-0103'
    ),
    (
        'VRD-2026-0102',
        'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa',
        '11111111-1111-1111-1111-111111111111',
        'Termos de serviço • Portal bancário',
        'https://banco.exemplo.com.br/termos',
        '2026-10-21 17:20:05',
        '2026-10-21 17:22:18',
        133,
        3,
        1,
        '1 vídeo • 3 imagens • 00:02:13 • 31.2 MB',
        'CONCLUIDO',
        'veridt_evidencia_0102.zip',
        32715571,
        '3c9e8b7a6d5f4e3c2b1a0987654321fedcba9876543210abcdef1234567890ab',
        'corr-seed-0102'
    ),
    (
        'VRD-2026-0101',
        'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa',
        '11111111-1111-1111-1111-111111111111',
        'Anúncio • Imóvel residencial',
        'https://imoveis.exemplo.com.br/anuncio-42',
        '2026-10-21 15:42:11',
        NULL,
        0,
        0,
        0,
        'URL indisponível • 1 crédito devolvido',
        'FALHA',
        NULL,
        NULL,
        NULL,
        'corr-seed-0101'
    )
ON CONFLICT (id) DO NOTHING;
