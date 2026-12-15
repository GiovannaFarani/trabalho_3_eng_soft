import { authSession } from '../auth/session.svelte.ts';
import {
	createHttpClient,
	type ApiResponse,
	type HttpGetClient,
	type HttpPostClient,
	type RequestOptions
} from './httpClient.ts';

export type PaymentMethod = 'VERIDT_PIX' | 'MERCADO_PAGO';

export type PaymentOrderStatus = 'PENDING' | 'PAID' | 'FAILED' | 'EXPIRED' | (string & {});

export interface CreditPackageDto {
	id: string;
	nome: string;
	quantidade_creditos: number;
	valor_por_credito: number;
	valor_total?: number;
	descricao_beneficios: string;
}

export interface CreditPackage {
	id: string;
	name: string;
	credits: number;
	pricePerCredit: number;
	totalPrice: number;
	description: string;
}

export interface BillingAddressRequest {
	nome_completo: string;
	email: string;
	telefone: string;
	cpf: string;
	cnpj?: string | null;
	cep: string;
	endereco: string;
	numero: string;
	complemento: string;
	bairro: string;
	cidade: string;
	estado: string;
}

export interface CreatePaymentOrderRequest extends BillingAddressRequest {
	package_id: string;
	payment_method: PaymentMethod;
}

export interface PaymentOrderDto {
	order_id?: string;
	id?: string;
	status: PaymentOrderStatus;
	payment_method: PaymentMethod;
	amount_brl?: number;
	credits?: number;
	pix_copy_paste?: string | null;
	pix_qr_code_base64?: string | null;
	mercado_pago_url?: string | null;
	expires_at?: string | null;
	credit_balance?: number | null;
}

export interface PaymentOrder {
	orderId: string;
	status: PaymentOrderStatus;
	paymentMethod: PaymentMethod;
	amountBrl: number;
	credits: number;
	pixCopyPaste: string | null;
	pixQrCodeBase64: string | null;
	mercadoPagoUrl: string | null;
	expiresAt: string | null;
	creditBalance: number | null;
}

export interface ContractualAllocationRequest {
	credits: number;
	reference_id?: string | null;
}

export interface ContractualAllocationDto {
	organization_id: string;
	credits_added: number;
	new_balance: number;
	reference_id: string;
}

export interface ContractualAllocationResult {
	organizationId: string;
	creditsAdded: number;
	newBalance: number;
	referenceId: string;
}

/**
 * Interface Segregation Principle (ISP):
 * Narrow contract for On-Premises contractual credit allocation (`POST /api/billing/allocations`, ADR-015/019).
 */
export interface BillingAllocationsClient {
	allocateContractualCredits(
		payload: ContractualAllocationRequest,
		options?: RequestOptions
	): Promise<ApiResponse<ContractualAllocationResult>>;
}

/**
 * Interface Segregation Principle (ISP):
 * Narrow read-only contract for listing credit packages (`GET /api/billing/packages`, REQ 05 / D2).
 */
export interface BillingPackagesClient {
	listPackages(options?: RequestOptions): Promise<ApiResponse<CreditPackage[]>>;
}

/**
 * Interface Segregation Principle (ISP):
 * Narrow contract for creating and polling credit payment orders (`POST /api/billing/orders`, REQ 05/06).
 */
export interface BillingOrdersClient {
	createOrder(
		payload: CreatePaymentOrderRequest,
		options?: RequestOptions
	): Promise<ApiResponse<PaymentOrder>>;
	getOrderStatus(orderId: string, options?: RequestOptions): Promise<ApiResponse<PaymentOrder>>;
}

