import { describe, expect, it, vi } from 'vitest';
import { ApiError, CORRELATION_ID_HEADER, createHttpClient } from './httpClient.ts';

describe('createHttpClient (ISP transport verbs, headers, errors, blobs)', () => {
	it('sends PATCH and DELETE requests with X-Correlation-ID and Authorization', async () => {
		const fetchFn = vi
			.fn<typeof fetch>()
			.mockResolvedValueOnce(
				new Response(JSON.stringify({ ok: true }), {
					status: 200,
					headers: {
						'content-type': 'application/json',
						[CORRELATION_ID_HEADER]: 'corr-patch'
					}
				})
			)
			.mockResolvedValueOnce(
				new Response(null, {
					status: 204,
					headers: {
						[CORRELATION_ID_HEADER]: 'corr-del'
					}
				})
			);

		const client = createHttpClient({
			baseUrl: 'http://localhost:3001/',
			getAuthToken: () => 'tok-123',
			generateCorrelationId: () => 'corr-default',
			fetchFn
		});

		const patched = await client.patch<{ ok: boolean }>(
			'/api/items/1',
			{ name: 'A' },
			{
				correlationId: 'corr-patch'
			}
		);
		expect(patched.data).toEqual({ ok: true });
		expect(patched.correlationId).toBe('corr-patch');
		expect(fetchFn.mock.calls[0][0]).toBe('http://localhost:3001/api/items/1');
		expect(fetchFn.mock.calls[0][1]?.method).toBe('PATCH');
		expect(fetchFn.mock.calls[0][1]?.headers).toMatchObject({
			Authorization: 'Bearer tok-123',
			'Content-Type': 'application/json',
			[CORRELATION_ID_HEADER]: 'corr-patch'
		});

		const deleted = await client.delete('/api/items/1', { correlationId: 'corr-del' });
		expect(deleted.data).toBeNull();
		expect(deleted.correlationId).toBe('corr-del');
		expect(fetchFn.mock.calls[1][1]?.method).toBe('DELETE');
	});

	it('extracts Pydantic 422 detail arrays and falls back for non-JSON errors', async () => {
		const fetchFn = vi
			.fn<typeof fetch>()
			.mockResolvedValueOnce(
				new Response(
					JSON.stringify({ detail: [{ msg: 'URL inválida', loc: ['body', 'url_alvo'] }] }),
					{
						status: 422,
						headers: { 'content-type': 'application/json' }
					}
				)
			)
			.mockResolvedValueOnce(new Response('Bad Gateway', { status: 502 }));

		const client = createHttpClient({
			generateCorrelationId: () => 'corr-err',
			fetchFn
		});

		await expect(client.post('/api/test', {})).rejects.toEqual(
			expect.objectContaining<Partial<ApiError>>({
				status: 422,
				message: 'URL inválida',
				correlationId: 'corr-err'
			})
		);

		await expect(client.get('/api/test')).rejects.toEqual(
			expect.objectContaining<Partial<ApiError>>({
				status: 502,
				message: 'Erro na requisição (HTTP 502).',
				correlationId: 'corr-err'
			})
		);
	});

	it('sanitizes Content-Disposition filenames and triggers onUnauthorized on 401 blob responses', async () => {
		const onUnauthorized = vi.fn();
		const fetchFn = vi
			.fn<typeof fetch>()
			.mockResolvedValueOnce(
				new Response(new Blob(['pdf'], { type: 'application/pdf' }), {
					status: 200,
					headers: {
						'content-type': 'application/pdf',
						'content-disposition': "attachment; filename*=UTF-8''..%2F..%2Frelatorio%20final.pdf"
					}
				})
			)
			.mockResolvedValueOnce(
				new Response(JSON.stringify({ detail: 'Token expirado.' }), {
					status: 401,
					headers: { 'content-type': 'application/json' }
				})
			);

		const client = createHttpClient({
			getAuthToken: () => 'tok-123',
			onUnauthorized,
			generateCorrelationId: () => 'corr-blob',
			fetchFn
		});

		const blobRes = await client.getBlob('/api/records/1/report');
		expect(blobRes.data.filename).toBe('relatorio final.pdf');
		expect(blobRes.data.contentType).toBe('application/pdf');

		await expect(client.getBlob('/api/records/1/zip')).rejects.toThrow('Token expirado.');
		expect(onUnauthorized).toHaveBeenCalledTimes(1);
	});
});
