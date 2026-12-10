import { describe, expect, it, vi } from 'vitest';
import { createCaptureSessionClient } from './captureClient.ts';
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

describe('captureClient (ISP: CaptureSessionClient)', () => {
	it('starts capture, takes screenshot, and finishes recording with correlation ID', async () => {
		const fetchFn = vi
			.fn<typeof fetch>()
			.mockResolvedValueOnce(
				jsonResponse(
					{
						record_id: 'VRD-2026-0105',
						titulo: 'Oferta Notebook',
						url_alvo: 'https://loja.orbita.example',
						status: 'INICIADO',
						started_at: '2026-10-22T13:14:00Z',
						reserved_credits: 1,
						credit_balance: 11
					},
					{
						headers: {
							'content-type': 'application/json',
							[CORRELATION_ID_HEADER]: 'corr-cap-1'
						}
					}
				)
			)
			.mockResolvedValueOnce(
				jsonResponse({
					artifact_id: 'art-1',
					record_id: 'VRD-2026-0105',
					filename: 'captura_01.png',
					sha256: 'abc123sha',
					captured_at: '2026-10-22T13:16:12Z',
					preview_url: 'https://minio.local/captura_01.png'
				})
			)
			.mockResolvedValueOnce(
				jsonResponse({
					record_id: 'VRD-2026-0105',
					status: 'PROCESSANDO',
					video_sha256: 'vid999sha'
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
		expect(fetchFn.mock.calls[0][0]).toBe('http://localhost:3003/api/captures/start');
		expect(started.data.recordId).toBe('VRD-2026-0105');
		expect(started.data.creditBalance).toBe(11);

		const shot = await client.captureScreenshot('VRD-2026-0105');
		expect(fetchFn.mock.calls[1][0]).toBe(
			'http://localhost:3003/api/captures/VRD-2026-0105/screenshot'
		);
		expect(shot.data.sha256).toBe('abc123sha');

		const finished = await client.finishCapture('VRD-2026-0105');
		expect(fetchFn.mock.calls[2][0]).toBe(
			'http://localhost:3003/api/captures/VRD-2026-0105/finish'
		);
		expect(finished.data.status).toBe('PROCESSANDO');
		expect(finished.data.videoSha256).toBe('vid999sha');
	});
});
