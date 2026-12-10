export type UserRole = 'ADVOGADO' | 'USUARIO_COMUM' | (string & {});

export type OrgRole = 'ORG_ADMIN' | 'RECORDER' | 'VIEWER';

export type TenantMode = 'SHARED_POOL' | 'DEDICATED_SILO';

export interface AuthenticatedUser {
	id: string;
	nome: string | null;
	email: string | null;
	role: UserRole;
	oab: string | null;
	org_id?: string | null;
	org_name?: string | null;
	org_role?: OrgRole;
	tenant_mode?: TenantMode;
	credit_balance?: number | null;
}

export interface OrganizationContextUpdate {
	org_id?: string | null;
	org_name?: string | null;
	org_role?: OrgRole;
	tenant_mode?: TenantMode;
}

/**
 * Interface Segregation Principle (ISP):
 * Narrow contract for HTTP clients that only need to read the active bearer token.
 */
export interface TokenProvider {
	getAuthToken(): string | null;
}

/**
 * Interface Segregation Principle (ISP):
 * Read-only session contract for UI components (e.g. header, sidebar RBAC, route guards).
 */
export interface AuthSessionReader {
	readonly token: string | null;
	readonly user: AuthenticatedUser | null;
	readonly isAuthenticated: boolean;
	readonly orgId: string | null;
	readonly orgName: string | null;
	readonly orgRole: OrgRole;
	readonly tenantMode: TenantMode;
	readonly creditBalance: number;
	readonly billingGatewayEnabled: boolean;
}

/**
 * Interface Segregation Principle (ISP):
 * Narrow write contract for components that only refresh the shared wallet credit balance
 * (e.g., after PIX confirmation or capture reservation).
 */
export interface WalletBalanceWriter {
	setCreditBalance(balance: number): void;
}

/**
 * Interface Segregation Principle (ISP):
 * Write-only session contract for login, logout, organization switch, and 401 invalidation handlers.
 */
export interface AuthSessionWriter extends WalletBalanceWriter {
	setSession(token: string, user?: AuthenticatedUser | null): void;
	updateOrganizationContext(context: OrganizationContextUpdate): void;
	clearSession(): void;
}

export interface AuthSessionStore extends TokenProvider, AuthSessionReader, AuthSessionWriter {}

export interface KeyValueStorage {
	getItem(key: string): string | null;
	setItem(key: string, value: string): void;
	removeItem(key: string): void;
}

export const AUTH_TOKEN_STORAGE_KEY = 'veridt.auth.token';
export const AUTH_USER_STORAGE_KEY = 'veridt.auth.user';

interface JwtPayload {
	sub?: unknown;
	nome?: unknown;
	email?: unknown;
	role?: unknown;
	oab?: unknown;
	org_id?: unknown;
	org_name?: unknown;
	org_role?: unknown;
	tenant_mode?: unknown;
	credit_balance?: unknown;
	exp?: unknown;
}

export function normalizeOrgRole(value: unknown): OrgRole {
	if (value === 'ORG_ADMIN' || value === 'RECORDER' || value === 'VIEWER') {
		return value;
	}
	return 'ORG_ADMIN';
}

export function normalizeTenantMode(value: unknown): TenantMode {
	if (value === 'DEDICATED_SILO') {
		return 'DEDICATED_SILO';
	}
	return 'SHARED_POOL';
}

export function isBillingGatewayEnabled(envValue?: string): boolean {
	if (envValue === undefined) {
		const raw = (import.meta as ImportMeta & { env?: Record<string, string | undefined> }).env
			?.VITE_BILLING_GATEWAY_ENABLED;
		if (raw === undefined) return true;
		return raw.trim().toLowerCase() !== 'false';
	}
	return envValue.trim().toLowerCase() !== 'false';
}

export function canAccessCapture(role: OrgRole): boolean {
	return role === 'ORG_ADMIN' || role === 'RECORDER';
}

export function canAccessBilling(role: OrgRole, billingGatewayEnabled: boolean = true): boolean {
	return role === 'ORG_ADMIN' && billingGatewayEnabled;
}

export function canAccessOrganization(role: OrgRole): boolean {
	return role === 'ORG_ADMIN';
}

export function formatOrgRoleLabel(role: OrgRole): string {
	switch (role) {
		case 'ORG_ADMIN':
			return 'Administrador';
		case 'RECORDER':
			return 'Operador';
		case 'VIEWER':
			return 'Visualizador';
	}
}

export function formatTenantModeLabel(mode: TenantMode): string {
	return mode === 'DEDICATED_SILO' ? 'Silo Dedicado' : 'Pool Compartilhado';
}

function normalizeCreditBalance(value: unknown): number | null {
	if (typeof value === 'number' && Number.isFinite(value) && value >= 0) {
		return Math.floor(value);
	}
	return null;
}