export const BRAZILIAN_STATES = [
	{ code: 'AC', label: 'AC — Acre' },
	{ code: 'AL', label: 'AL — Alagoas' },
	{ code: 'AP', label: 'AP — Amapá' },
	{ code: 'AM', label: 'AM — Amazonas' },
	{ code: 'BA', label: 'BA — Bahia' },
	{ code: 'CE', label: 'CE — Ceará' },
	{ code: 'DF', label: 'DF — Distrito Federal' },
	{ code: 'ES', label: 'ES — Espírito Santo' },
	{ code: 'GO', label: 'GO — Goiás' },
	{ code: 'MA', label: 'MA — Maranhão' },
	{ code: 'MT', label: 'MT — Mato Grosso' },
	{ code: 'MS', label: 'MS — Mato Grosso do Sul' },
	{ code: 'MG', label: 'MG — Minas Gerais' },
	{ code: 'PA', label: 'PA — Pará' },
	{ code: 'PB', label: 'PB — Paraíba' },
	{ code: 'PR', label: 'PR — Paraná' },
	{ code: 'PE', label: 'PE — Pernambuco' },
	{ code: 'PI', label: 'PI — Piauí' },
	{ code: 'RJ', label: 'RJ — Rio de Janeiro' },
	{ code: 'RN', label: 'RN — Rio Grande do Norte' },
	{ code: 'RS', label: 'RS — Rio Grande do Sul' },
	{ code: 'RO', label: 'RO — Rondônia' },
	{ code: 'RR', label: 'RR — Roraima' },
	{ code: 'SC', label: 'SC — Santa Catarina' },
	{ code: 'SP', label: 'SP — São Paulo' },
	{ code: 'SE', label: 'SE — Sergipe' },
	{ code: 'TO', label: 'TO — Tocantins' }
] as const;

const brlFormatter = new Intl.NumberFormat('pt-BR', {
	style: 'currency',
	currency: 'BRL'
});

export function formatCurrencyBrl(value: number): string {
	return brlFormatter.format(Number.isFinite(value) ? value : 0);
}

export function formatCep(value: string): string {
	const digits = value.replace(/\D/g, '').slice(0, 8);
	if (digits.length <= 5) return digits;
	return `${digits.slice(0, 5)}-${digits.slice(5)}`;
}

export function formatPhone(value: string): string {
	const digits = value.replace(/\D/g, '').slice(0, 11);
	if (digits.length <= 2) return digits;
	if (digits.length <= 6) return `(${digits.slice(0, 2)}) ${digits.slice(2)}`;
	if (digits.length <= 10) {
		return `(${digits.slice(0, 2)}) ${digits.slice(2, 6)}-${digits.slice(6)}`;
	}
	return `(${digits.slice(0, 2)}) ${digits.slice(2, 7)}-${digits.slice(7)}`;
}

export function formatCpfOrCnpj(value: string): string {
	const digits = value.replace(/\D/g, '').slice(0, 14);
	if (digits.length <= 11) {
		if (digits.length <= 3) return digits;
		if (digits.length <= 6) return `${digits.slice(0, 3)}.${digits.slice(3)}`;
		if (digits.length <= 9) {
			return `${digits.slice(0, 3)}.${digits.slice(3, 6)}.${digits.slice(6)}`;
		}
		return `${digits.slice(0, 3)}.${digits.slice(3, 6)}.${digits.slice(6, 9)}-${digits.slice(9)}`;
	}
	if (digits.length <= 12) {
		return `${digits.slice(0, 2)}.${digits.slice(2, 5)}.${digits.slice(5, 8)}/${digits.slice(8)}`;
	}
	return `${digits.slice(0, 2)}.${digits.slice(2, 5)}.${digits.slice(5, 8)}/${digits.slice(8, 12)}-${digits.slice(12)}`;
}

export function isValidCpfOrCnpjLength(value: string): boolean {
	const digits = value.replace(/\D/g, '');
	return digits.length === 11 || digits.length === 14;
}

