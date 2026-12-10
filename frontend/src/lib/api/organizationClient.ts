import {
	authSession,
	normalizeOrgRole,
	normalizeTenantMode,
	type OrgRole,
	type TenantMode
} from '../auth/session.svelte.ts';
import {
	createHttpClient,
	type ApiResponse,
	type HttpDeleteClient,
	type HttpGetClient,
	type HttpPatchClient,
	type HttpPostClient,
	type RequestOptions
} from './httpClient.ts';

export type OrganizationType = 'PERSONAL' | 'LAW_FIRM' | 'PUBLIC_INSTITUTION' | (string & {});

export interface CreateOrganizationRequest {
	nome: string;
	tipo?: OrganizationType;
	tenant_mode?: TenantMode;
}

export interface OrganizationDto {
	id: string;
	nome: string;
	tipo?: OrganizationType;
	tenant_mode?: TenantMode | string;
	credit_balance?: number;
}

export interface OrganizationSummary {
	id: string;
	name: string;
	type: OrganizationType;
	tenantMode: TenantMode;
	creditBalance: number;
}

export interface OrganizationMemberDto {
	user_id: string;
	nome_completo?: string | null;
	nome?: string | null;
	email: string;
	tipo_perfil?: string | null;
	role?: string | null;
	numero_oab?: string | null;
	org_role: OrgRole | string;
	joined_at?: string | null;
}

export interface OrganizationMember {
	userId: string;
	name: string;
	email: string;
	profileType: string | null;
	oab: string | null;
	orgRole: OrgRole;
	joinedAt: string | null;
}

export interface InviteMemberRequest {
	email: string;
	org_role: OrgRole;
}

export interface UpdateMemberRoleRequest {
	org_role: OrgRole;
}

export type CreditLedgerOperation = 'PURCHASE' | 'DEBIT' | 'REFUND' | 'ALLOCATION' | (string & {});

export interface CreditLedgerEntryDto {
	id: string;
	operation?: CreditLedgerOperation;
	tipo?: CreditLedgerOperation;
	amount?: number;
	quantidade?: number;
	balance_after?: number | null;
	actor_name?: string | null;
	actor_email?: string | null;
	record_id?: string | null;
	order_id?: string | null;
	reason?: string | null;
	descricao?: string | null;
	created_at: string;
}

export interface CreditLedgerEntry {
	id: string;
	operation: CreditLedgerOperation;
	amount: number;
	balanceAfter: number | null;
	actorName: string;
	referenceId: string | null;
	reason: string;
	createdAt: string;
}

export interface WalletSummaryDto {
	organization_id?: string;
	saldo?: number;
	credit_balance?: number;
}

export interface WalletSummary {
	organizationId: string | null;
	balance: number;
}

/**
 * Interface Segregation Principle (ISP):
 * Narrow contract for creating an organization (`POST /api/organizations`).
 */
export interface OrganizationCreatorClient {
	createOrganization(
		payload: CreateOrganizationRequest,
		options?: RequestOptions
	): Promise<ApiResponse<OrganizationSummary>>;
}

/**
 * Interface Segregation Principle (ISP):
 * Narrow contract for managing organization members (NR1).
 */
export interface OrganizationMembersClient {
	listMembers(options?: RequestOptions): Promise<ApiResponse<OrganizationMember[]>>;
	inviteMember(
		payload: InviteMemberRequest,
		options?: RequestOptions
	): Promise<ApiResponse<OrganizationMember>>;
	updateMemberRole(
		userId: string,
		payload: UpdateMemberRoleRequest,
		options?: RequestOptions
	): Promise<ApiResponse<OrganizationMember>>;
	removeMember(userId: string, options?: RequestOptions): Promise<ApiResponse<void>>;
}

/**
 * Interface Segregation Principle (ISP):
 * Narrow contract for reading shared organization wallet balance and credit ledger (NR2).
 */
export interface CreditLedgerClient {
	getWalletSummary(options?: RequestOptions): Promise<ApiResponse<WalletSummary>>;
	listLedgerEntries(options?: RequestOptions): Promise<ApiResponse<CreditLedgerEntry[]>>;
}

export function mapOrganizationDto(dto: OrganizationDto): OrganizationSummary {
	return {
		id: String(dto.id),
		name: dto.nome,
		type: dto.tipo ?? 'LAW_FIRM',
		tenantMode: normalizeTenantMode(dto.tenant_mode),
		creditBalance:
			typeof dto.credit_balance === 'number' && Number.isFinite(dto.credit_balance)
				? Math.max(0, Math.floor(dto.credit_balance))
				: 0
	};
}

