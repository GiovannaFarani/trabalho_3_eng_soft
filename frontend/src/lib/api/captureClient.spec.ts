import { describe, expect, it, vi } from 'vitest';
import { createCaptureSessionClient } from './captureClient.ts';
import { ApiError, CORRELATION_ID_HEADER, createHttpClient } from './httpClient.ts';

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

describe('captureClient (ISP: CaptureSessionClient)', () => {
	it('starts capture, takes screenshot, and finishes video against capture-engine contracts', async () => {
		const fetchFn = vi
			.fn<typeof fetch>()
			.mockResolvedValueOnce(
				jsonResponse(
					{
						record_id: 'VRD-2026-0105',
						status: 'INICIADO',
						correlation_id: 'corr-cap-1'
					},
					{
						status: 201,
						headers: {
							'content-type': 'application/json',
							[CORRELATION_ID_HEADER]: 'corr-cap-1'
						}
					}
				)
			)
			.mockResolvedValueOnce(
				jsonResponse({
					record_id: 'VRD-2026-0105',
					artifact: 'screenshot_VRD-2026-0105_1.png',
					sha256_hash: 'abc123sha'
				})
			)
			.mockResolvedValueOnce(
				jsonResponse({
					record_id: 'VRD-2026-0105',
					status: 'PROCESSANDO',
					sha256_hash: 'vid999sha'
				})
			);

		const httpClient = createHttpClient({
			baseUrl: 'http://localhost:3003',
			getAuthToken: () => 'jwt-recorder',
			generateCorrelationId: () => 'corr-cap-1',
			fetchFn
		});
		const client = createCaptureSessionClient(httpClient);

		const started = await client.startCapture({
			titulo: 'Oferta Notebook',
			url_alvo: 'https://loja.orbita.example'
		});
		expect(fetchFn.mock.calls[0][0]).toBe('http://localhost:3003/api/capture/start');
		expect(started.data.recordId).toBe('VRD-2026-0105');
		expect(started.data.title).toBe('Oferta Notebook');
		expect(started.data.targetUrl).toBe('https://loja.orbita.example');
		expect(started.data.status).toBe('INICIADO');

		const shot = await client.captureScreenshot('VRD-2026-0105');
		expect(fetchFn.mock.calls[1][0]).toBe(
			'http://localhost:3003/api/capture/VRD-2026-0105/screenshot'
		);
		expect(shot.data.filename).toBe('screenshot_VRD-2026-0105_1.png');
		expect(shot.data.sha256).toBe('abc123sha');

		const finished = await client.finishCapture('VRD-2026-0105');
		expect(fetchFn.mock.calls[2][0]).toBe(
			'http://localhost:3003/api/capture/VRD-2026-0105/finish-video'
		);
		expect(finished.data.status).toBe('PROCESSANDO');
		expect(finished.data.videoSha256).toBe('vid999sha');
	});

	it('propagates 402 insufficient balance and 403 RBAC errors from capture-engine', async () => {
		const fetchFn = vi
			.fn<typeof fetch>()
			.mockResolvedValueOnce(
				jsonResponse({ detail: 'Saldo insuficiente na carteira da organização.' }, { status: 402 })
			)
			.mockResolvedValueOnce(
				jsonResponse(
					{ detail: 'Apenas ORG_ADMIN ou RECORDER podem realizar capturas.' },
					{ status: 403 }
				)
			);

		const httpClient = createHttpClient({
			baseUrl: 'http://localhost:3003',
			generateCorrelationId: () => 'corr-cap-err',
			fetchFn
		});
		const client = createCaptureSessionClient(httpClient);

		await expect(
			client.startCapture({ titulo: 'Teste', url_alvo: 'https://exemplo.com' })
		).rejects.toEqual(
			expect.objectContaining<Partial<ApiError>>({
				status: 402,
				message: 'Saldo insuficiente na carteira da organização.'
			})
		);

		await expect(
			client.startCapture({ titulo: 'Teste', url_alvo: 'https://exemplo.com' })
		).rejects.toEqual(
			expect.objectContaining<Partial<ApiError>>({
				status: 403,
				message: 'Apenas ORG_ADMIN ou RECORDER podem realizar capturas.'
			})
		);
	});
});
