import { describe, expect, it, vi } from 'vitest';
import {
	createRecordDetailsClient,
	createRecordExportClient,
	createRecordsReaderClient,
	formatRecordTimestamp,
	splitDetailsSummary,
	type EvidenceRecordDto
} from './evidenceRecordsClient.ts';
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

describe('HttpGetClient & RecordsReaderClient (ISP)', () => {
	it('calls GET /api/records/ with X-Correlation-ID and Bearer token without Content-Type', async () => {
		const backendPayload: EvidenceRecordDto[] = [
			{
				id: 'VRD-2026-0104',
				titulo: 'Oferta anunciada • Notebook Aurora 14',
				url_alvo: 'https://loja.orbita.example/notebook-aurora-14',
				data_hora_inicio: '2026-10-22T09:32:10',
				data_hora_fim: '2026-10-22T09:35:24',
				detalhes_resumo: '1 vídeo • 4 imagens • 00:03:14 • 48.5 MB',
				status: 'CONCLUIDO'
			},
			{
				id: 'VRD-2026-0101',
				titulo: 'Anúncio • Imóvel residencial',
				url_alvo: 'https://imoveis.exemplo.com.br',
				data_hora_inicio: '2026-10-21T15:42:11',
				data_hora_fim: null,
				detalhes_resumo: 'URL indisponível • 1 crédito devolvido',
				status: 'FALHA'
			}
		];

		const fetchFn = vi.fn<typeof fetch>().mockResolvedValue(
			jsonResponse(backendPayload, {
				headers: {
					'content-type': 'application/json',
					[CORRELATION_ID_HEADER]: 'corr-rec-1'
				}
			})
		);

		const httpClient = createHttpClient({
			baseUrl: 'http://localhost:3002',
			getAuthToken: () => 'jwt-token-xyz',
			generateCorrelationId: () => 'corr-rec-1',
			fetchFn
		});
		const client = createRecordsReaderClient(httpClient);

		const result = await client.listRecords();

		expect(fetchFn).toHaveBeenCalledTimes(1);
		const [url, init] = fetchFn.mock.calls[0];
		expect(url).toBe('http://localhost:3002/api/records/');
		expect(init?.method).toBe('GET');
		expect(init?.body).toBeUndefined();
		expect(init?.headers).toMatchObject({
			Authorization: 'Bearer jwt-token-xyz',
			[CORRELATION_ID_HEADER]: 'corr-rec-1'
		});
		expect((init?.headers as Record<string, string>)['Content-Type']).toBeUndefined();

		expect(result.correlationId).toBe('corr-rec-1');
		expect(result.data).toEqual([
			{
				id: 'VRD-2026-0104',
				title: 'Oferta anunciada • Notebook Aurora 14',
				url: 'https://loja.orbita.example/notebook-aurora-14',
				startDate: '22/10/2026',
				startTime: '09:32:10',
				endDate: '22/10/2026',
				endTime: '09:35:24',
				detailsSummary: '1 vídeo • 4 imagens',
				detailsMeta: '00:03:14 • 48.5 MB',
				status: 'CONCLUIDO',
				createdByName: null
			},
			{
				id: 'VRD-2026-0101',
				title: 'Anúncio • Imóvel residencial',
				url: 'https://imoveis.exemplo.com.br',
				startDate: '21/10/2026',
				startTime: '15:42:11',
				endDate: null,
				endTime: null,
				detailsSummary: 'URL indisponível',
				detailsMeta: '1 crédito devolvido',
				status: 'FALHA - Crédito Estornado',
				createdByName: null
			}
		]);
	});

	it('maps 401 unauthorized response into ApiError', async () => {
		const fetchFn = vi.fn<typeof fetch>().mockResolvedValue(
			jsonResponse(
				{ detail: 'Autenticação necessária.' },
				{
					status: 401,
					headers: {
						'content-type': 'application/json',
						[CORRELATION_ID_HEADER]: 'corr-401'
					}
				}
			)
		);

		const httpClient = createHttpClient({
			generateCorrelationId: () => 'corr-401',
			fetchFn
		});
		const client = createRecordsReaderClient(httpClient);

		await expect(client.listRecords()).rejects.toEqual(
			expect.objectContaining<Partial<ApiError>>({
				name: 'ApiError',
				status: 401,
				message: 'Autenticação necessária.',
				correlationId: 'corr-401'
			})
		);
	});

	it('formats UTC timestamps to Brasilia time (UTC-03:00) and handles naive timestamps', () => {
		expect(formatRecordTimestamp('2026-10-22T13:14:00Z')).toEqual({
			date: '22/10/2026',
			time: '10:14:00'
		});
		expect(formatRecordTimestamp('2026-10-22T10:14:00')).toEqual({
			date: '22/10/2026',
			time: '10:14:00'
		});
		expect(formatRecordTimestamp(null)).toEqual({ date: null, time: null });
	});

	it('splits detalhes_resumo into primary summary and secondary metadata', () => {
		expect(splitDetailsSummary('1 vídeo em gravação • 1 imagem • sessão ativa')).toEqual({
			detailsSummary: '1 vídeo em gravação',
			detailsMeta: '1 imagem • sessão ativa'
		});
		expect(splitDetailsSummary('Sem detalhes extras')).toEqual({
			detailsSummary: 'Sem detalhes extras',
			detailsMeta: ''
		});
	});

	it('fetches full record forensic details via RecordDetailsClient (REQ 13 + ADR-020)', async () => {
		const fetchFn = vi.fn<typeof fetch>().mockResolvedValue(
			jsonResponse({
				id: 'VRD-2026-0104',
				titulo: 'Oferta anunciada • Notebook Aurora 14',
				url_alvo: 'https://loja.orbita.example/notebook-aurora-14',
				data_hora_inicio: '2026-10-22T09:32:10',
				data_hora_fim: '2026-10-22T09:35:24',
				detalhes_resumo: '1 vídeo • 4 imagens',
				status: 'CONCLUIDO',
				created_by_name: 'Dr. Fulano da Silva',
				correlation_id: 'corr-98a7-bc12',
				cpf: '123.456.789-09',
				oab: '45.678/BA',
				duracao: '00:03:14',
				nome_arquivo_zip: 'veridt_evidencia_2026.zip',
				tamanho_arquivo_bytes: 50_855_936,
				package_sha256: '8d24c6f1a9b307e54f12d8c06e91a3b7',
				worm_active: true,
				tsa_status: 'RFC 3161 Validado',
				pades_signed: true,
				images: [
					{
						id: 'img-1',
						type: 'IMAGE',
						filename: 'captura_01.png',
						size_bytes: 2_516_582,
						preview_url: 'https://minio.local/captura_01.png'
					}
				],
				video: {
					id: 'vid-1',
					type: 'VIDEO',
					filename: 'navegacao.mp4',
					size_bytes: 35_337_011,
					preview_url: 'https://minio.local/navegacao.mp4'
				}
			})
		);

		const httpClient = createHttpClient({
			baseUrl: 'http://localhost:3002',
			getAuthToken: () => 'jwt-token',
			generateCorrelationId: () => 'corr-det',
			fetchFn
		});
		const detailsClient = createRecordDetailsClient(httpClient);

		const result = await detailsClient.getRecordDetails('VRD-2026-0104');
		expect(fetchFn.mock.calls[0][0]).toBe('http://localhost:3002/api/records/VRD-2026-0104');
		expect(result.data.responsibleUser).toBe('Dr. Fulano da Silva');
		expect(result.data.packageSha256).toBe('8d24c6f1a9b307e54f12d8c06e91a3b7');
		expect(result.data.padesSigned).toBe(true);
		expect(result.data.tsaStatus).toBe('RFC 3161 Validado');
		expect(result.data.images).toHaveLength(1);
		expect(result.data.video?.filename).toBe('navegacao.mp4');
	});

	it('downloads PDF report and ZIP archive blobs with Content-Disposition filename (REQ 14 & 15)', async () => {
		const fetchFn = vi
			.fn<typeof fetch>()
			.mockResolvedValueOnce(
				new Response(new Blob(['%PDF-1.7'], { type: 'application/pdf' }), {
					status: 200,
					headers: {
						'content-type': 'application/pdf',
						'content-disposition': 'attachment; filename="relatorio_VRD-2026-0104.pdf"',
						[CORRELATION_ID_HEADER]: 'corr-pdf'
					}
				})
			)
			.mockResolvedValueOnce(
				new Response(new Blob(['PK\x03\x04'], { type: 'application/zip' }), {
					status: 200,
					headers: {
						'content-type': 'application/zip',
						'content-disposition': 'attachment; filename="veridt_evidencia_2026.zip"',
						[CORRELATION_ID_HEADER]: 'corr-zip'
					}
				})
			);

		const httpClient = createHttpClient({
			baseUrl: 'http://localhost:3002',
			getAuthToken: () => 'jwt-token',
			fetchFn
		});
		const exportClient = createRecordExportClient(httpClient);

		const pdf = await exportClient.downloadReport('VRD-2026-0104');
		expect(fetchFn.mock.calls[0][0]).toBe('http://localhost:3002/api/records/VRD-2026-0104/report');
		expect(pdf.data.filename).toBe('relatorio_VRD-2026-0104.pdf');
		expect(pdf.data.contentType).toBe('application/pdf');

		const zip = await exportClient.downloadZip('VRD-2026-0104');
		expect(fetchFn.mock.calls[1][0]).toBe('http://localhost:3002/api/records/VRD-2026-0104/zip');
		expect(zip.data.filename).toBe('veridt_evidencia_2026.zip');
		expect(zip.data.contentType).toBe('application/zip');
	});
});