function decodeBase64Url(segment: string): string | null {
	try {
		const normalized = segment.replace(/-/g, '+').replace(/_/g, '/');
		const padded = normalized.padEnd(Math.ceil(normalized.length / 4) * 4, '=');

		if (typeof atob === 'function') {
			const binary = atob(padded);
			const bytes = Uint8Array.from(binary, (char) => char.charCodeAt(0));
			return new TextDecoder().decode(bytes);
		}

		if (typeof Buffer !== 'undefined') {
			return Buffer.from(padded, 'base64').toString('utf-8');
		}

		return null;
	} catch {
		return null;
	}
}

export function isTokenExpired(token: string, nowMs: number = Date.now()): boolean {
	const parts = token.split('.');
	if (parts.length !== 3) return false;

	const decoded = decodeBase64Url(parts[1]);
	if (!decoded) return false;

	try {
		const payload = JSON.parse(decoded) as JwtPayload;
		if (typeof payload.exp === 'number') {
			return payload.exp * 1000 <= nowMs;
		}
		return false;
	} catch {
		return false;
	}
}

export function decodeJwtUser(token: string, nowMs: number = Date.now()): AuthenticatedUser | null {
	const parts = token.split('.');
	if (parts.length !== 3) return null;

	const decoded = decodeBase64Url(parts[1]);
	if (!decoded) return null;

	try {
		const payload = JSON.parse(decoded) as JwtPayload;
		if (typeof payload.exp === 'number' && payload.exp * 1000 <= nowMs) {
			return null;
		}
		if (typeof payload.sub !== 'string' || !payload.sub.trim()) {
			return null;
		}
		if (typeof payload.role !== 'string' || !payload.role.trim()) {
			return null;
		}

		const user: AuthenticatedUser = {
			id: payload.sub,
			nome: typeof payload.nome === 'string' && payload.nome.trim() ? payload.nome.trim() : null,
			email:
				typeof payload.email === 'string' && payload.email.trim() ? payload.email.trim() : null,
			role: payload.role,
			oab: typeof payload.oab === 'string' && payload.oab.trim() ? payload.oab.trim() : null
		};

		if (typeof payload.org_id === 'string' && payload.org_id.trim()) {
			user.org_id = payload.org_id.trim();
		}
		if (typeof payload.org_name === 'string' && payload.org_name.trim()) {
			user.org_name = payload.org_name.trim();
		}
		if (payload.org_role !== undefined) {
			user.org_role = normalizeOrgRole(payload.org_role);
		}
		if (payload.tenant_mode !== undefined) {
			user.tenant_mode = normalizeTenantMode(payload.tenant_mode);
		}
		const creditBalance = normalizeCreditBalance(payload.credit_balance);
		if (creditBalance !== null) {
			user.credit_balance = creditBalance;
		}

		return user;
	} catch {
		return null;
	}
}

const IGNORED_NAME_PREFIXES = ['dr.', 'dra.', 'dr', 'dra', 'sr.', 'sra.'];

export function formatUserInitials(name: string | null | undefined, email?: string | null): string {
	const source = (name ?? '').trim();
	if (source) {
		const words = source
			.split(/\s+/)
			.filter((word) => word && !IGNORED_NAME_PREFIXES.includes(word.toLowerCase()));
		const usable = words.length > 0 ? words : source.split(/\s+/).filter(Boolean);
		if (usable.length === 1) {
			return usable[0].slice(0, 2).toUpperCase();
		}
		return `${usable[0][0]}${usable[usable.length - 1][0]}`.toUpperCase();
	}

	const fallbackEmail = (email ?? '').trim();
	if (fallbackEmail) {
		return fallbackEmail.slice(0, 2).toUpperCase();
	}

	return 'US';
}

export function formatUserDisplayLabel(user: AuthenticatedUser | null): string {
	if (!user) return 'Usuário';
	const name = user.nome || user.email || 'Usuário';
	if (user.role === 'ADVOGADO' && user.oab) {
		return `${name} - OAB ${user.oab}`;
	}
	return name;
}

function getBrowserStorage(): KeyValueStorage | null {
	if (typeof window === 'undefined') return null;
	try {
		return window.localStorage;
	} catch {
		return null;
	}
}

function readStoredUser(storage: KeyValueStorage | null): AuthenticatedUser | null {
	if (!storage) return null;
	const raw = storage.getItem(AUTH_USER_STORAGE_KEY);
	if (!raw) return null;
	try {
		const parsed = JSON.parse(raw) as Partial<AuthenticatedUser>;
		if (typeof parsed.id === 'string' && typeof parsed.role === 'string') {
			const user: AuthenticatedUser = {
				id: parsed.id,
				nome: typeof parsed.nome === 'string' ? parsed.nome : null,
				email: typeof parsed.email === 'string' ? parsed.email : null,
				role: parsed.role,
				oab: typeof parsed.oab === 'string' ? parsed.oab : null
			};
			if (typeof parsed.org_id === 'string') {
				user.org_id = parsed.org_id;
			}
			if (typeof parsed.org_name === 'string') {
				user.org_name = parsed.org_name;
			}
			if (parsed.org_role !== undefined) {
				user.org_role = normalizeOrgRole(parsed.org_role);
			}
			if (parsed.tenant_mode !== undefined) {
				user.tenant_mode = normalizeTenantMode(parsed.tenant_mode);
			}
			const balance = normalizeCreditBalance(parsed.credit_balance);
			if (balance !== null) {
				user.credit_balance = balance;
			}
			return user;
		}
		return null;
	} catch {
		return null;
	}
}

