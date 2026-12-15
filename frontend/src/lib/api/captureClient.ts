import { authSession } from '../auth/session.svelte.ts';
import {
	createHttpClient,
	type ApiResponse,
	type BlobPayload,
	type HttpBlobClient,
	type HttpPostClient,
	type RequestOptions
} from './httpClient.ts';

export interface StartCaptureRequest {
	titulo: string;
	url_alvo: string;
}

export interface StartCaptureResponseDto {
	record_id: string;
	titulo?: string;
	url_alvo?: string;
	status: string;
	correlation_id?: string;
	started_at?: string;
	data_hora_inicio?: string;
	reserved_credits?: number;
	credit_balance?: number | null;
}

export interface CaptureSession {
	recordId: string;
	title: string;
	targetUrl: string;
	status: string;
	startedAt: string;
	reservedCredits: number;
	creditBalance: number | null;
}

export interface ScreenshotCaptureResponseDto {
	artifact_id?: string;
	record_id: string;
	artifact?: string;
	filename?: string;
	sha256_hash?: string;
	sha256?: string;
	captured_at?: string;
	preview_url?: string | null;
	message?: string;
}

export interface ScreenshotCaptureResult {
	artifactId: string | null;
	recordId: string;
	filename: string | null;
	sha256: string;
	capturedAt: string;
	previewUrl: string | null;
	message: string;
}

export interface FinishCaptureResponseDto {
	record_id: string;
	status: string;
	sha256_hash?: string | null;
	video_sha256?: string | null;
	finished_at?: string;
	message?: string;
}

export interface FinishCaptureResult {
	recordId: string;
	status: string;
	videoSha256: string | null;
	finishedAt: string;
	message: string;
}

/**
 * Interface Segregation Principle (ISP):
 * Segregated client contract for capture-engine (port 3003 — REQ 08, 09, 11a).
 * Only the Capture Studio screen depends on this contract.
 */
export interface CaptureSessionClient {
	startCapture(
		payload: StartCaptureRequest,
		options?: RequestOptions
	): Promise<ApiResponse<CaptureSession>>;
	captureScreenshot(
		recordId: string,
		options?: RequestOptions
	): Promise<ApiResponse<ScreenshotCaptureResult>>;
	finishCapture(
		recordId: string,
		options?: RequestOptions
	): Promise<ApiResponse<FinishCaptureResult>>;
}

export function createCaptureSessionClient(httpClient: HttpPostClient): CaptureSessionClient {
	return {
		async startCapture(payload, options) {
			const response = await httpClient.post<StartCaptureResponseDto, StartCaptureRequest>(
				'/api/capture/start',
				payload,
				options
			);
			const dto = response.data;
			return {
				data: {
					recordId: String(dto.record_id),
					title: dto.titulo ?? payload.titulo,
					targetUrl: dto.url_alvo ?? payload.url_alvo,
					status: dto.status,
					startedAt: dto.started_at ?? dto.data_hora_inicio ?? new Date().toISOString(),
					reservedCredits:
						typeof dto.reserved_credits === 'number' && Number.isFinite(dto.reserved_credits)
							? dto.reserved_credits
							: 1,
					creditBalance:
						typeof dto.credit_balance === 'number' && Number.isFinite(dto.credit_balance)
							? Math.max(0, Math.floor(dto.credit_balance))
							: null
				},
				correlationId: response.correlationId
			};
		},
		async captureScreenshot(recordId, options) {
			const encodedId = encodeURIComponent(recordId);
			const response = await httpClient.post<ScreenshotCaptureResponseDto, Record<string, never>>(
				`/api/capture/${encodedId}/screenshot`,
				{},
				options
			);
			const dto = response.data;
			return {
				data: {
					artifactId: dto.artifact_id ?? null,
					recordId: String(dto.record_id ?? recordId),
					filename: dto.artifact ?? dto.filename ?? null,
					sha256: dto.sha256_hash ?? dto.sha256 ?? '',
					capturedAt: dto.captured_at ?? new Date().toISOString(),
					previewUrl: dto.preview_url ?? null,
					message:
						dto.message ??
						'Captura concluída com sucesso! Um e-mail de confirmação foi enviado para sua conta.'
				},
				correlationId: response.correlationId
			};
		},
		async finishCapture(recordId, options) {
			const encodedId = encodeURIComponent(recordId);
			const response = await httpClient.post<FinishCaptureResponseDto, Record<string, never>>(
				`/api/capture/${encodedId}/finish-video`,
				{},
				options
			);
			const dto = response.data;
			return {
				data: {
					recordId: String(dto.record_id ?? recordId),
					status: dto.status ?? 'PROCESSANDO',
					videoSha256: dto.sha256_hash ?? dto.video_sha256 ?? null,
					finishedAt: dto.finished_at ?? new Date().toISOString(),
					message: dto.message ?? 'Gravação finalizada e enviada para processamento forense.'
				},
				correlationId: response.correlationId
			};
		}
	};
}