export function mapOrganizationMemberDto(dto: OrganizationMemberDto): OrganizationMember {
	return {
		userId: String(dto.user_id),
		name: (dto.nome_completo ?? dto.nome ?? dto.email).trim(),
		email: dto.email.trim(),
		profileType: dto.tipo_perfil ?? dto.role ?? null,
		oab: dto.numero_oab?.trim() || null,
		orgRole: normalizeOrgRole(dto.org_role),
		joinedAt: dto.joined_at ?? null
	};
}

export function mapCreditLedgerEntryDto(dto: CreditLedgerEntryDto): CreditLedgerEntry {
	const rawAmount = dto.amount ?? dto.quantidade ?? 0;
	return {
		id: String(dto.id),
		operation: dto.operation ?? dto.tipo ?? 'DEBIT',
		amount: Number.isFinite(rawAmount) ? rawAmount : 0,
		balanceAfter:
			typeof dto.balance_after === 'number' && Number.isFinite(dto.balance_after)
				? dto.balance_after
				: null,
		actorName: (dto.actor_name ?? dto.actor_email ?? 'Sistema').trim(),
		referenceId: dto.record_id ?? dto.order_id ?? null,
		reason: (dto.reason ?? dto.descricao ?? 'Movimentação de créditos').trim(),
		createdAt: dto.created_at
	};
}

export function createOrganizationCreatorClient(
	httpClient: HttpPostClient
): OrganizationCreatorClient {
	return {
		async createOrganization(payload, options) {
			const response = await httpClient.post<OrganizationDto, CreateOrganizationRequest>(
				'/api/organizations',
				payload,
				options
			);
			return {
				data: mapOrganizationDto(response.data),
				correlationId: response.correlationId
			};
		}
	};
}

export function createOrganizationMembersClient(
	httpClient: HttpGetClient & HttpPostClient & HttpPatchClient & HttpDeleteClient
): OrganizationMembersClient {
	return {
		async listMembers(options) {
			const response = await httpClient.get<OrganizationMemberDto[]>(
				'/api/organizations/current/members',
				options
			);
			const items = Array.isArray(response.data) ? response.data : [];
			return {
				data: items.map(mapOrganizationMemberDto),
				correlationId: response.correlationId
			};
		},
		async inviteMember(payload, options) {
			const response = await httpClient.post<OrganizationMemberDto, InviteMemberRequest>(
				'/api/organizations/current/members',
				payload,
				options
			);
			return {
				data: mapOrganizationMemberDto(response.data),
				correlationId: response.correlationId
			};
		},
		async updateMemberRole(userId, payload, options) {
			const encodedId = encodeURIComponent(userId);
			const response = await httpClient.patch<OrganizationMemberDto, UpdateMemberRoleRequest>(
				`/api/organizations/current/members/${encodedId}`,
				payload,
				options
			);
			return {
				data: mapOrganizationMemberDto(response.data),
				correlationId: response.correlationId
			};
		},
		async removeMember(userId, options) {
			const encodedId = encodeURIComponent(userId);
			return httpClient.delete<void>(`/api/organizations/current/members/${encodedId}`, options);
		}
	};
}

export function createCreditLedgerClient(httpClient: HttpGetClient): CreditLedgerClient {
	return {
		async getWalletSummary(options) {
			const response = await httpClient.get<WalletSummaryDto>(
				'/api/organizations/current/wallet',
				options
			);
			const rawBalance = response.data?.saldo ?? response.data?.credit_balance ?? 0;
			return {
				data: {
					organizationId: response.data?.organization_id ?? null,
					balance: Number.isFinite(rawBalance) ? Math.max(0, Math.floor(rawBalance)) : 0
				},
				correlationId: response.correlationId
			};
		},
		async listLedgerEntries(options) {
			const response = await httpClient.get<CreditLedgerEntryDto[]>(
				'/api/organizations/current/ledger',
				options
			);
			const items = Array.isArray(response.data) ? response.data : [];
			return {
				data: items.map(mapCreditLedgerEntryDto),
				correlationId: response.correlationId
			};
		}
	};
}

const coreServiceBaseUrl =
	(import.meta as ImportMeta & { env?: Record<string, string | undefined> }).env
		?.VITE_CORE_SERVICE_URL ?? '';

export const organizationHttpClient = createHttpClient({
	baseUrl: coreServiceBaseUrl,
	getAuthToken: () => authSession.getAuthToken(),
	onUnauthorized: () => authSession.clearSession()
});

export const organizationCreatorClient: OrganizationCreatorClient =
	createOrganizationCreatorClient(organizationHttpClient);

export const organizationMembersClient: OrganizationMembersClient =
	createOrganizationMembersClient(organizationHttpClient);

export const creditLedgerClient: CreditLedgerClient =
	createCreditLedgerClient(organizationHttpClient);