function mergeUserWithTokenClaims(
	explicitUser: AuthenticatedUser | null | undefined,
	tokenUser: AuthenticatedUser | null
): AuthenticatedUser | null {
	if (!explicitUser) return tokenUser;
	if (!tokenUser) return explicitUser;

	return {
		...tokenUser,
		...explicitUser,
		org_id: explicitUser.org_id ?? tokenUser.org_id,
		org_name: explicitUser.org_name ?? tokenUser.org_name,
		org_role: explicitUser.org_role ?? tokenUser.org_role,
		tenant_mode: explicitUser.tenant_mode ?? tokenUser.tenant_mode,
		credit_balance: explicitUser.credit_balance ?? tokenUser.credit_balance
	};
}

export interface AuthSessionStoreConfig {
	storage?: KeyValueStorage | null;
	now?: () => number;
	billingGatewayEnabled?: boolean;
}

export function createAuthSessionStore(config: AuthSessionStoreConfig = {}): AuthSessionStore {
	const storage = config.storage !== undefined ? config.storage : getBrowserStorage();
	const now = config.now ?? (() => Date.now());
	const billingEnabled = config.billingGatewayEnabled ?? isBillingGatewayEnabled();

	let initialToken: string | null = null;
	let initialUser: AuthenticatedUser | null = null;

	const storedToken = storage?.getItem(AUTH_TOKEN_STORAGE_KEY)?.trim() ?? null;
	if (storedToken) {
		if (isTokenExpired(storedToken, now())) {
			storage?.removeItem(AUTH_TOKEN_STORAGE_KEY);
			storage?.removeItem(AUTH_USER_STORAGE_KEY);
		} else {
			initialToken = storedToken;
			initialUser = mergeUserWithTokenClaims(
				readStoredUser(storage),
				decodeJwtUser(storedToken, now())
			);
		}
	}

	let token = $state<string | null>(initialToken);
	let user = $state<AuthenticatedUser | null>(initialUser);

	function persistUser(nextUser: AuthenticatedUser | null) {
		if (nextUser) {
			storage?.setItem(AUTH_USER_STORAGE_KEY, JSON.stringify(nextUser));
		} else {
			storage?.removeItem(AUTH_USER_STORAGE_KEY);
		}
	}

	return {
		get token() {
			return token;
		},
		get user() {
			return user;
		},
		get isAuthenticated() {
			return token !== null;
		},
		get orgId() {
			return user?.org_id ?? null;
		},
		get orgName() {
			return user?.org_name ?? null;
		},
		get orgRole() {
			return normalizeOrgRole(user?.org_role);
		},
		get tenantMode() {
			return normalizeTenantMode(user?.tenant_mode);
		},
		get creditBalance() {
			return normalizeCreditBalance(user?.credit_balance) ?? 0;
		},
		get billingGatewayEnabled() {
			return billingEnabled;
		},
		getAuthToken() {
			if (token && isTokenExpired(token, now())) {
				token = null;
				user = null;
				storage?.removeItem(AUTH_TOKEN_STORAGE_KEY);
				storage?.removeItem(AUTH_USER_STORAGE_KEY);
				return null;
			}
			return token;
		},
		setSession(nextToken: string, nextUser?: AuthenticatedUser | null) {
			const trimmed = nextToken.trim();
			if (!trimmed || isTokenExpired(trimmed, now())) {
				this.clearSession();
				return;
			}

			const tokenUser = decodeJwtUser(trimmed, now());
			const resolvedUser = mergeUserWithTokenClaims(nextUser, tokenUser);
			token = trimmed;
			user = resolvedUser;

			storage?.setItem(AUTH_TOKEN_STORAGE_KEY, trimmed);
			persistUser(resolvedUser);
		},
		setCreditBalance(balance: number) {
			const normalized = normalizeCreditBalance(balance);
			if (normalized === null || !user) return;
			const updated: AuthenticatedUser = {
				...user,
				credit_balance: normalized
			};
			user = updated;
			persistUser(updated);
		},
		updateOrganizationContext(context: OrganizationContextUpdate) {
			if (!user) return;
			const updated: AuthenticatedUser = {
				...user,
				org_id: context.org_id !== undefined ? context.org_id : user.org_id,
				org_name: context.org_name !== undefined ? context.org_name : user.org_name,
				org_role:
					context.org_role !== undefined ? normalizeOrgRole(context.org_role) : user.org_role,
				tenant_mode:
					context.tenant_mode !== undefined
						? normalizeTenantMode(context.tenant_mode)
						: user.tenant_mode
			};
			user = updated;
			persistUser(updated);
		},
		clearSession() {
			token = null;
			user = null;
			storage?.removeItem(AUTH_TOKEN_STORAGE_KEY);
			storage?.removeItem(AUTH_USER_STORAGE_KEY);
		}
	};
}

export const authSession: AuthSessionStore = createAuthSessionStore();