export type CaptureInteractAction =
	| 'click'
	| 'scroll'
	| 'type'
	| 'press'
	| 'navigate'
	| 'back'
	| 'forward'
	| 'reload';

export interface CaptureInteractRequest {
	action: CaptureInteractAction;
	x?: number;
	y?: number;
	delta_y?: number;
	text?: string;
	key?: string;
	url?: string;
}

export interface CaptureInteractResponseDto {
	record_id: string;
	current_url: string;
}

export interface CaptureInteractResult {
	recordId: string;
	currentUrl: string;
}

/**
 * Interface Segregation Principle (ISP):
 * Narrow contract for live headless browser viewport preview and remote interaction.
 */
export interface CaptureViewportClient {
	getPreviewFrame(recordId: string, options?: RequestOptions): Promise<ApiResponse<BlobPayload>>;
	interact(
		recordId: string,
		payload: CaptureInteractRequest,
		options?: RequestOptions
	): Promise<ApiResponse<CaptureInteractResult>>;
	getStreamWebSocketUrl(recordId: string): string | null;
}

export function buildCaptureWebSocketUrl(
	baseUrl: string,
	recordId: string,
	token: string | null
): string | null {
	if (!token) return null;
	const encodedId = encodeURIComponent(recordId);
	const encodedToken = encodeURIComponent(token);
	const trimmedBase = baseUrl.trim().replace(/\/+$/, '');
	if (trimmedBase.startsWith('https://')) {
		return `wss://${trimmedBase.slice('https://'.length)}/api/capture/${encodedId}/ws?token=${encodedToken}`;
	}
	if (trimmedBase.startsWith('http://')) {
		return `ws://${trimmedBase.slice('http://'.length)}/api/capture/${encodedId}/ws?token=${encodedToken}`;
	}
	if (typeof window !== 'undefined' && window.location) {
		const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
		return `${protocol}//${window.location.host}/api/capture/${encodedId}/ws?token=${encodedToken}`;
	}
	return null;
}

export function createCaptureViewportClient(
	httpClient: HttpBlobClient & HttpPostClient,
	wsBaseUrl = '',
	getToken: () => string | null = () => null
): CaptureViewportClient {
	return {
		async getPreviewFrame(recordId, options) {
			const encodedId = encodeURIComponent(recordId);
			return httpClient.getBlob(`/api/capture/${encodedId}/preview`, options);
		},
		async interact(recordId, payload, options) {
			const encodedId = encodeURIComponent(recordId);
			const response = await httpClient.post<CaptureInteractResponseDto, CaptureInteractRequest>(
				`/api/capture/${encodedId}/interact`,
				payload,
				options
			);
			return {
				data: {
					recordId: String(response.data.record_id ?? recordId),
					currentUrl: String(response.data.current_url ?? '')
				},
				correlationId: response.correlationId
			};
		},
		getStreamWebSocketUrl(recordId) {
			return buildCaptureWebSocketUrl(wsBaseUrl, recordId, getToken());
		}
	};
}

const captureServiceBaseUrl =
	(import.meta as ImportMeta & { env?: Record<string, string | undefined> }).env
		?.VITE_CAPTURE_SERVICE_URL ?? '';

export const captureHttpClient = createHttpClient({
	baseUrl: captureServiceBaseUrl,
	getAuthToken: () => authSession.getAuthToken(),
	onUnauthorized: () => authSession.clearSession()
});

export const captureSessionClient: CaptureSessionClient =
	createCaptureSessionClient(captureHttpClient);

export const captureViewportClient: CaptureViewportClient = createCaptureViewportClient(
	captureHttpClient,
	captureServiceBaseUrl,
	() => authSession.getAuthToken()
);
