import { describe, expect, it, vi } from 'vitest';
import { CORRELATION_ID_HEADER, createHttpClient } from './httpClient.ts';
import {
	createCreditLedgerClient,
	createOrganizationCreatorClient,
	createOrganizationMembersClient
} from './organizationClient.ts';

function jsonResponse(body: unknown, init: ResponseInit = {}): Response {
	return new Response(JSON.stringify(body), {
		status: 200,
		headers: {
			'content-type': 'application/json',
			...init.headers
		},
		...init
	});
}

describe('organizationClient (ISP: creator, members, credit ledger)', () => {
	it('creates an organization via POST /api/organizations', async () => {
		const fetchFn = vi.fn<typeof fetch>().mockResolvedValue(
			jsonResponse(
				{
					id: 'org-1',
					nome: 'Escritório Silva',
					tipo: 'LAW_FIRM',
					tenant_mode: 'SHARED_POOL',
					credit_balance: 12
				},
				{
					headers: {
						'content-type': 'application/json',
						[CORRELATION_ID_HEADER]: 'corr-org-1'
					}
				}
			)
		);

		const httpClient = createHttpClient({
			baseUrl: 'http://localhost:3001',
			getAuthToken: () => 'jwt-admin',
			generateCorrelationId: () => 'corr-org-1',
			fetchFn
		});
		const creator = createOrganizationCreatorClient(httpClient);

		const result = await creator.createOrganization({
			nome: 'Escritório Silva',
			tipo: 'LAW_FIRM',
			tenant_mode: 'SHARED_POOL'
		});

		expect(fetchFn).toHaveBeenCalledTimes(1);
		const [url, init] = fetchFn.mock.calls[0];
		expect(url).toBe('http://localhost:3001/api/organizations');
		expect(init?.method).toBe('POST');
		expect(init?.headers).toMatchObject({
			Authorization: 'Bearer jwt-admin',
			[CORRELATION_ID_HEADER]: 'corr-org-1'
		});
		expect(result.data).toEqual({
			id: 'org-1',
			name: 'Escritório Silva',
			type: 'LAW_FIRM',
			tenantMode: 'SHARED_POOL',
			creditBalance: 12
		});
	});

	it('lists, invites, updates role (PATCH), and removes (DELETE) members', async () => {
		const fetchFn = vi
			.fn<typeof fetch>()
			.mockResolvedValueOnce(
				jsonResponse([
					{
						user_id: 'u-1',
						nome_completo: 'Dr. Fulano',
						email: 'fulano@exemplo.com.br',
						tipo_perfil: 'ADVOGADO',
						numero_oab: '45.678/BA',
						org_role: 'ORG_ADMIN'
					}
				])
			)
			.mockResolvedValueOnce(
				jsonResponse({
					user_id: 'u-2',
					nome: 'Operador Teste',
					email: 'operador@exemplo.com.br',
					role: 'USUARIO_COMUM',
					org_role: 'RECORDER'
				})
			)
			.mockResolvedValueOnce(
				jsonResponse({
					user_id: 'u-2',
					nome: 'Operador Teste',
					email: 'operador@exemplo.com.br',
					role: 'USUARIO_COMUM',
					org_role: 'VIEWER'
				})
			)
			.mockResolvedValueOnce(new Response(null, { status: 204 }));

		const httpClient = createHttpClient({
			getAuthToken: () => 'jwt-admin',
			generateCorrelationId: () => 'corr-mem',
			fetchFn
		});
		const membersClient = createOrganizationMembersClient(httpClient);

		const list = await membersClient.listMembers();
		expect(list.data).toHaveLength(1);
		expect(list.data[0].orgRole).toBe('ORG_ADMIN');

		const invited = await membersClient.inviteMember({
			email: 'operador@exemplo.com.br',
			org_role: 'RECORDER'
		});
		expect(invited.data.orgRole).toBe('RECORDER');

		const updated = await membersClient.updateMemberRole('u-2', { org_role: 'VIEWER' });
		expect(updated.data.orgRole).toBe('VIEWER');
		expect(fetchFn.mock.calls[2][1]?.method).toBe('PATCH');
		expect(fetchFn.mock.calls[2][0]).toBe('/api/organizations/current/members/u-2');

		await membersClient.removeMember('u-2');
		expect(fetchFn.mock.calls[3][1]?.method).toBe('DELETE');
		expect(fetchFn.mock.calls[3][0]).toBe('/api/organizations/current/members/u-2');
	});

	it('reads wallet summary and credit ledger entries', async () => {
		const fetchFn = vi
			.fn<typeof fetch>()
			.mockResolvedValueOnce(jsonResponse({ organization_id: 'org-1', saldo: 27 }))
			.mockResolvedValueOnce(
				jsonResponse([
					{
						id: 'led-1',
						operation: 'PURCHASE',
						amount: 15,
						balance_after: 27,
						actor_name: 'Dr. Fulano',
						order_id: 'ORD-10',
						reason: 'Pacote Médio',
						created_at: '2026-10-22T10:00:00Z'
					}
				])
			);

		const httpClient = createHttpClient({ fetchFn, generateCorrelationId: () => 'corr-led' });
		const ledgerClient = createCreditLedgerClient(httpClient);

		const wallet = await ledgerClient.getWalletSummary();
		expect(wallet.data).toEqual({ organizationId: 'org-1', balance: 27 });

		const entries = await ledgerClient.listLedgerEntries();
		expect(entries.data).toEqual([
			{
				id: 'led-1',
				operation: 'PURCHASE',
				amount: 15,
				balanceAfter: 27,
				actorName: 'Dr. Fulano',
				referenceId: 'ORD-10',
				reason: 'Pacote Médio',
				createdAt: '2026-10-22T10:00:00Z'
			}
		]);
	});
});
