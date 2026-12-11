-- =========================================================================
-- 1. PACOTES DE CRÉDITOS (Decisão D2 e Tela 2)
-- =========================================================================
INSERT INTO credit_packages (id, nome, quantidade_creditos, valor_unitario, valor_total, descricao_beneficios)
VALUES
    ('BASICO', 'Pacote Básico', 5, 19.90, 99.50, 'Para registros pontuais e primeiras capturas. Inclui SHA-256, WORM e relatório em PDF.'),
    ('MEDIO', 'Pacote Médio', 15, 16.90, 253.50, 'Mais flexibilidade para sua rotina de casos. Inclui SHA-256, WORM e relatório em PDF.'),
    ('PREMIUM', 'Pacote Premium', 50, 13.90, 695.00, 'Volume para equipes e demandas recorrentes. Inclui SHA-256, WORM e relatório em PDF.');

-- =========================================================================
-- 2. USUÁRIOS (Senha de todos: Senha@123)
-- =========================================================================
INSERT INTO users (id, nome_completo, email, senha_hash, cpf, tipo_perfil, numero_oab, termos_aceitos)
VALUES
    -- Usuário original (Organização Pessoal - SHARED_POOL)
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
    -- Usuários da Instituição Pública (DEDICATED_SILO) para testar RBAC (ADR-018)
    (
        '22222222-2222-2222-2222-222222222222',
        'Dra. Maria Souza (Admin PGE)',
        'admin.pge@exemplo.gov.br',
        '$2b$12$iEXK.LbXepaIua5Qjsu9kuCarJxDSFrt.ICgKO2y2nhJn
