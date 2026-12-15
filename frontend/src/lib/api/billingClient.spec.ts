import { describe, expect, it, vi } from 'vitest';
import {
	createBillingAllocationsClient,
	createBillingOrdersClient,
	createBillingPackagesClient,
	formatCep,
	formatCpfOrCnpj,
	formatPhone,
	isValidCpfOrCnpjLength
} from './billingClient.ts';
import { CORRELATION_ID_HEADER, createHttpClient } from './httpClient.ts';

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

describe('billingClient (ISP: packages & orders)', () => {
	it('lists credit packages from GET /api/billing/packages', async () => {
		const fetchFn = vi.fn<typeof fetch>().mockResolvedValue(
			jsonResponse([
				{
					id: 'basico',
					nome: 'Pacote Básico - 5 créditos',
					quantidade_creditos: 5,
					valor_por_credito: 19.9,
					descricao_beneficios: 'Para registros pontuais.'
				}
			])
		);

		const httpClient = createHttpClient({
			baseUrl: 'http://localhost:3001',
			generateCorrelationId: () => 'corr-pkg',
			fetchFn
		});
		const client = createBillingPackagesClient(httpClient);

		const result = await client.listPackages();
		expect(fetchFn.mock.calls[0][0]).toBe('http://localhost:3001/api/billing/packages');
		expect(result.data).toEqual([
			{
				id: 'basico',
				name: 'Pacote Básico - 5 créditos',
				credits: 5,
				pricePerCredit: 19.9,
				totalPrice: 99.5,
				description: 'Para registros pontuais.'
			}
		]);
	});

	it('creates a PIX payment order and polls its status', async () => {
		const fetchFn = vi
			.fn<typeof fetch>()
			.mockResolvedValueOnce(
				jsonResponse(
					{
						order_id: 'ORD-4821',
						status: 'PENDING',
						payment_method: 'VERIDT_PIX',
						amount_brl: 253.5,
						credits: 15,
						pix_copy_paste: '00020126580014BR.GOV.BCB.PIX',
						pix_qr_code_base64: 'iVBORw0KGgo='
					},
					{
						headers: {
							'content-type': 'application/json',
							[CORRELATION_ID_HEADER]: 'corr-ord-1'
						}
					}
				)
			)
			.mockResolvedValueOnce(
				jsonResponse({
					order_id: 'ORD-4821',
					status: 'PAID',
					payment_method: 'VERIDT_PIX',
					amount_brl: 253.5,
					credits: 15,
					credit_balance: 27
				})
			);

		const httpClient = createHttpClient({
			getAuthToken: () => 'jwt-admin',
			generateCorrelationId: () => 'corr-ord-1',
			fetchFn
		});
		const ordersClient = createBillingOrdersClient(httpClient);

		const created = await ordersClient.createOrder({
			package_id: 'medio',
			payment_method: 'VERIDT_PIX',
			nome_completo: 'Dr. Fulano',
			email: 'fulano@exemplo.com.br',
			telefone: '(71) 99984-2760',
			cpf: '123.456.789-09',
			cep: '41820-020',
			endereco: 'Av. Tancredo Neves',
			numero: '620',
			complemento: 'Sala 804',
			bairro: 'Caminho das Árvores',
			cidade: 'Salvador',
			estado: 'BA'
		});

		expect(created.correlationId).toBe('corr-ord-1');
		expect(created.data.orderId).toBe('ORD-4821');
		expect(created.data.pixCopyPaste).toBe('00020126580014BR.GOV.BCB.PIX');

		const polled = await ordersClient.getOrderStatus('ORD-4821');
		expect(polled.data.status).toBe('PAID');
		expect(polled.data.creditBalance).toBe(27);
	});

	it('formats CEP, phone, CPF, and CNPJ values (ADR-015)', () => {
		expect(formatCep('41820020')).toBe('41820-020');
		expect(formatPhone('71999842760')).toBe('(71) 99984-2760');
		expect(formatPhone('7133334444')).toBe('(71) 3333-4444');
		expect(formatCpfOrCnpj('12345678909')).toBe('123.456.789-09');
		expect(formatCpfOrCnpj('12345678000199')).toBe('12.345.678/0001-99');
		expect(isValidCpfOrCnpjLength('123.456.789-09')).toBe(true);
		expect(isValidCpfOrCnpjLength('12.345.678/0001-99')).toBe(true);
		expect(isValidCpfOrCnpjLength('12345')).toBe(false);
	});

	it('allocates contractual credits via POST /api/billing/allocations (On-Premises)', async () => {
		const fetchFn = vi.fn<typeof fetch>().mockResolvedValue(
			jsonResponse(
				{
					organization_id: 'org-1',
					credits_added: 100,
					new_balance: 150,
					reference_id: 'CONTRATO-2026-01'
				},
				{ status: 201 }
			)
		);

		const httpClient = createHttpClient({
			baseUrl: 'http://localhost:3001',
			getAuthToken: () => 'jwt-admin',
			generateCorrelationId: () => 'corr-alloc',
			fetchFn
		});
		const client = createBillingAllocationsClient(httpClient);

		const result = await client.allocateContractualCredits({
			credits: 100,
			reference_id: 'CONTRATO-2026-01'
		});

		expect(fetchFn.mock.calls[0][0]).toBe('http://localhost:3001/api/billing/allocations');
		expect(result.data).toEqual({
			organizationId: 'org-1',
			creditsAdded: 100,
			newBalance: 150,
			referenceId: 'CONTRATO-2026-01'
		});
	});
});
