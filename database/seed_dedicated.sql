-- =========================================================================
-- SEED DO BANCO DEDICADO (DEDICATED_SILO — Instituição Pública PGE / NR3)
-- =========================================================================
INSERT INTO credit_wallets (organization_id, saldo)
VALUES ('bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb', 50)
ON CONFLICT (organization_id) DO NOTHING;

INSERT INTO credit_ledger (organization_id, actor_user_id, delta, tipo, reference_id)
SELECT
    'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb',
    '22222222-2222-2222-2222-222222222222',
    50,
    'CONTRATO',
    'CONTRATO-PGE-2026'
WHERE NOT EXISTS (
    SELECT 1
    FROM credit_ledger
    WHERE organization_id = 'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb'
      AND reference_id = 'CONTRATO-PGE-2026'
);
