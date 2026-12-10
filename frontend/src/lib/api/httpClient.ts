import { sanitizeDownloadFilename } from '../security/urlSanitizer.ts';

export const CORRELATION_ID_HEADER = 'X-Correlation-ID';

export interface HttpClientConfig {
	baseUrl?: string;
	getAuthToken?: () => string | null;
	onUnauthorized?: (error: ApiError) => void;
	generateCorrelationId?: () => string;
	fetchFn?: typeof fetch;
}

export interface RequestOptions {
	correlationId?: string;
	headers?: Record<string, string>;
	signal?: AbortSignal;
}

export interface ApiResponse<T> {
	data: T;
	correlationId: string;
}

export interface BlobPayload {
	blob: Blob;
	filename: string | null;
	contentType: string;
}

/**
 * Interface Segregation Principle (ISP):
 * Segregated read-only HTTP transport contract for clients that only perform GET requests.
 */
export interface HttpGetClient {
	get<TResponse>(path: string, options?: RequestOptions): Promise<ApiResponse<TResponse>>;
}

/**
 * Interface Segregation Principle (ISP):
 * Segregated write HTTP transport contract for clients that only perform POST requests.
 */
export interface HttpPostClient {
	post<TResponse, TBody = unknown>(
		path: string,
		body: TBody,
		options?: RequestOptions
	): Promise<ApiResponse<TResponse>>;
}

/**
 * Interface Segregation Principle (ISP):
 * Segregated partial-update HTTP transport contract for clients that perform PATCH requests.
 */
export interface HttpPatchClient {
	patch<TResponse, TBody = unknown>(
		path: string,
		body: TBody,
		options?: RequestOptions
	): Promise<ApiResponse<TResponse>>;
}

/**
 * Interface Segregation Principle (ISP):
 * Segregated removal HTTP transport contract for clients that perform DELETE requests.
 */
export interface HttpDeleteClient {
	delete<TResponse = void>(path: string, options?: RequestOptions): Promise<ApiResponse<TResponse>>;
}

/**
 * Interface Segregation Principle (ISP):
 * Segregated binary download HTTP transport contract (e.g., PDF reports and ZIP packages).
 */
export interface HttpBlobClient {
	getBlob(path: string, options?: RequestOptions): Promise<ApiResponse<BlobPayload>>;
}

export interface HttpClient
	extends HttpGetClient, HttpPostClient, HttpPatchClient, HttpDeleteClient, HttpBlobClient {}

export class ApiError extends Error {
	readonly status: number;
	readonly correlationId: string;

	constructor(message: string, status: number, correlationId: string) {
		super(message);
		this.name = 'ApiError';
		this.status = status;
		this.correlationId = correlationId;
	}
}