export function mapCreditPackageDto(dto: CreditPackageDto): CreditPackage {
	const credits = Number.isFinite(dto.quantidade_creditos) ? dto.quantidade_creditos : 0;
	const pricePerCredit = Number.isFinite(dto.valor_por_credito) ? dto.valor_por_credito : 0;
	const totalPrice =
		typeof dto.valor_total === 'number' && Number.isFinite(dto.valor_total)
			? dto.valor_total
			: Number((credits * pricePerCredit).toFixed(2));

	return {
		id: String(dto.id),
		name: dto.nome,
		credits,
		pricePerCredit,
		totalPrice,
		description: dto.descricao_beneficios
	};
}

export function mapPaymentOrderDto(dto: PaymentOrderDto): PaymentOrder {
	return {
		orderId: String(dto.order_id ?? dto.id ?? ''),
		status: dto.status,
		paymentMethod: dto.payment_method,
		amountBrl: typeof dto.amount_brl === 'number' ? dto.amount_brl : 0,
		credits: typeof dto.credits === 'number' ? dto.credits : 0,
		pixCopyPaste: dto.pix_copy_paste ?? null,
		pixQrCodeBase64: dto.pix_qr_code_base64 ?? null,
		mercadoPagoUrl: dto.mercado_pago_url ?? null,
		expiresAt: dto.expires_at ?? null,
		creditBalance:
			typeof dto.credit_balance === 'number' && Number.isFinite(dto.credit_balance)
				? Math.max(0, Math.floor(dto.credit_balance))
				: null
	};
}

export function createBillingPackagesClient(httpClient: HttpGetClient): BillingPackagesClient {
	return {
		async listPackages(options) {
			const response = await httpClient.get<CreditPackageDto[]>('/api/billing/packages', options);
			const items = Array.isArray(response.data) ? response.data : [];
			return {
				data: items.map(mapCreditPackageDto),
				correlationId: response.correlationId
			};
		}
	};
}

export function createBillingOrdersClient(
	httpClient: HttpGetClient & HttpPostClient
): BillingOrdersClient {
	return {
		async createOrder(payload, options) {
			const response = await httpClient.post<PaymentOrderDto, CreatePaymentOrderRequest>(
				'/api/billing/orders',
				payload,
				options
			);
			return {
				data: mapPaymentOrderDto(response.data),
				correlationId: response.correlationId
			};
		},
		async getOrderStatus(orderId, options) {
			const encodedId = encodeURIComponent(orderId);
			const response = await httpClient.get<PaymentOrderDto>(
				`/api/billing/orders/${encodedId}`,
				options
			);
			return {
				data: mapPaymentOrderDto(response.data),
				correlationId: response.correlationId
			};
		}
	};
}

export function createBillingAllocationsClient(
	httpClient: HttpPostClient
): BillingAllocationsClient {
	return {
		async allocateContractualCredits(payload, options) {
			const response = await httpClient.post<
				ContractualAllocationDto,
				ContractualAllocationRequest
			>('/api/billing/allocations', payload, options);
			return {
				data: {
					organizationId: String(response.data.organization_id),
					creditsAdded: Number.isFinite(response.data.credits_added)
						? Math.max(0, Math.floor(response.data.credits_added))
						: 0,
					newBalance: Number.isFinite(response.data.new_balance)
						? Math.max(0, Math.floor(response.data.new_balance))
						: 0,
					referenceId: String(response.data.reference_id ?? '')
				},
				correlationId: response.correlationId
			};
		}
	};
}

const coreServiceBaseUrl =
	(import.meta as ImportMeta & { env?: Record<string, string | undefined> }).env
		?.VITE_CORE_SERVICE_URL ?? '';

export const billingHttpClient = createHttpClient({
	baseUrl: coreServiceBaseUrl,
	getAuthToken: () => authSession.getAuthToken(),
	onUnauthorized: () => authSession.clearSession()
});

export const billingPackagesClient: BillingPackagesClient =
	createBillingPackagesClient(billingHttpClient);

export const billingOrdersClient: BillingOrdersClient =
	createBillingOrdersClient(billingHttpClient);

export const billingAllocationsClient: BillingAllocationsClient =
	createBillingAllocationsClient(billingHttpClient);