function defaultCorrelationId(): string {
	if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
		return crypto.randomUUID();
	}
	return `${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

function extractErrorMessage(payload: unknown, fallbackStatus: number): string {
	if (payload && typeof payload === 'object') {
		const record = payload as Record<string, unknown>;
		if (typeof record.detail === 'string' && record.detail.trim()) {
			return record.detail;
		}
		if (Array.isArray(record.detail) && record.detail.length > 0) {
			const first = record.detail[0] as Record<string, unknown> | undefined;
			if (first && typeof first.msg === 'string') {
				return first.msg;
			}
		}
		if (typeof record.message === 'string' && record.message.trim()) {
			return record.message;
		}
	}
	return `Erro na requisição (HTTP ${fallbackStatus}).`;
}

function extractFilenameFromDisposition(header: string | null): string | null {
	if (!header) return null;
	const utf8Match = /filename\*=UTF-8''([^;]+)/i.exec(header);
	if (utf8Match?.[1]) {
		try {
			return sanitizeDownloadFilename(decodeURIComponent(utf8Match[1].trim()));
		} catch {
			return sanitizeDownloadFilename(utf8Match[1].trim());
		}
	}
	const basicMatch = /filename="?([^";]+)"?/i.exec(header);
	return sanitizeDownloadFilename(basicMatch?.[1]?.trim() ?? null);
}

export function createHttpClient(config: HttpClientConfig = {}): HttpClient {
	const baseUrl = (config.baseUrl ?? '').replace(/\/+$/, '');
	const generateCorrelationId = config.generateCorrelationId ?? defaultCorrelationId;
	const fetchFn = config.fetchFn ?? fetch;

	function buildHeaders(
		options: RequestOptions,
		hasBody: boolean
	): {
		headers: Record<string, string>;
		correlationId: string;
	} {
		const correlationId = options.correlationId ?? generateCorrelationId();
		const headers: Record<string, string> = {
			[CORRELATION_ID_HEADER]: correlationId,
			...options.headers
		};

		if (hasBody) {
			headers['Content-Type'] = headers['Content-Type'] ?? 'application/json';
		}

		const token = config.getAuthToken?.();
		if (token) {
			headers.Authorization = `Bearer ${token}`;
		}

		return { headers, correlationId };
	}

	async function handleErrorResponse(
		response: Response,
		responseCorrelationId: string
	): Promise<never> {
		let payload: unknown = null;
		const contentType = response.headers.get('content-type') ?? '';
		if (contentType.includes('application/json')) {
			payload = await response.json();
		}

		const apiError = new ApiError(
			extractErrorMessage(payload, response.status),
			response.status,
			responseCorrelationId
		);
		if (response.status === 401) {
			config.onUnauthorized?.(apiError);
		}
		throw apiError;
	}

	async function request<TResponse>(
		method: 'GET' | 'POST' | 'PATCH' | 'DELETE',
		path: string,
		options: RequestOptions = {},
		body?: unknown
	): Promise<ApiResponse<TResponse>> {
		const { headers, correlationId } = buildHeaders(options, body !== undefined);
		const url = `${baseUrl}${path.startsWith('/') ? path : `/${path}`}`;
		const response = await fetchFn(url, {
			method,
			headers,
			body: body !== undefined ? JSON.stringify(body) : undefined,
			signal: options.signal
		});

		const responseCorrelationId = response.headers.get(CORRELATION_ID_HEADER) ?? correlationId;

		if (!response.ok) {
			return handleErrorResponse(response, responseCorrelationId);
		}

		let payload: unknown = null;
		const contentType = response.headers.get('content-type') ?? '';
		if (contentType.includes('application/json')) {
			payload = await response.json();
		}

		return {
			data: payload as TResponse,
			correlationId: responseCorrelationId
		};
	}

	return {
		get<TResponse>(path: string, options: RequestOptions = {}): Promise<ApiResponse<TResponse>> {
			return request<TResponse>('GET', path, options);
		},
		post<TResponse, TBody = unknown>(
			path: string,
			body: TBody,
			options: RequestOptions = {}
		): Promise<ApiResponse<TResponse>> {
			return request<TResponse>('POST', path, options, body);
		},
		patch<TResponse, TBody = unknown>(
			path: string,
			body: TBody,
			options: RequestOptions = {}
		): Promise<ApiResponse<TResponse>> {
			return request<TResponse>('PATCH', path, options, body);
		},
		delete<TResponse = void>(
			path: string,
			options: RequestOptions = {}
		): Promise<ApiResponse<TResponse>> {
			return request<TResponse>('DELETE', path, options);
		},
		async getBlob(path: string, options: RequestOptions = {}): Promise<ApiResponse<BlobPayload>> {
			const { headers, correlationId } = buildHeaders(options, false);
			const url = `${baseUrl}${path.startsWith('/') ? path : `/${path}`}`;
			const response = await fetchFn(url, {
				method: 'GET',
				headers,
				signal: options.signal
			});

			const responseCorrelationId = response.headers.get(CORRELATION_ID_HEADER) ?? correlationId;

			if (!response.ok) {
				return handleErrorResponse(response, responseCorrelationId);
			}

			const blob = await response.blob();
			const contentType =
				response.headers.get('content-type') ?? blob.type ?? 'application/octet-stream';
			const filename = extractFilenameFromDisposition(response.headers.get('content-disposition'));

			return {
				data: { blob, filename, contentType },
				correlationId: responseCorrelationId
			};
		}
	};
}
